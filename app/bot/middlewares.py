import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.db import SessionLocal


class DbSessionMiddleware(BaseMiddleware):
    """Кладёт AsyncSession в data['session']; коммит — на стороне хендлера."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        async with SessionLocal() as session:
            data["session"] = session
            return await handler(event, data)


class PerUserLockMiddleware(BaseMiddleware):
    """События одного пользователя обрабатываются строго по очереди, разных — параллельно.

    Защищает от гонок при двойных нажатиях и пачке накопившихся сообщений
    (два «Оплачено» подряд, несколько /start, пока бот был offline).
    Бот работает в одном процессе, поэтому достаточно asyncio.Lock в памяти.
    """

    def __init__(self) -> None:
        self._locks: dict[int, asyncio.Lock] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is None:
            return await handler(event, data)
        lock = self._locks.setdefault(user.id, asyncio.Lock())
        try:
            async with lock:
                return await handler(event, data)
        finally:
            if not lock.locked() and not getattr(lock, "_waiters", None):
                self._locks.pop(user.id, None)
