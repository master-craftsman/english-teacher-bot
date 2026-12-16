"""Ученик: регистрация, «Моя оплата», «Оплачено»."""

from aiogram import Bot, F, Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove
from sqlalchemy.ext.asyncio import AsyncSession

from app import texts
from app.bot.keyboards import PAID_CALLBACK, main_kb, paid_kb
from app.models import Student, StudentStatus
from app.services import notify
from app.services.students import get_student_by_tg, register_student, report_payment

router = Router(name="student")


@router.message(CommandStart())
async def cmd_start(message: Message, session: AsyncSession, bot: Bot) -> None:
    user = message.from_user
    student, created = await register_student(session, user.id, user.username, user.full_name)
    await session.commit()

    if student.status == StudentStatus.active:
        await message.answer(texts.WELCOME_BACK, reply_markup=main_kb())
    elif student.status == StudentStatus.blocked:
        await message.answer(texts.BLOCKED, reply_markup=ReplyKeyboardRemove())
    elif created:
        await message.answer(texts.REGISTERED, reply_markup=ReplyKeyboardRemove())
        await notify.notify_teachers_new_student(bot, student)
    else:
        await message.answer(texts.ALREADY_PENDING)


async def _active_student(session: AsyncSession, tg_id: int) -> Student | None:
    student = await get_student_by_tg(session, tg_id)
    if student and student.status == StudentStatus.active:
        return student
    return None


@router.message(F.text == texts.MY_PAYMENT_BUTTON)
async def my_payment(message: Message, session: AsyncSession) -> None:
    student = await _active_student(session, message.from_user.id)
    if not student:
        await message.answer(texts.ALREADY_PENDING)
        return
    await message.answer(
        texts.payment_info(student.price, student.next_payment_date), reply_markup=paid_kb()
    )


@router.callback_query(F.data == PAID_CALLBACK)
async def paid(callback: CallbackQuery, session: AsyncSession, bot: Bot) -> None:
    student = await _active_student(session, callback.from_user.id)
    if not student:
        await callback.answer(texts.ALREADY_PENDING, show_alert=True)
        return
    payment, created = await report_payment(session, student)
    await session.commit()
    await callback.message.answer(texts.PAYMENT_REPORTED)
    await callback.answer()
    if created:
        await notify.notify_teachers_payment(bot, student, payment)
