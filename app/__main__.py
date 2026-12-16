"""Запуск приложения: миграции + HTTP-сервер (админка) + бот.

    python main.py      # или: python -m app

Хост/порт/уровень логов берутся из окружения (APP_HOST, APP_PORT/SERVER_PORT, LOG_LEVEL).
"""

import logging
from pathlib import Path

import uvicorn

from app.config import settings

ROOT = Path(__file__).resolve().parent.parent


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")
    # alembic.ini ставит корневому логгеру WARNING — возвращаем уровень приложения
    logging.getLogger().setLevel(settings.log_level.upper())


def run() -> None:
    if settings.run_migrations:
        migrate()
    # workers=1 обязательно: бот в режиме polling живёт внутри процесса приложения
    uvicorn.run(
        "app.main:app",
        host=settings.app_host,
        port=settings.app_port,
        log_level=settings.log_level.lower(),
        workers=1,
        proxy_headers=True,
    )


if __name__ == "__main__":
    run()
