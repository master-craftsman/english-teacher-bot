import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="etb-tests-")
TEACHER_ID = 1000

os.environ.update(
    BOT_TOKEN="123456:TEST",
    TEACHER_IDS=f"[{TEACHER_ID}]",
    DATABASE_URL=f"sqlite+aiosqlite:///{_TMP}/test.db",
    DEFAULT_PRICE="6000",
    PAYMENT_PERIOD_DAYS="28",
    PAYMENT_DEADLINE_HOURS="24",
    BROADCAST_DELAY_SECONDS="0",
)

import pytest

from app import models  # noqa: F401
from app.db import Base, SessionLocal, engine


@pytest.fixture
async def db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest.fixture
async def session(db):
    async with SessionLocal() as s:
        yield s
