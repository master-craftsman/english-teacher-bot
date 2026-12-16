from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    bot_token: str
    bot_mode: Literal["polling", "webhook"] = "polling"
    webhook_base_url: str | None = None
    webhook_secret: str = "change-me"
    teacher_ids: list[int] = []

    database_url: str = "postgresql+asyncpg://bot:bot@localhost:5432/bot"

    admin_username: str = "admin"
    admin_password: str = "admin"
    secret_key: str = "change-me"
    school_title: str = "English Teacher"

    default_price: int = 6000
    payment_period_days: int = 28


settings = Settings()
