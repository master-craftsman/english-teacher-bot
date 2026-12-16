import warnings
from pathlib import Path

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings

# SQLite хранит Numeric без нативного Decimal; суммы у нас с 2 знаками — точности хватает
warnings.filterwarnings("ignore", message=r".*does \*not\* support Decimal objects natively")


def _engine_kwargs(url: str) -> dict:
    parsed = make_url(url)
    if parsed.get_backend_name() == "sqlite":
        if parsed.database and parsed.database != ":memory:":
            Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
        return {}
    # MySQL рвёт простаивающие соединения (wait_timeout) — переоткрываем заранее
    return {"pool_pre_ping": True, "pool_recycle": 1800}


engine = create_async_engine(settings.database_url, **_engine_kwargs(settings.database_url))
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass
