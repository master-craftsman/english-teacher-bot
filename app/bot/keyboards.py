from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from app import texts

PAID_CALLBACK = "paid"


class TeacherAction(CallbackData, prefix="t"):
    action: str  # approve | block | confirm | reject
    id: int


def main_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=texts.MY_PAYMENT_BUTTON)]],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder=texts.INPUT_PLACEHOLDER,
    )


def paid_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=texts.PAID_BUTTON, callback_data=PAID_CALLBACK)]
        ]
    )


def teacher_student_kb(student_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Подтвердить",
                    callback_data=TeacherAction(action="approve", id=student_id).pack(),
                ),
                InlineKeyboardButton(
                    text="🚫 Отклонить",
                    callback_data=TeacherAction(action="block", id=student_id).pack(),
                ),
            ]
        ]
    )


def teacher_payment_kb(payment_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Оплата пришла",
                    callback_data=TeacherAction(action="confirm", id=payment_id).pack(),
                ),
                InlineKeyboardButton(
                    text="❌ Не пришла",
                    callback_data=TeacherAction(action="reject", id=payment_id).pack(),
                ),
            ]
        ]
    )
