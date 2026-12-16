"""Фейковый Telegram: Bot с подменённой сессией, которая записывает запросы вместо отправки."""

import itertools
from datetime import datetime

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import CopyMessage, GetMe, TelegramMethod
from aiogram.types import Chat, Message, MessageId, Update, User

_ids = itertools.count(1)


class FakeSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[TelegramMethod] = []

    async def make_request(self, bot, method, timeout=None):
        self.requests.append(method)
        if isinstance(method, GetMe):
            return User(id=42, is_bot=True, first_name="Bot", username="test_bot")
        result_type = method.__returning__
        if result_type is Message or "Message" in str(result_type):
            if isinstance(method, CopyMessage):
                return MessageId(message_id=next(_ids))
            chat_id = getattr(method, "chat_id", None) or 1
            return Message(
                message_id=next(_ids), date=datetime.now(), chat=Chat(id=chat_id, type="private")
            )
        return True

    async def stream_content(self, *args, **kwargs):  # pragma: no cover
        yield b""

    async def close(self) -> None:
        pass


def make_bot() -> Bot:
    from aiogram.client.default import DefaultBotProperties
    from aiogram.enums import ParseMode

    return Bot(
        "42:TEST", session=FakeSession(), default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )


def sent_to(bot: Bot, chat_id: int) -> list[TelegramMethod]:
    return [r for r in bot.session.requests if getattr(r, "chat_id", None) == chat_id]


def texts_to(bot: Bot, chat_id: int) -> list[str]:
    """Тексты и подписи (у копии чека текст — в caption) всего, что ушло в чат."""
    return [
        getattr(r, "text", None) or getattr(r, "caption", None) or "" for r in sent_to(bot, chat_id)
    ]


def _user(uid: int, name: str) -> dict:
    return {"id": uid, "is_bot": False, "first_name": name, "username": name.lower()}


def _message(uid: int, name: str, text: str) -> dict:
    msg = {
        "message_id": next(_ids),
        "date": int(datetime.now().timestamp()),
        "chat": {"id": uid, "type": "private"},
        "from": _user(uid, name),
        "text": text,
    }
    if text.startswith("/"):
        msg["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
    return msg


def photo_update(bot: Bot, uid: int, caption: str | None = None, name: str = "User") -> Update:
    msg = _message(uid, name, "")
    del msg["text"]
    msg["photo"] = [{"file_id": "f", "file_unique_id": "u", "width": 10, "height": 10}]
    if caption:
        msg["caption"] = caption
    return Update.model_validate({"update_id": next(_ids), "message": msg}, context={"bot": bot})


def document_update(bot: Bot, uid: int, mime: str, name: str = "User") -> Update:
    msg = _message(uid, name, "")
    del msg["text"]
    msg["document"] = {"file_id": "d", "file_unique_id": "du", "mime_type": mime, "file_name": "f"}
    return Update.model_validate({"update_id": next(_ids), "message": msg}, context={"bot": bot})


def message_update(bot: Bot, uid: int, text: str, name: str = "User") -> Update:
    return Update.model_validate(
        {"update_id": next(_ids), "message": _message(uid, name, text)}, context={"bot": bot}
    )


def callback_update(
    bot: Bot, uid: int, data: str, name: str = "User", photo: bool = False
) -> Update:
    message = {**_message(uid, name, "старое сообщение"), "from": _user(42, "Bot")}
    if photo:  # кнопка под копией чека: у сообщения подпись вместо текста
        del message["text"]
        message["photo"] = [{"file_id": "f", "file_unique_id": "u", "width": 10, "height": 10}]
        message["caption"] = "чек"
    return Update.model_validate(
        {
            "update_id": next(_ids),
            "callback_query": {
                "id": str(next(_ids)),
                "from": _user(uid, name),
                "chat_instance": "x",
                "data": data,
                "message": message,
            },
        },
        context={"bot": bot},
    )
