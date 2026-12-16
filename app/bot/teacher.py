"""Кабинет учителя прямо в Telegram. Доступен только пользователям из TEACHER_IDS."""

import asyncio
import contextlib
import math
import os
import tempfile
from datetime import datetime
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, FSInputFile, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app import texts
from app.bot.filters import IsTeacher
from app.bot.keyboards import (
    Confirm,
    StudentCard,
    StudentList,
    TeacherAction,
    cancel_kb,
    confirm_kb,
    student_card_kb,
    students_list_kb,
    teacher_menu_kb,
    teacher_payment_kb,
)
from app.models import Broadcast, Payment, Student, StudentStatus
from app.services import notify
from app.services.backup import sqlite_backup, sqlite_path
from app.services.students import (
    active_students,
    approve_student,
    confirm_payment,
    count_by_status,
    list_students,
    parse_date,
    parse_price,
    pending_payments,
    record_payment_by_teacher,
    reject_payment,
    upcoming_payments,
)

router = Router(name="teacher")
router.message.filter(IsTeacher())
router.callback_query.filter(IsTeacher())

PAGE_SIZE = 8

# Кнопки меню работают в любом состоянии — не принимаем их за ввод цены/даты/рассылки
MENU_BUTTONS = {
    texts.BTN_STUDENTS,
    texts.BTN_PAYMENTS,
    texts.BTN_BROADCAST,
    texts.BTN_REMIND_ALL,
    texts.BTN_BACKUP,
}
NOT_MENU = ~F.text.in_(MENU_BUTTONS)


class EditStudent(StatesGroup):
    price = State()
    date = State()
    note = State()


class BroadcastForm(StatesGroup):
    message = State()


async def _edit(callback: CallbackQuery, text: str, kb: InlineKeyboardMarkup | None = None) -> None:
    with contextlib.suppress(TelegramBadRequest):  # «message is not modified»
        await callback.message.edit_text(text, reply_markup=kb)


def _counts(raw: dict[StudentStatus, int]) -> dict[str, int]:
    return {status.value: n for status, n in raw.items()}


# ---------- меню ----------


@router.message(CommandStart())
@router.message(Command("menu", "admin"))
async def menu(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    counts = _counts(await count_by_status(session))
    pending = len(await pending_payments(session))
    await message.answer(texts.teacher_menu(counts, pending), reply_markup=teacher_menu_kb())


@router.message(Command("cancel"))
async def cancel_cmd(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(texts.CANCELLED, reply_markup=teacher_menu_kb())


@router.callback_query(Confirm.filter(F.action == "cancel"))
async def cancel_cb(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await _edit(callback, texts.CANCELLED)
    await callback.answer()


# ---------- ученики ----------


async def _render_list(session: AsyncSession, status: str, page: int):
    counts = _counts(await count_by_status(session))
    pages = max(1, math.ceil(counts.get(status, 0) / PAGE_SIZE))
    page = max(0, min(page, pages - 1))
    students = await list_students(session, StudentStatus(status), page * PAGE_SIZE, PAGE_SIZE)
    return (
        texts.students_header(counts, status, page, pages),
        students_list_kb(counts, status, students, page, pages),
    )


@router.message(F.text == texts.BTN_STUDENTS)
async def students(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    counts = await count_by_status(session)
    status = "pending" if counts[StudentStatus.pending] else "active"
    text, kb = await _render_list(session, status, 0)
    await message.answer(text, reply_markup=kb)


@router.callback_query(StudentList.filter())
async def students_page(
    callback: CallbackQuery, callback_data: StudentList, session: AsyncSession
) -> None:
    text, kb = await _render_list(session, callback_data.status, callback_data.page)
    await _edit(callback, text, kb)
    await callback.answer()


ASK = {"price": (EditStudent.price, texts.ASK_PRICE), "date": (EditStudent.date, texts.ASK_DATE),
       "note": (EditStudent.note, texts.ASK_NOTE)}  # fmt: skip


@router.callback_query(StudentCard.filter())
async def student_card(
    callback: CallbackQuery,
    callback_data: StudentCard,
    session: AsyncSession,
    bot: Bot,
    state: FSMContext,
) -> None:
    student = await session.get(Student, callback_data.id)
    if not student:
        await callback.answer(texts.NOT_FOUND, show_alert=True)
        return

    toast = None
    match callback_data.action:
        case "approve":
            if approve_student(student):
                await session.commit()
                await notify.notify_approved(bot, student)
            toast = "✅ Подтверждён — ученику пришло сообщение"
        case "block":
            student.status = StudentStatus.blocked
            await session.commit()
            toast = "Перенесён в архив"
        case "unblock":
            student.status = StudentStatus.active
            await session.commit()
            await notify.notify_approved(bot, student)
            toast = "♻️ Ученик снова активен"
        case "remind":
            ok = await notify.send_reminder(bot, student)
            toast = "🔔 Напоминание отправлено" if ok else "⚠️ Не доставлено"
        case "paid":
            await record_payment_by_teacher(session, student)
            await session.commit()
            await notify.notify_payment_confirmed(bot, student)
            toast = f"✅ Оплата записана, следующая: {texts.fmt_date(student.next_payment_date)}"
        case "price" | "date" | "note":
            new_state, prompt = ASK[callback_data.action]
            await state.set_state(new_state)
            await state.update_data(student_id=student.id)
            await callback.message.answer(prompt, reply_markup=cancel_kb())
            await callback.answer()
            return

    await _edit(callback, texts.student_card(student), student_card_kb(student))
    await callback.answer(toast)


async def _student_from_state(state: FSMContext, session: AsyncSession) -> Student | None:
    data = await state.get_data()
    return await session.get(Student, data.get("student_id", 0))


async def _save_and_show(
    message: Message, state: FSMContext, session: AsyncSession, student: Student
) -> None:
    await session.commit()
    await state.clear()
    await message.answer(texts.student_card(student), reply_markup=student_card_kb(student))


@router.message(EditStudent.price, F.text, NOT_MENU)
async def set_price(message: Message, state: FSMContext, session: AsyncSession) -> None:
    price = parse_price(message.text)
    if price is None:
        await message.answer(texts.BAD_PRICE, reply_markup=cancel_kb())
        return
    if student := await _student_from_state(state, session):
        student.price = price
        await _save_and_show(message, state, session, student)


@router.message(EditStudent.date, F.text, NOT_MENU)
async def set_date(message: Message, state: FSMContext, session: AsyncSession) -> None:
    value = message.text.strip()
    new_date = None if value == "-" else parse_date(value)
    if value != "-" and new_date is None:
        await message.answer(texts.BAD_DATE, reply_markup=cancel_kb())
        return
    if student := await _student_from_state(state, session):
        student.next_payment_date = new_date
        await _save_and_show(message, state, session, student)


@router.message(EditStudent.note, F.text, NOT_MENU)
async def set_note(message: Message, state: FSMContext, session: AsyncSession) -> None:
    value = message.text.strip()
    if student := await _student_from_state(state, session):
        student.note = None if value == "-" else value[:1000]
        await _save_and_show(message, state, session, student)


# ---------- оплаты ----------


@router.message(F.text == texts.BTN_PAYMENTS)
async def payments(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    pending = await pending_payments(session)
    if not pending:
        await message.answer(texts.NO_PENDING_PAYMENTS)
    for p in pending:
        text = texts.teacher_payment(p.student.full_name, p.student.username, p.amount)
        await message.answer(text, reply_markup=teacher_payment_kb(p.id))
    await message.answer(texts.upcoming(await upcoming_payments(session)))


@router.callback_query(TeacherAction.filter())
async def notification_action(
    callback: CallbackQuery, callback_data: TeacherAction, session: AsyncSession, bot: Bot
) -> None:
    """Кнопки под уведомлениями: новый ученик / ученик отметил оплату."""
    if callback_data.action in ("approve", "block"):
        student = await session.get(Student, callback_data.id)
        if not student:
            await callback.answer(texts.NOT_FOUND, show_alert=True)
            return
        if callback_data.action == "approve":
            if approve_student(student):
                await session.commit()
                await notify.notify_approved(bot, student)
            result = "✅ Ученик подтверждён"
        else:
            student.status = StudentStatus.blocked
            await session.commit()
            result = "🚫 Ученик отклонён"
    else:
        payment = await session.get(Payment, callback_data.id)
        if not payment:
            await callback.answer("Оплата не найдена", show_alert=True)
            return
        if callback_data.action == "confirm":
            if confirm_payment(payment, payment.student):
                await session.commit()
                await notify.notify_payment_confirmed(bot, payment.student)
            result = f"✅ Оплата подтверждена, следующая: {texts.fmt_date(payment.paid_until)}"
        else:
            reject_payment(payment)
            await session.commit()
            result = "❌ Оплата отклонена"

    await _edit(callback, f"{callback.message.html_text}\n\n<i>{result}</i>")
    await callback.answer()


# ---------- рассылка ----------


@router.message(F.text == texts.BTN_BROADCAST)
async def broadcast_start(message: Message, state: FSMContext) -> None:
    await state.set_state(BroadcastForm.message)
    await message.answer(texts.BROADCAST_PROMPT, reply_markup=cancel_kb())


@router.message(BroadcastForm.message, NOT_MENU)
async def broadcast_preview(message: Message, state: FSMContext, session: AsyncSession) -> None:
    preview = message.html_text if (message.text or message.caption) else "[медиа]"
    await state.update_data(chat_id=message.chat.id, message_id=message.message_id, text=preview)
    n = len(await active_students(session))
    await message.reply(
        texts.confirm_broadcast(n), reply_markup=confirm_kb("broadcast", "📣 Отправить")
    )


@router.callback_query(Confirm.filter(F.action == "broadcast"))
async def broadcast_send(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, bot: Bot
) -> None:
    data = await state.get_data()
    await state.clear()
    if "message_id" not in data:
        await callback.answer("Сообщение для рассылки не найдено — начните заново", show_alert=True)
        return
    await callback.answer()
    students = await active_students(session)
    await _edit(callback, texts.sending(len(students)))
    sent, failed = await notify.broadcast_copy(bot, students, data["chat_id"], data["message_id"])
    session.add(Broadcast(text=data["text"], sent_count=sent, failed_count=failed))
    await session.commit()
    await _edit(callback, texts.delivered(sent, failed))


@router.message(F.text == texts.BTN_REMIND_ALL)
async def remind_all_ask(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    n = len(await active_students(session))
    await message.answer(
        texts.confirm_remind_all(n), reply_markup=confirm_kb("remind_all", "🔔 Отправить")
    )


@router.callback_query(Confirm.filter(F.action == "remind_all"))
async def remind_all_send(callback: CallbackQuery, session: AsyncSession, bot: Bot) -> None:
    await callback.answer()
    students = await active_students(session)
    await _edit(callback, texts.sending(len(students)))
    sent, failed = await notify.remind_all(bot, students)
    session.add(Broadcast(text=texts.REMINDER, sent_count=sent, failed_count=failed))
    await session.commit()
    await _edit(callback, texts.delivered(sent, failed))


# ---------- бэкап ----------


@router.message(F.text == texts.BTN_BACKUP)
@router.message(Command("backup"))
async def backup(message: Message, state: FSMContext) -> None:
    await state.clear()
    src = sqlite_path()
    if src is None:
        await message.answer(texts.BACKUP_ONLY_SQLITE)
        return
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        await asyncio.to_thread(sqlite_backup, src, Path(tmp))
        name = f"bot-backup-{datetime.now():%Y-%m-%d_%H-%M}.db"
        await message.answer_document(
            FSInputFile(tmp, filename=name),
            caption="💾 Резервная копия базы. Восстановление — см. DEPLOY_WISPBYTE.md",
        )
    finally:
        os.remove(tmp)
