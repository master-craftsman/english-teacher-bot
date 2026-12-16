"""Все настройки читаются из переменных окружения (или файла .env).

Секреты обязательны и не имеют значений по умолчанию — приложение не запустится без них.
Полный список с описанием — в .env.example.
"""

from datetime import time
from decimal import Decimal
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

# Корень проекта: .env и относительный путь SQLite считаются от него, а не от текущей папки
ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # --- Telegram ---
    bot_token: str
    bot_mode: Literal["polling", "webhook"] = "polling"
    webhook_base_url: str | None = None
    webhook_path: str = "/webhook"
    webhook_secret: str | None = None
    # Telegram ID учителей: им доступен кабинет в боте и приходят уведомления
    teacher_ids: list[int]

    # --- База данных ---
    # SQLite:     sqlite+aiosqlite:///data/bot.db   (файл на диске, ничего настраивать не нужно)
    # MySQL:      mysql+aiomysql://user:pass@host:3306/dbname   (например, БД из панели Wispbyte)
    # PostgreSQL: postgresql+asyncpg://user:pass@host:5432/dbname
    database_url: str = "sqlite+aiosqlite:///data/bot.db"

    # --- HTTP-сервер (healthcheck и webhook) ---
    app_host: str = "0.0.0.0"
    # На Pterodactyl-хостингах (Wispbyte) порт выдаёт панель в SERVER_PORT — подхватываем его
    app_port: int = Field(8000, validation_alias=AliasChoices("APP_PORT", "SERVER_PORT", "PORT"))
    log_level: str = "INFO"
    run_migrations: bool = True  # применять миграции Alembic при старте
    # Сколько ждать незавершённые обработчики при остановке/перезапуске.
    # Должно быть меньше 30 с — столько start.sh ждёт приложение перед принудительной остановкой.
    shutdown_timeout_seconds: float = 20

    # --- Кабинет учителя (в боте) ---
    school_title: str = "English Teacher"

    # --- Оплата: пакет по умолчанию для новых учеников (у каждого меняется в карточке) ---
    default_lessons: int = 8
    default_price: Decimal = Decimal(6000)
    default_currency: str = "RUB"
    # Валюты, из которых учитель выбирает (коды ISO через запятую)
    currencies: str = "RUB,USD,EUR,KZT"
    payment_deadline_hours: int = 24
    broadcast_delay_seconds: float = 0.05

    # --- Ревью напоминаний: в это время учителю приходит список, у кого подошла дата оплаты ---
    auto_review: bool = True
    review_time: time = time(10, 0)
    timezone: str = "Europe/Moscow"
    # За сколько дней до даты оплаты показывать ученика на ревью (0 — в сам день)
    review_days_before: int = 0

    @property
    def currency_list(self) -> list[str]:
        return [c.strip().upper() for c in self.currencies.split(",") if c.strip()]

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @model_validator(mode="after")
    def _finalize(self) -> "Settings":
        url = make_url(self.database_url)
        is_file_sqlite = (
            url.get_backend_name() == "sqlite" and url.database and url.database != ":memory:"
        )
        if is_file_sqlite and not Path(url.database).is_absolute():
            url = url.set(database=str(ROOT / url.database))
            self.database_url = url.render_as_string(hide_password=False)
        self.default_currency = self.default_currency.strip().upper()
        if self.default_currency not in self.currency_list:
            self.currencies = ",".join([self.default_currency, *self.currency_list])
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise ValueError(f"Неизвестный TIMEZONE: {self.timezone}") from e
        if not self.teacher_ids:
            raise ValueError("Укажите хотя бы один TEACHER_IDS — иначе кабинет учителя недоступен")
        if self.bot_mode == "webhook" and not self.webhook_secret:
            raise ValueError("Для BOT_MODE=webhook обязателен WEBHOOK_SECRET")
        if not self.webhook_path.startswith("/"):
            self.webhook_path = "/" + self.webhook_path
        return self


settings = Settings()
