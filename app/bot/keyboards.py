from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from app import texts
from app.models import Student, StudentStatus

PAID_CALLBACK = "paid"


class TeacherAction(CallbackData, prefix="t"):
    """Кнопки под уведомлениями учителю."""

    action: str  # approve | block | confirm | reject
    id: int


class StudentList(CallbackData, prefix="sl"):
    status: str
    page: int = 0


class StudentCard(CallbackData, prefix="sc"):
    # open | approve | block | unblock | remind | paid | price | date | note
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


def teacher_payment_kb(payment_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn("✅ Оплата пришла", TeacherAction(action="confirm", id=payment_id)),
                _btn("❌ Не пришла", TeacherAction(action="reject", id=payment_id)),
            ]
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
            [_btn("💵 Цена", act("price")), _btn("📅 Дата оплаты", act("date"))],
            [_btn("📝 Заметка", act("note")), _btn("🚫 В архив", act("block"))],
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
