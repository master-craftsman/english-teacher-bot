"""Ежедневное ревью: учителю приходит список учеников, у которых подошла дата оплаты.

Ученикам ничего не уходит автоматически — напоминание отправляет учитель кнопкой.
"""

import asyncio
import logging
from datetime import date, datetime, timedelta

from aiogram import Bot

from app import texts
from app.bot.keyboards import review_kb
from app.config import settings
from app.db import SessionLocal
from app.services.notify import safe_send
from app.services.students import students_for_review

log = logging.getLogger(__name__)


def today_local() -> date:
    return datetime.now(settings.tz).date()


async def run_review(bot: Bot, today: date | None = None) -> int:
    """Отправить учителям ревью. Каждый ученик попадает в ревью один раз на каждую дату оплаты."""
    today = today or today_local()
    async with SessionLocal() as session:
        students = await students_for_review(session, today, settings.review_days_before)
        if not students:
            return 0
        delivered: set[int] = set()  # ученики, которые дошли хотя бы до одного учителя
        for tid in settings.teacher_ids:
            if not await safe_send(bot, tid, texts.review_header(len(students))):
                continue
            for student in students:
                item = texts.review_item(student, today)
                if await safe_send(bot, tid, item, reply_markup=review_kb(student)):
                    delivered.add(student.id)
        # Помечаем только доставленных: иначе при сбое учитель потерял бы ревью за этот день
        for student in students:
            if student.id in delivered:
                student.review_sent_for = student.next_payment_date
        await session.commit()
    log.info("Ревью: %d из %d учеников доставлено учителю", len(delivered), len(students))
    return len(delivered)


def seconds_until_next_run(now: datetime) -> float:
    target = now.replace(
        hour=settings.review_time.hour, minute=settings.review_time.minute, second=0, microsecond=0
    )
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


async def review_loop(bot: Bot) -> None:
    """Каждый день в REVIEW_TIME (TIMEZONE). Если бот стартовал позже этого времени —
    ревью за сегодня отправится сразу (повторов не будет благодаря review_sent_for)."""
    now = datetime.now(settings.tz)
    run_time = now.replace(hour=settings.review_time.hour, minute=settings.review_time.minute)
    if now >= run_time:
        await _safe_run(bot)
    while True:
        await asyncio.sleep(seconds_until_next_run(datetime.now(settings.tz)))
        await _safe_run(bot)


async def _safe_run(bot: Bot) -> None:
    try:
        await run_review(bot)
    except Exception:  # ошибка ревью не должна останавливать планировщик
        log.exception("Ошибка при отправке ревью")
