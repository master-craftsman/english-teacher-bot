from datetime import date

from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from app import texts
from app.config import settings
from app.models import Payment, Student, StudentStatus
from app.services.money import money, symbol

PAID_CALLBACK = "paid"
NO_RECEIPT_CALLBACK = "paid_noreceipt"


class TeacherAction(CallbackData, prefix="t"):
    """Кнопки под уведомлением о новом ученике."""

    action: str  # approve | block
    id: int


class PayAction(CallbackData, prefix="p"):
    """Подтверждение оплаты: std — по пакету, custom — ввести своё, reject — не пришла."""

    action: str
    id: int  # payment id


class PayDate(CallbackData, prefix="pd"):
    """Дата следующей оплаты после подтверждения: days > 0 — +N дней, 0 — оставить, -1 — ввести."""

    id: int  # payment id
    days: int


class SetCurrency(CallbackData, prefix="cur"):
    id: int  # student id
    code: str


class Review(CallbackData, prefix="rv"):
    action: str  # send | paid | date | skip
    id: int  # student id


class StudentList(CallbackData, prefix="sl"):
    status: str
    page: int = 0


class StudentCard(CallbackData, prefix="sc"):
    # open | approve | block | unblock | remind | paid | package | currency | date | note
    action: str
    id: int


class Confirm(CallbackData, prefix="cf"):
    action: str  # broadcast | remind_all | cancel


def _btn(text: str, data: CallbackData | str) -> InlineKeyboardButton:
    return InlineKeyboardButton(
        text=text, callback_data=data if isinstance(data, str) else data.pack()
    )


# ---------- ученик ----------


def main_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=texts.MY_PAYMENT_BUTTON)]],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder=texts.INPUT_PLACEHOLDER,
    )


def paid_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_btn(texts.PAID_BUTTON, PAID_CALLBACK)]])


def receipt_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn(texts.NO_RECEIPT_BUTTON, NO_RECEIPT_CALLBACK)]]
    )


# ---------- учитель ----------


def teacher_menu_kb() -> ReplyKeyboardMarkup:
    rows = [
        [texts.BTN_STUDENTS, texts.BTN_PAYMENTS],
        [texts.BTN_BROADCAST, texts.BTN_REMIND_ALL],
        [texts.BTN_BACKUP],
    ]
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=t) for t in row] for row in rows],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder=texts.INPUT_PLACEHOLDER,
    )


def teacher_student_kb(student_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn("✅ Подтвердить", TeacherAction(action="approve", id=student_id)),
                _btn("🚫 Отклонить", TeacherAction(action="block", id=student_id)),
            ]
        ]
    )


def payment_confirm_kb(payment: Payment) -> InlineKeyboardMarkup:
    std = f"✅ {payment.lessons or '?'} зан. · {money(payment.amount, payment.currency)}"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn(std, PayAction(action="std", id=payment.id))],
            [
                _btn("✏️ Другая сумма / занятия", PayAction(action="custom", id=payment.id)),
                _btn("❌ Не пришла", PayAction(action="reject", id=payment.id)),
            ],
        ]
    )


def payment_date_kb(payment_id: int, suggestions: list[tuple[int, date]]) -> InlineKeyboardMarkup:
    weeks = {7: "+1 нед", 14: "+2 нед", 28: "+4 нед"}
    row = [
        _btn(f"{weeks.get(days, f'+{days} дн')} → {d:%d.%m}", PayDate(id=payment_id, days=days))
        for days, d in suggestions
    ]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            row,
            [
                _btn("📅 Ввести дату", PayDate(id=payment_id, days=-1)),
                _btn("Оставить как есть", PayDate(id=payment_id, days=0)),
            ],
        ]
    )


def currency_kb(student: Student) -> InlineKeyboardMarkup:
    buttons = [
        _btn(
            f"{'• ' if code == student.currency else ''}{code} {symbol(code)}",
            SetCurrency(id=student.id, code=code),
        )
        for code in settings.currency_list
    ]
    rows = [buttons[i : i + 3] for i in range(0, len(buttons), 3)]
    rows.append([_btn("⬅️ Назад", StudentCard(action="open", id=student.id))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def review_kb(student: Student) -> InlineKeyboardMarkup:
    def act(action: str) -> Review:
        return Review(action=action, id=student.id)

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("🔔 Напомнить", act("send")), _btn("✅ Уже оплатил", act("paid"))],
            [_btn("📅 Другая дата", act("date")), _btn("⏭ Пропустить", act("skip"))],
        ]
    )


def students_list_kb(
    counts: dict[str, int], status: str, students: list[Student], page: int, pages: int
) -> InlineKeyboardMarkup:
    tabs = [
        _btn(
            f"{'• ' if s == status else ''}{texts.STATUS_TABS[s].split(' ')[0]} {counts.get(s, 0)}",
            StudentList(status=s),
        )
        for s in ("pending", "active", "blocked")
    ]
    rows = [tabs]
    rows += [
        [
            _btn(
                texts.student_button(st.full_name, st.next_payment_date, status),
                StudentCard(action="open", id=st.id),
            )
        ]
        for st in students
    ]
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(_btn("◀️", StudentList(status=status, page=page - 1)))
        nav.append(_btn(f"{page + 1}/{pages}", StudentList(status=status, page=page)))
        if page < pages - 1:
            nav.append(_btn("▶️", StudentList(status=status, page=page + 1)))
        rows.append(nav)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def student_card_kb(student: Student) -> InlineKeyboardMarkup:
    def act(action: str) -> StudentCard:
        return StudentCard(action=action, id=student.id)

    if student.status == StudentStatus.pending:
        rows = [[_btn("✅ Подтвердить", act("approve")), _btn("🚫 Отклонить", act("block"))]]
    elif student.status == StudentStatus.active:
        rows = [
            [_btn("🔔 Напомнить об оплате", act("remind"))],
            [_btn("✅ Оплата получена", act("paid"))],
            [_btn("📦 Пакет и цена", act("package")), _btn("💱 Валюта", act("currency"))],
            [_btn("📅 Дата оплаты", act("date")), _btn("📝 Заметка", act("note"))],
            [_btn("🚫 В архив", act("block"))],
        ]
    else:
        rows = [[_btn("♻️ Вернуть", act("unblock")), _btn("📝 Заметка", act("note"))]]
    rows.append([_btn("⬅️ К списку", StudentList(status=student.status.value))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def confirm_kb(action: str, label: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn(label, Confirm(action=action)), _btn(texts.BTN_CANCEL, Confirm(action="cancel"))]
        ]
    )


def cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn(texts.BTN_CANCEL, Confirm(action="cancel"))]]
    )
