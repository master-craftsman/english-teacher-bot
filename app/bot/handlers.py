from aiogram import Bot, F, Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove
from sqlalchemy.ext.asyncio import AsyncSession

from app import texts
from app.bot.keyboards import PAID_CALLBACK, TeacherAction, main_kb, paid_kb
from app.config import settings
from app.models import Payment, Student, StudentStatus
from app.services import notify
from app.services.students import (
    approve_student,
    confirm_payment,
    get_student_by_tg,
    register_student,
    reject_payment,
    report_payment,
)

router = Router(name="main")


# ---------- ученик ----------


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


# ---------- учитель (кнопки под уведомлениями) ----------


@router.callback_query(TeacherAction.filter(), F.from_user.id.in_(settings.teacher_ids))
async def teacher_action(
    callback: CallbackQuery, callback_data: TeacherAction, session: AsyncSession, bot: Bot
) -> None:
    result = "Готово"
    match callback_data.action:
        case "approve" | "block":
            student = await session.get(Student, callback_data.id)
            if not student:
                await callback.answer("Ученик не найден", show_alert=True)
                return
            if callback_data.action == "approve":
                changed = approve_student(student)
                await session.commit()
                if changed:
                    await notify.notify_approved(bot, student)
                result = "✅ Ученик подтверждён"
            else:
                student.status = StudentStatus.blocked
                await session.commit()
                result = "🚫 Ученик отклонён"
        case "confirm" | "reject":
            payment = await session.get(Payment, callback_data.id)
            if not payment:
                await callback.answer("Оплата не найдена", show_alert=True)
                return
            if callback_data.action == "confirm":
                changed = confirm_payment(payment, payment.student)
                await session.commit()
                if changed:
                    await notify.notify_payment_confirmed(bot, payment.student)
                result = f"✅ Оплата подтверждена, следующая: {texts.fmt_date(payment.paid_until)}"
            else:
                reject_payment(payment)
                await session.commit()
                result = "❌ Оплата отклонена"

    await callback.message.edit_text(f"{callback.message.html_text}\n\n<i>{result}</i>")
    await callback.answer()
