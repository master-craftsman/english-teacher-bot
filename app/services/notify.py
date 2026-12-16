"""Отправка сообщений в Telegram. Ошибки (ученик заблокировал бота и т.п.) не роняют админку."""

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter

from app import texts
from app.bot.keyboards import main_kb, paid_kb, payment_confirm_kb, teacher_student_kb
from app.config import settings
from app.models import Payment, Student

log = logging.getLogger(__name__)


async def safe_send(bot: Bot, chat_id: int, text: str, **kwargs) -> bool:
    for _ in range(2):
        try:
            await bot.send_message(chat_id, text, **kwargs)
            return True
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after)
        except TelegramAPIError as e:
            log.warning("Не удалось отправить сообщение %s: %s", chat_id, e)
            return False
    return False


async def notify_approved(bot: Bot, student: Student) -> bool:
    return await safe_send(bot, student.tg_id, texts.APPROVED, reply_markup=main_kb())


async def send_reminder(bot: Bot, student: Student) -> bool:
    return await safe_send(bot, student.tg_id, texts.reminder(student), reply_markup=paid_kb())


async def notify_payment_confirmed(bot: Bot, student: Student, payment: Payment) -> bool:
    return await safe_send(
        bot, student.tg_id, texts.payment_confirmed(payment, student.next_payment_date)
    )


async def notify_teachers_new_student(bot: Bot, student: Student) -> None:
    text = texts.teacher_new_student(student.full_name, student.username)
    for tid in settings.teacher_ids:
        await safe_send(bot, tid, text, reply_markup=teacher_student_kb(student.id))


async def notify_teachers_payment(bot: Bot, payment: Payment, caption: str | None = None) -> None:
    """Учителю: «ученик отметил оплату» + кнопки. Если есть чек — копия чека с этой подписью."""
    text = texts.teacher_payment(payment, caption)
    kb = payment_confirm_kb(payment)
    for tid in settings.teacher_ids:
        if payment.receipt_message_id and await send_receipt(bot, tid, payment, text):
            continue
        await safe_send(bot, tid, text, reply_markup=kb)


async def send_receipt(bot: Bot, chat_id: int, payment: Payment, caption: str) -> bool:
    """Копия чека ученика учителю, с подписью и кнопками подтверждения."""
    try:
        await bot.copy_message(
            chat_id,
            from_chat_id=payment.student.tg_id,
            message_id=payment.receipt_message_id,
            caption=caption,
            reply_markup=payment_confirm_kb(payment),
        )
        return True
    except TelegramAPIError as e:
        log.warning("Не удалось переслать чек оплаты #%s: %s", payment.id, e)
        return False


async def notify_payment_rejected(bot: Bot, payment: Payment) -> bool:
    return await safe_send(
        bot, payment.student.tg_id, texts.payment_rejected(payment), reply_markup=paid_kb()
    )


async def safe_copy(bot: Bot, chat_id: int, from_chat_id: int, message_id: int) -> bool:
    for _ in range(2):
        try:
            await bot.copy_message(chat_id, from_chat_id, message_id)
            return True
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after)
        except TelegramAPIError as e:
            log.warning("Не удалось скопировать сообщение %s: %s", chat_id, e)
            return False
    return False


async def _for_each(students: list[Student], send) -> tuple[int, int]:
    sent = failed = 0
    for student in students:
        if await send(student):
            sent += 1
        else:
            failed += 1
        await asyncio.sleep(settings.broadcast_delay_seconds)  # лимит Telegram ~30 сообщений/сек
    return sent, failed


async def broadcast_copy(
    bot: Bot, students: list[Student], from_chat_id: int, message_id: int
) -> tuple[int, int]:
    """Рассылка любого сообщения учителя (текст, фото, файл…) — без пометки «переслано»."""
    return await _for_each(students, lambda s: safe_copy(bot, s.tg_id, from_chat_id, message_id))


async def remind_all(bot: Bot, students: list[Student]) -> tuple[int, int]:
    return await _for_each(students, lambda s: send_reminder(bot, s))
