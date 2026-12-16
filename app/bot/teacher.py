"""Кабинет учителя прямо в Telegram. Доступен только пользователям из TEACHER_IDS."""

import asyncio
import contextlib
import math
import os
import tempfile
from datetime import UTC, datetime, timedelta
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
    PayAction,
    PayDate,
    Review,
    SetCurrency,
    StudentCard,
    StudentList,
    TeacherAction,
    cancel_kb,
    confirm_kb,
    currency_kb,
    payment_confirm_kb,
    payment_date_kb,
    review_kb,
    student_card_kb,
    students_list_kb,
    teacher_menu_kb,
)
from app.config import settings
from app.models import Broadcast, Payment, PaymentStatus, Student, StudentStatus
from app.services import notify
from app.services.backup import sqlite_backup, sqlite_path
from app.services.money import parse_package
from app.services.review import today_local
from app.services.students import (
    active_students,
    approve_student,
    confirm_payment,
    count_by_status,
    date_suggestions,
    due_students,
    list_students,
    parse_date,
    pending_payments,
    record_payment_by_teacher,
    reject_payment,
    set_payment_date,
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
    package = State()
    date = State()
    note = State()


class PaymentForm(StatesGroup):
    package = State()  # своя сумма/занятия
    date = State()  # своя дата следующей оплаты


class BroadcastForm(StatesGroup):
    message = State()


async def _edit_message(
    message: Message, text: str, kb: InlineKeyboardMarkup | None = None
) -> None:
    """Текст — edit_text; фото/файл (чек ученика) — меняем подпись."""
    with contextlib.suppress(TelegramBadRequest):  # «message is not modified» и т.п.
        if message.text is not None:
            await message.edit_text(text, reply_markup=kb)
        else:
            await message.edit_caption(caption=text[:1024], reply_markup=kb)


async def _edit(callback: CallbackQuery, text: str, kb: InlineKeyboardMarkup | None = None) -> None:
    await _edit_message(callback.message, text, kb)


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


ASK = {
    "package": (EditStudent.package, texts.ask_package),
    "date": (EditStudent.date, lambda: texts.ASK_DATE),
    "note": (EditStudent.note, lambda: texts.ASK_NOTE),
}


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
            ok = await _remind(bot, session, student)
            toast = texts.REVIEW_SENT if ok else texts.REVIEW_FAILED
        case "paid":
            await _start_teacher_payment(callback.message, session, student)
            await callback.answer()
            return
        case "currency":
            await _edit(callback, texts.CHOOSE_CURRENCY, currency_kb(student))
            await callback.answer()
            return
        case "package" | "date" | "note":
            new_state, prompt = ASK[callback_data.action]
            await state.set_state(new_state)
            await state.update_data(student_id=student.id)
            await callback.message.answer(prompt(), reply_markup=cancel_kb())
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


@router.message(EditStudent.package, F.text, NOT_MENU)
async def set_package(message: Message, state: FSMContext, session: AsyncSession) -> None:
    parsed = parse_package(message.text, settings.currency_list)
    if parsed is None:
        await message.answer(texts.bad_package(), reply_markup=cancel_kb())
        return
    if student := await _student_from_state(state, session):
        student.lessons_per_package, student.price, currency = parsed
        if currency:
            student.currency = currency
        await _save_and_show(message, state, session, student)


@router.callback_query(SetCurrency.filter())
async def set_currency(
    callback: CallbackQuery, callback_data: SetCurrency, session: AsyncSession
) -> None:
    student = await session.get(Student, callback_data.id)
    if not student or callback_data.code not in settings.currency_list:
        await callback.answer(texts.NOT_FOUND, show_alert=True)
        return
    student.currency = callback_data.code
    await session.commit()
    await _edit(callback, texts.student_card(student), student_card_kb(student))
    await callback.answer(f"Валюта: {callback_data.code}")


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


async def _remind(bot: Bot, session: AsyncSession, student: Student) -> bool:
    ok = await notify.send_reminder(bot, student)
    if ok:
        student.reminded_at = datetime.now(UTC)
        await session.commit()
    return ok


async def _start_teacher_payment(message: Message, session: AsyncSession, student: Student) -> None:
    """Учитель сам отмечает оплату: создаём запись и спрашиваем, какой пакет оплачен."""
    payment = await record_payment_by_teacher(session, student)
    await session.commit()
    await message.answer(texts.teacher_payment(payment), reply_markup=payment_confirm_kb(payment))


async def _ask_date(message: Message, payment: Payment, header: str, edit: bool) -> None:
    text = f"{header}\n\n{texts.ask_payment_date(payment.student)}"
    kb = payment_date_kb(payment.id, date_suggestions(payment.student, today_local()))
    if edit and message.text is not None:
        await _edit_message(message, text, kb)
    else:
        if edit:  # чек: оставляем фото, убираем кнопки, шаг с датой — отдельным сообщением
            await _edit_message(message, f"{message.html_text}\n\n<i>{header}</i>")
        await message.answer(text, reply_markup=kb)


@router.message(F.text == texts.BTN_PAYMENTS)
async def payments(message: Message, state: FSMContext, session: AsyncSession, bot: Bot) -> None:
    await state.clear()
    pending = await pending_payments(session)
    if not pending:
        await message.answer(texts.NO_PENDING_PAYMENTS)
    for p in pending:
        text = texts.teacher_payment(p)
        if p.receipt_message_id and await notify.send_receipt(bot, message.chat.id, p, text):
            continue
        await message.answer(text, reply_markup=payment_confirm_kb(p))

    today = today_local()
    for student in await due_students(session, today + timedelta(days=settings.review_days_before)):
        await message.answer(texts.review_item(student, today), reply_markup=review_kb(student))
    await message.answer(texts.upcoming(await upcoming_payments(session)))


@router.callback_query(TeacherAction.filter())
async def new_student_action(
    callback: CallbackQuery, callback_data: TeacherAction, session: AsyncSession, bot: Bot
) -> None:
    """Кнопки под уведомлением о новом ученике."""
    student = await session.get(Student, callback_data.id)
    if not student:
        await callback.answer(texts.NOT_FOUND, show_alert=True)
        return
    if callback_data.action == "approve":
        if approve_student(student):
            await session.commit()
            await notify.notify_approved(bot, student)
        result = "✅ Ученик подтверждён — задайте ему пакет и дату оплаты в «👥 Ученики»"
    else:
        student.status = StudentStatus.blocked
        await session.commit()
        result = "🚫 Ученик отклонён"
    await _edit(callback, f"{callback.message.html_text}\n\n<i>{result}</i>")
    await callback.answer()


@router.callback_query(PayAction.filter())
async def payment_action(
    callback: CallbackQuery,
    callback_data: PayAction,
    session: AsyncSession,
    state: FSMContext,
    bot: Bot,
) -> None:
    payment = await session.get(Payment, callback_data.id)
    if not payment:
        await callback.answer("Оплата не найдена", show_alert=True)
        return
    if payment.status != PaymentStatus.pending:
        # кнопки под старым сообщением (например, чек пришёл дважды) — повторно не обрабатываем
        await callback.answer(texts.PAYMENT_ALREADY_HANDLED, show_alert=True)
        with contextlib.suppress(TelegramBadRequest):
            await callback.message.edit_reply_markup(reply_markup=None)
        return
    match callback_data.action:
        case "std":
            confirm_payment(payment)
            await session.commit()
            await _ask_date(callback.message, payment, texts.payment_accepted(payment), edit=True)
        case "custom":
            await state.set_state(PaymentForm.package)
            await state.update_data(payment_id=payment.id)
            await callback.message.answer(
                texts.ask_payment_package(payment.student), reply_markup=cancel_kb()
            )
        case "reject":
            reject_payment(payment)
            await session.commit()
            await notify.notify_payment_rejected(bot, payment)
            await _edit(
                callback, f"{callback.message.html_text}\n\n<i>{texts.PAYMENT_REJECTED_NOTE}</i>"
            )
    await callback.answer()


@router.message(PaymentForm.package, F.text, NOT_MENU)
async def payment_custom_package(
    message: Message, state: FSMContext, session: AsyncSession
) -> None:
    parsed = parse_package(message.text, settings.currency_list)
    if parsed is None:
        await message.answer(texts.bad_package(), reply_markup=cancel_kb())
        return
    payment = await session.get(Payment, (await state.get_data()).get("payment_id", 0))
    await state.clear()
    if not payment:
        await message.answer("Оплата не найдена")
        return
    lessons, amount, currency = parsed
    confirm_payment(payment, lessons=lessons, amount=amount, currency=currency or payment.currency)
    await session.commit()
    await _ask_date(message, payment, texts.payment_accepted(payment), edit=False)


async def _finish_payment(
    message: Message, session: AsyncSession, bot: Bot, payment: Payment, new_date, edit: bool
) -> None:
    set_payment_date(payment, payment.student, new_date)
    await session.commit()
    await notify.notify_payment_confirmed(bot, payment.student, payment)
    text = f"{texts.payment_accepted(payment)}\n{texts.payment_date_set(payment.student)}"
    if edit:
        await _edit_message(message, text)
    else:
        await message.answer(text)


@router.callback_query(PayDate.filter())
async def payment_date_choice(
    callback: CallbackQuery,
    callback_data: PayDate,
    session: AsyncSession,
    bot: Bot,
    state: FSMContext,
) -> None:
    payment = await session.get(Payment, callback_data.id)
    if not payment:
        await callback.answer("Оплата не найдена", show_alert=True)
        return
    if callback_data.days == -1:
        await state.set_state(PaymentForm.date)
        await state.update_data(payment_id=payment.id)
        await callback.message.answer(texts.ASK_DATE, reply_markup=cancel_kb())
        await callback.answer()
        return
    new_date = None
    if callback_data.days > 0:
        base = payment.student.next_payment_date or today_local()
        new_date = base + timedelta(days=callback_data.days)
    await _finish_payment(callback.message, session, bot, payment, new_date, edit=True)
    await callback.answer()


@router.message(PaymentForm.date, F.text, NOT_MENU)
async def payment_custom_date(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot
) -> None:
    value = message.text.strip()
    new_date = parse_date(value)
    if new_date is None:
        await message.answer(texts.BAD_DATE, reply_markup=cancel_kb())
        return
    payment = await session.get(Payment, (await state.get_data()).get("payment_id", 0))
    await state.clear()
    if payment:
        await _finish_payment(message, session, bot, payment, new_date, edit=False)


# ---------- ревью напоминаний ----------


@router.callback_query(Review.filter())
async def review_action(
    callback: CallbackQuery,
    callback_data: Review,
    session: AsyncSession,
    bot: Bot,
    state: FSMContext,
) -> None:
    student = await session.get(Student, callback_data.id)
    if not student:
        await callback.answer(texts.NOT_FOUND, show_alert=True)
        return
    header = callback.message.html_text
    match callback_data.action:
        case "send":
            ok = await _remind(bot, session, student)
            await _edit(
                callback, f"{header}\n\n<i>{texts.REVIEW_SENT if ok else texts.REVIEW_FAILED}</i>"
            )
        case "skip":
            await _edit(callback, f"{header}\n\n<i>{texts.REVIEW_SKIPPED}</i>")
        case "paid":
            await _start_teacher_payment(callback.message, session, student)
        case "date":
            await state.set_state(EditStudent.date)
            await state.update_data(student_id=student.id)
            await callback.message.answer(texts.ASK_DATE, reply_markup=cancel_kb())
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
    session.add(Broadcast(text=texts.reminder(), sent_count=sent, failed_count=failed))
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
