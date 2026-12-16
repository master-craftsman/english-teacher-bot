import os

os.environ.update(
    BOT_TOKEN="123456:TEST",
    ADMIN_PASSWORD="test",
    SECRET_KEY="test",
    DEFAULT_PRICE="6000",
    PAYMENT_DEADLINE_HOURS="24",
)
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["PAYMENT_PERIOD_DAYS"] = "28"

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models  # noqa: F401
from app.db import Base


@pytest.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as s:
        yield s
    await engine.dispose()
