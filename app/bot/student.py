"""Ученик: регистрация, «Моя оплата», «Оплачено» + чек (фото, PDF или ссылка)."""

import re

from aiogram import Bot, F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove
from sqlalchemy.ext.asyncio import AsyncSession

from app import texts
from app.bot.keyboards import NO_RECEIPT_CALLBACK, PAID_CALLBACK, main_kb, paid_kb, receipt_kb
from app.models import Payment, PaymentStatus, Student, StudentStatus
from app.services import notify
from app.services.students import get_student_by_tg, register_student, report_payment

router = Router(name="student")

# Чек: фото, PDF или картинка файлом. Ссылка на чек — текстом после «Оплачено».
RECEIPT_MIME = {"application/pdf"}
RECEIPT = (
    F.photo | F.document.mime_type.in_(RECEIPT_MIME) | F.document.mime_type.startswith("image/")
)
LINK_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def has_link(message: Message) -> bool:
    entities = message.entities or []
    if any(e.type in ("url", "text_link") for e in entities):
        return True
    return bool(message.text and LINK_RE.search(message.text))


class ReceiptForm(StatesGroup):
    waiting = State()  # ученик нажал «Оплачено», ждём чек


@router.message(CommandStart())
async def cmd_start(message: Message, session: AsyncSession, bot: Bot, state: FSMContext) -> None:
    await state.clear()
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
    await message.answer(texts.payment_info(student), reply_markup=paid_kb())


@router.callback_query(F.data == PAID_CALLBACK)
async def paid(callback: CallbackQuery, session: AsyncSession, state: FSMContext) -> None:
    """«Оплачено» → создаём ожидающую оплату и просим чек. Учителю уйдёт вместе с чеком
    (или после «Отправить без чека»); до этого оплата уже видна ему в «💰 Оплаты»."""
    student = await _active_student(session, callback.from_user.id)
    if not student:
        await callback.answer(texts.ALREADY_PENDING, show_alert=True)
        return
    payment, _ = await report_payment(session, student)
    await session.commit()
    await state.set_state(ReceiptForm.waiting)
    await state.update_data(payment_id=payment.id)
    await callback.message.answer(texts.ASK_RECEIPT, reply_markup=receipt_kb())
    await callback.answer()


async def _pending_payment(session: AsyncSession, state: FSMContext, student: Student) -> Payment:
    data = await state.get_data()
    payment = await session.get(Payment, data.get("payment_id", 0))
    if payment is None or payment.status != PaymentStatus.pending:
        payment, _ = await report_payment(session, student)
    return payment


@router.callback_query(F.data == NO_RECEIPT_CALLBACK)
async def paid_without_receipt(
    callback: CallbackQuery, session: AsyncSession, bot: Bot, state: FSMContext
) -> None:
    student = await _active_student(session, callback.from_user.id)
    if not student:
        await callback.answer(texts.ALREADY_PENDING, show_alert=True)
        return
    payment = await _pending_payment(session, state, student)
    await session.commit()
    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(texts.PAYMENT_REPORTED)
    await callback.answer()
    await notify.notify_teachers_payment(bot, payment)


@router.message(RECEIPT)
@router.message(ReceiptForm.waiting, F.text, has_link)
async def receipt(message: Message, session: AsyncSession, bot: Bot, state: FSMContext) -> None:
    """Чек после «Оплачено» (фото, PDF, ссылка) — или фото/PDF без нажатия кнопки:
    считаем это отметкой об оплате. Сам чек не сохраняем — пересылаем учителю."""
    student = await _active_student(session, message.from_user.id)
    if not student:
        return
    payment = await _pending_payment(session, state, student)
    payment.receipt_message_id = message.message_id
    await session.commit()
    await state.clear()
    await message.answer(texts.PAYMENT_REPORTED_WITH_RECEIPT)
    await notify.notify_teachers_payment(bot, payment)


@router.message(ReceiptForm.waiting)
async def receipt_expected(message: Message) -> None:
    await message.answer(texts.RECEIPT_EXPECTED, reply_markup=receipt_kb())
