import asyncio
import contextlib
import logging
import subprocess
from contextlib import asynccontextmanager

from aiogram.types import Update
from fastapi import FastAPI, Header, HTTPException, Request

from app.admin import setup_admin
from app.bot.loader import bot, dp
from app.config import ROOT, settings


def _git_version() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        return out.stdout.strip() or "unknown"
    except OSError:
        return "unknown"


VERSION = _git_version()

logging.basicConfig(level=settings.log_level.upper())
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    polling_task: asyncio.Task | None = None
    if settings.bot_mode == "webhook":
        if settings.webhook_base_url:
            url = settings.webhook_base_url.rstrip("/") + settings.webhook_path
            await bot.set_webhook(url, secret_token=settings.webhook_secret)
            log.info("Webhook установлен: %s", url)
        else:
            log.warning("BOT_MODE=webhook, но WEBHOOK_BASE_URL не задан — webhook не установлен")
    else:
        await bot.delete_webhook()
        polling_task = asyncio.create_task(dp.start_polling(bot, handle_signals=False))
        log.info("Бот запущен в режиме polling, версия %s", VERSION)

    yield

    if polling_task:
        with contextlib.suppress(RuntimeError):
            await dp.stop_polling()
        polling_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await polling_task
    await bot.session.close()


app = FastAPI(title=settings.school_title, lifespan=lifespan)
setup_admin(app)


@app.post(settings.webhook_path, include_in_schema=False)
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> dict:
    if x_telegram_bot_api_secret_token != settings.webhook_secret:
        raise HTTPException(status_code=403)
    update = Update.model_validate(await request.json(), context={"bot": bot})
    await dp.feed_update(bot, update)
    return {"ok": True}


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "version": VERSION}
