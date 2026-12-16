import sqlite3
from pathlib import Path

from sqlalchemy.engine import make_url

from app.config import settings


def sqlite_path() -> Path | None:
    """Путь к файлу базы, если это SQLite; иначе None."""
    url = make_url(settings.database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        return None
    return Path(url.database)


def sqlite_backup(src: Path, dst: Path) -> None:
    """Консистентная копия SQLite «на ходу» (бот может писать в базу в этот момент)."""
    with sqlite3.connect(src) as source, sqlite3.connect(dst) as target:
        source.backup(target)
