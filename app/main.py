import asyncio
import contextlib
import logging
import subprocess
from contextlib import asynccontextmanager

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BotCommand, BotCommandScopeChat, Update
from fastapi import FastAPI, Header, HTTPException, Request

from app.bot.loader import bot, dp
from app.config import ROOT, settings
from app.services.review import review_loop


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


async def setup_commands() -> None:
    """Меню команд: ученикам — /start, учителям — ещё /menu, /cancel, /backup."""
    try:
        await bot.set_my_commands([BotCommand(command="start", description="Начать")])
        teacher_commands = [
            BotCommand(command="menu", description="Кабинет учителя"),
            BotCommand(command="cancel", description="Отменить ввод"),
            BotCommand(command="backup", description="Резервная копия базы"),
        ]
        for tid in settings.teacher_ids:
            await bot.set_my_commands(teacher_commands, scope=BotCommandScopeChat(chat_id=tid))
    except TelegramAPIError as e:  # не критично: учитель мог ещё не написать боту
        log.warning("Не удалось установить меню команд: %s", e)


def start_polling(bot: Bot, dispatcher: Dispatcher) -> asyncio.Task:
    """Polling в фоне. На остановке aiogram дождётся обработчиков, которые ещё выполняются
    (до SHUTDOWN_TIMEOUT_SECONDS), и только потом закроет соединение с Telegram."""
    return asyncio.create_task(
        dispatcher.start_polling(
            bot,
            handle_signals=False,
            close_bot_session=False,  # закрываем сами в stop_polling — после обработчиков
            tasks_shutdown_timeout=settings.shutdown_timeout_seconds,
        )
    )


async def stop_polling(bot: Bot, dispatcher: Dispatcher, task: asyncio.Task) -> None:
    with contextlib.suppress(RuntimeError):  # polling уже остановлен
        await dispatcher.stop_polling()  # ждёт завершения polling и текущих обработчиков
    if not task.done():
        task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    await bot.session.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    polling_task: asyncio.Task | None = None
    review_task: asyncio.Task | None = None
    await setup_commands()
    if settings.bot_mode == "webhook":
        if settings.webhook_base_url:
            url = settings.webhook_base_url.rstrip("/") + settings.webhook_path
            await bot.set_webhook(url, secret_token=settings.webhook_secret)
            log.info("Webhook установлен: %s", url)
        else:
            log.warning("BOT_MODE=webhook, но WEBHOOK_BASE_URL не задан — webhook не установлен")
    else:
        await bot.delete_webhook()
        polling_task = start_polling(bot, dp)
        log.info("Бот запущен в режиме polling, версия %s", VERSION)

    if settings.auto_review:
        review_task = asyncio.create_task(review_loop(bot))
        log.info(
            "Ревью напоминаний: каждый день в %s (%s)", settings.review_time, settings.timezone
        )

    yield

    if review_task:
        review_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await review_task
    if polling_task:
        await stop_polling(bot, dp, polling_task)
    else:
        await bot.session.close()


app = FastAPI(title=settings.school_title, lifespan=lifespan)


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
