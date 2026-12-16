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


# =====================================================================
# Учитель
# =====================================================================

BTN_STUDENTS = "👥 Ученики"
BTN_PAYMENTS = "💰 Оплаты"
BTN_BROADCAST = "📣 Рассылка"
BTN_REMIND_ALL = "🔔 Напомнить всем"
BTN_BACKUP = "💾 Бэкап"
BTN_CANCEL = "✖️ Отмена"

STATUS_LABELS = {
    "pending": "⏳ Ждёт подтверждения",
    "active": "✅ Активен",
    "blocked": "🚫 Заблокирован",
}
STATUS_TABS = {"pending": "⏳ Новые", "active": "✅ Активные", "blocked": "🚫 Архив"}

CANCELLED = "Отменено."
NOT_FOUND = "Ученик не найден"
NO_PENDING_PAYMENTS = "Оплат на проверке нет ✅"
BACKUP_ONLY_SQLITE = (
    "Бэкап через бота доступен только для SQLite. "
    "Для MySQL/PostgreSQL используйте резервное копирование самой базы."
)
BROADCAST_PROMPT = (
    "📣 Пришлите сообщение для рассылки — текст, фото, видео, файл или голосовое.\n"
    "Его получат все активные ученики. Форматирование сохранится."
)

ASK_PRICE = "💵 Введите новую стоимость абонемента в рублях, например <code>6000</code>"
ASK_DATE = (
    "📅 Введите дату следующей оплаты: <code>28.12.2026</code> или <code>28.12</code>.\n"
    "Чтобы убрать дату — отправьте <code>-</code>"
)
ASK_NOTE = "📝 Введите заметку об ученике. Чтобы удалить — отправьте <code>-</code>"
BAD_PRICE = "Не понял сумму. Введите число, например <code>6000</code>"
BAD_DATE = "Не понял дату. Формат: <code>28.12.2026</code> или <code>28.12</code>"


def _handle(username: str | None) -> str:
    return f" (@{username})" if username else ""


def teacher_menu(counts: dict, pending_payments: int) -> str:
    lines = [f"👩‍🏫 <b>{settings.school_title}</b> — кабинет учителя\n"]
    lines.append(f"✅ Активных учеников: {counts.get('active', 0)}")
    if counts.get("pending"):
        lines.append(f"⏳ Ждут подтверждения: {counts['pending']}")
    if pending_payments:
        lines.append(f"💰 Оплат на проверке: {pending_payments}")
    return "\n".join(lines)


def students_header(counts: dict, status: str, page: int, pages: int) -> str:
    title = f"👥 <b>Ученики</b> — {STATUS_TABS[status].split(' ', 1)[1].lower()}"
    if not counts.get(status):
        return f"{title}\n\nЗдесь пока никого нет."
    suffix = f" · стр. {page + 1}/{pages}" if pages > 1 else ""
    return f"{title}: {counts[status]}{suffix}\n\nВыберите ученика:"


def student_button(name: str, next_date: date | None, status: str) -> str:
    if status == "active":
        return f"{name} · {fmt_date(next_date) if next_date else 'без даты'}"
    return name


def student_card(student) -> str:
    lines = [
        f"<b>{student.full_name}</b>{_handle(student.username)}",
        "",
        f"Статус: {STATUS_LABELS[student.status.value]}",
        f"Стоимость: {student.price} ₽",
        f"Следующая оплата: {fmt_date(student.next_payment_date)}",
    ]
    if student.note:
        lines.append(f"Заметка: {student.note}")
    if student.created_at:
        lines.append(f"В боте с {fmt_date(student.created_at.date())}")
    return "\n".join(lines)


def teacher_new_student(name: str, username: str | None) -> str:
    return f"🆕 Новый ученик зарегистрировался: <b>{name}</b>{_handle(username)}"


def teacher_payment(name: str, username: str | None, amount: int) -> str:
    return f"💰 <b>{name}</b>{_handle(username)} отметил(а) оплату: {amount} ₽"


def upcoming(students: list) -> str:
    if not students:
        return "📅 Ближайших оплат нет — ни у кого не назначена дата."
    today = date.today()
    lines = ["📅 <b>Ближайшие оплаты</b>"]
    for s in students:
        mark = (
            "🔴"
            if s.next_payment_date < today
            else "🟡"
            if (s.next_payment_date - today).days <= 3
            else "⚪️"
        )
        lines.append(f"{mark} {fmt_date(s.next_payment_date)} — {s.full_name}, {s.price} ₽")
    return "\n".join(lines)


def confirm_broadcast(n: int) -> str:
    return f"Отправить это сообщение {n} {plural(n, 'ученику', 'ученикам', 'ученикам')}?"


def confirm_remind_all(n: int) -> str:
    who = f"{n} {plural(n, 'активному ученику', 'активным ученикам', 'активным ученикам')}"
    return f"Отправить напоминание об оплате {who}?\n\n———\n{REMINDER}"


def sending(n: int) -> str:
    return f"⏳ Отправляю {n}…"


def delivered(sent: int, failed: int) -> str:
    text = f"✅ Доставлено: {sent}"
    if failed:
        text += f"\n⚠️ Не доставлено: {failed} (ученик заблокировал бота или удалил аккаунт)"
    return text
