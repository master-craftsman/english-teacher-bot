"""Перезапуск во время обработки сообщения: ответ должен уйти до закрытия соединения с Telegram."""

import asyncio
from datetime import datetime

from aiogram.methods import GetUpdates, SendMessage
from aiogram.types import Update

from app.bot.loader import dp
from app.main import start_polling, stop_polling
from tests.conftest import TEACHER_ID
from tests.tg import FakeSession, make_bot


class SlowPollingSession(FakeSession):
    """getUpdates отдаёт одно сообщение; ответ бота «идёт» по сети 0.5 с."""

    def __init__(self, update: dict) -> None:
        super().__init__()
        self._pending = [update]
        self.closed = False
        self.reply_started = asyncio.Event()
        self.sent_while_closed = False

    async def make_request(self, bot, method, timeout=None):
        if isinstance(method, GetUpdates):
            await asyncio.sleep(0.01)
            batch, self._pending = self._pending, []
            return [Update.model_validate(u, context={"bot": bot}) for u in batch]
        if isinstance(method, SendMessage):
            self.reply_started.set()
            await asyncio.sleep(0.5)
            if self.closed:
                self.sent_while_closed = True
                raise RuntimeError("Server disconnected")
        return await super().make_request(bot, method, timeout)

    async def close(self) -> None:
        self.closed = True


async def test_restart_waits_for_in_flight_handler(db):
    update = {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "date": int(datetime.now().timestamp()),
            "chat": {"id": TEACHER_ID, "type": "private"},
            "from": {"id": TEACHER_ID, "is_bot": False, "first_name": "Teacher"},
            "text": "/menu",
            "entities": [{"type": "bot_command", "offset": 0, "length": 5}],
        },
    }
    bot = make_bot()
    bot.session = SlowPollingSession(update)

    task = start_polling(bot, dp)
    await asyncio.wait_for(bot.session.reply_started.wait(), timeout=5)
    await stop_polling(bot, dp, task)  # «перезапуск» прямо во время ответа

    assert not bot.session.sent_while_closed
    assert any(isinstance(r, SendMessage) for r in bot.session.requests)
    assert bot.session.closed
