"""Все тексты бота в одном месте — удобно править без лазания по хендлерам."""

from datetime import date

from app.config import settings


def plural(n: int, one: str, few: str, many: str) -> str:
    """plural(24, "час", "часа", "часов") -> "часа"."""
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


_DEADLINE = settings.payment_deadline_hours
_DEADLINE_TEXT = f"{_DEADLINE} {plural(_DEADLINE, 'час', 'часа', 'часов')}"

MY_PAYMENT_BUTTON = "💳 Моя оплата"
PAID_BUTTON = "✅ Оплачено"
INPUT_PLACEHOLDER = "Выберите действие"

REGISTERED = (
    "Здравствуйте!\n\n"
    "Вы зарегистрировались в боте.\n"
    "После подтверждения преподавателем вы будете получать уведомления об оплате."
)
ALREADY_PENDING = (
    "Ваша заявка ещё на рассмотрении у преподавателя. Как только её подтвердят — я напишу."
)
BLOCKED = "Доступ к боту закрыт. Если это ошибка — напишите преподавателю."
WELCOME_BACK = (
    f"С возвращением! Нажмите «{MY_PAYMENT_BUTTON}», чтобы посмотреть информацию об оплате."
)

APPROVED = (
    "✅ Преподаватель подтвердил вас.\n\n"
    "Теперь вы можете смотреть информацию об оплате.\n"
    f"Для этого нажмите кнопку «{MY_PAYMENT_BUTTON}»."
)

REMINDER = (
    "<b>Hey there!</b>\n\n"
    "У вас прошёл последний урок по абонементу.\n\n"
    f"Пожалуйста, внесите оплату не позднее чем за {_DEADLINE_TEXT} "
    "до следующего занятия ❤️\n\n"
    "Ссылка на оплату закреплена в чате. По возможности выбирайте оплату <b>через СБП</b>.\n\n"
    "После оплаты отправьте чек или скриншот в личные сообщения преподавателю "
    f"и нажмите кнопку «<b>{PAID_BUTTON}</b>» в боте."
)

PAYMENT_REPORTED = "Спасибо!\n\nСообщение об оплате отправлено преподавателю."


def fmt_date(d: date | None) -> str:
    return d.strftime("%d.%m.%Y") if d else "не назначена"


def payment_info(price: int, next_date: date | None) -> str:
    return (
        "💳 <b>Информация об оплате</b>\n\n"
        f"Стоимость: {price} ₽\n"
        f"Дата следующей оплаты: {fmt_date(next_date)}"
    )


def payment_confirmed(next_date: date | None) -> str:
    return f"✅ Преподаватель подтвердил оплату.\nДата следующей оплаты: {fmt_date(next_date)}"


# --- уведомления учителю ---


def teacher_new_student(name: str, username: str | None) -> str:
    handle = f" (@{username})" if username else ""
    return f"🆕 Новый ученик зарегистрировался: <b>{name}</b>{handle}"


def teacher_payment(name: str, username: str | None, amount: int) -> str:
    handle = f" (@{username})" if username else ""
    return f"💰 <b>{name}</b>{handle} отметил(а) оплату: {amount} ₽"
