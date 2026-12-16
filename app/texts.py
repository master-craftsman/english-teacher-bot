"""Все тексты бота в одном месте — удобно править без лазания по хендлерам."""

from datetime import date

from app.config import settings
from app.services.money import money, symbol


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


PAYMENT_REPORTED = "Спасибо!\n\nСообщение об оплате отправлено преподавателю."
PAYMENT_REPORTED_WITH_RECEIPT = "Спасибо!\n\nСообщение об оплате и чек отправлены преподавателю."
ASK_RECEIPT = (
    "📎 Пришлите, пожалуйста, <b>чек об оплате</b> прямо сюда: фото/скриншот, PDF "
    "или ссылку на чек.\nЯ перешлю его преподавателю."
)
RECEIPT_EXPECTED = "Пришлите чек фото, PDF-файлом или ссылкой — или нажмите «Отправить без чека»."
NO_RECEIPT_BUTTON = "Отправить без чека"
PAYMENT_ALREADY_REPORTED = (
    "Оплата уже отмечена — ждём подтверждения преподавателя. Чек можно прислать сюда."
)


def fmt_date(d: date | None) -> str:
    return d.strftime("%d.%m.%Y") if d else "не назначена"


def lessons_text(n: int | None) -> str:
    if not n:
        return "—"
    return f"{n} {plural(n, 'занятие', 'занятия', 'занятий')}"


def package_text(lessons: int | None, amount, currency: str) -> str:
    """«6000 ₽ за 8 занятий»"""
    return (
        f"{money(amount, currency)} за {lessons_text(lessons)}"
        if lessons
        else money(amount, currency)
    )


def payment_info(student) -> str:
    return (
        "💳 <b>Информация об оплате</b>\n\n"
        f"Стоимость: {package_text(student.lessons_per_package, student.price, student.currency)}\n"
        f"Дата следующей оплаты: {fmt_date(student.next_payment_date)}"
    )


def reminder(student=None) -> str:
    """Напоминание «Hey there!». С учеником — с его суммой и числом занятий."""
    due = ""
    if student is not None:
        pkg = package_text(student.lessons_per_package, student.price, student.currency)
        due = f"К оплате: <b>{pkg}</b>\n\n"
    return (
        "<b>Hey there!</b>\n\n"
        "У вас прошёл последний урок по абонементу.\n\n"
        f"{due}"
        f"Пожалуйста, внесите оплату не позднее чем за {_DEADLINE_TEXT} "
        "до следующего занятия ❤️\n\n"
        "Ссылка на оплату закреплена в чате. По возможности выбирайте оплату <b>через СБП</b>.\n\n"
        f"После оплаты нажмите кнопку «<b>{PAID_BUTTON}</b>» и прикрепите чек или скриншот "
        "прямо сюда, в бот."
    )


def payment_rejected(payment) -> str:
    pkg = package_text(payment.lessons, payment.amount, payment.currency)
    return (
        "😔 К сожалению, мы не получили вашу оплату "
        f"({pkg}).\n\n"
        "Проверьте, пожалуйста, перевод и попробуйте ещё раз. Если вы уверены, что всё оплачено, — "
        f"нажмите «{PAID_BUTTON}» и пришлите чек, или напишите преподавателю."
    )


def payment_confirmed(payment, next_date: date | None) -> str:
    return (
        f"✅ Преподаватель подтвердил оплату: {package_text(payment.lessons, payment.amount, payment.currency)}.\n"
        f"Дата следующей оплаты: {fmt_date(next_date)}"
    )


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


def ask_package() -> str:
    return (
        "📦 Введите пакет: <b>сколько занятий</b> и <b>сумма</b>, при желании валюта.\n"
        "Например: <code>8 6000</code>, <code>2 1800</code>, <code>4 100 USD</code>, <code>2 25,50 €</code>\n"
        f"Валюты: {currencies_hint()}"
    )


def ask_payment_package(student) -> str:
    return (
        f"✏️ Сколько занятий и на какую сумму оплатил(а) <b>{student.full_name}</b>?\n"
        "Например: <code>2 1800</code> или <code>4 100 USD</code>.\n"
        f"Без валюты — {student.currency} ({symbol(student.currency)}). Валюты: {currencies_hint()}"
    )


def currencies_hint() -> str:
    return ", ".join(f"{c} {symbol(c)}" for c in settings.currency_list)


def bad_package() -> str:
    return (
        "Не понял. Нужно: <b>занятий сумма [валюта]</b>, например <code>8 6000</code> "
        f"или <code>4 100 USD</code>.\nВалюты: {currencies_hint()}"
    )


CHOOSE_CURRENCY = "💱 Выберите валюту для ученика:"
ASK_DATE = (
    "📅 Введите дату следующей оплаты — дату последнего оплаченного занятия:\n"
    "<code>28.12.2026</code> или <code>28.12</code>. Чтобы убрать дату — <code>-</code>"
)
ASK_NOTE = "📝 Введите заметку об ученике. Чтобы удалить — отправьте <code>-</code>"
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
        f"Пакет: {package_text(student.lessons_per_package, student.price, student.currency)}",
        f"Дата следующей оплаты: {fmt_date(student.next_payment_date)}",
    ]
    if student.reminded_at:
        lines.append(f"Последнее напоминание: {fmt_date(student.reminded_at.date())}")
    if student.note:
        lines.append(f"Заметка: {student.note}")
    if student.created_at:
        lines.append(f"В боте с {fmt_date(student.created_at.date())}")
    return "\n".join(lines)


def teacher_new_student(name: str, username: str | None) -> str:
    return f"🆕 Новый ученик зарегистрировался: <b>{name}</b>{_handle(username)}"


def teacher_payment(payment, receipt_forwarded: bool = False) -> str:
    st = payment.student
    if receipt_forwarded:
        receipt = "🧾 Чек — сообщением выше"
    elif payment.receipt_message_id:
        receipt = "🧾 Чек был, но переслать не удалось (ученик удалил сообщение?)"
    else:
        receipt = "🧾 Без чека"
    return (
        f"💰 <b>{st.full_name}</b>{_handle(st.username)} отметил(а) оплату.\n"
        f"Обычный пакет: {package_text(payment.lessons, payment.amount, payment.currency)}\n"
        f"{receipt}"
    )


PAYMENT_ALREADY_HANDLED = "Эта оплата уже обработана"


def payment_accepted(payment) -> str:
    return (
        f"✅ Оплата подтверждена: {package_text(payment.lessons, payment.amount, payment.currency)}"
    )


def ask_payment_date(student) -> str:
    return (
        f"📅 До какой даты оплачено у <b>{student.full_name}</b>?\n"
        "Укажите дату последнего оплаченного занятия — она станет датой следующей оплаты.\n"
        f"Сейчас: {fmt_date(student.next_payment_date)}"
    )


def payment_date_set(student) -> str:
    return f"📅 Дата следующей оплаты: {fmt_date(student.next_payment_date)} — ученику отправлено подтверждение"


def review_header(n: int) -> str:
    return (
        f"📋 <b>Ревью напоминаний</b> — подошла дата оплаты у {n} "
        f"{plural(n, 'ученика', 'учеников', 'учеников')}.\n"
        "Решите по каждому: напомнить, отметить оплату, перенести дату или пропустить."
    )


def review_item(student, today: date) -> str:
    d = student.next_payment_date
    when = (
        "сегодня" if d == today else ("просрочено с " + fmt_date(d) if d < today else fmt_date(d))
    )
    lines = [
        f"🔔 <b>{student.full_name}</b>{_handle(student.username)}",
        f"Последнее оплаченное занятие: {fmt_date(d)} ({when})",
        f"Пакет: {package_text(student.lessons_per_package, student.price, student.currency)}",
    ]
    if student.reminded_at:
        lines.append(f"Напоминали: {fmt_date(student.reminded_at.date())}")
    return "\n".join(lines)


REVIEW_SENT = "🔔 Напоминание отправлено"
PAYMENT_REJECTED_NOTE = "❌ Оплата отклонена — ученику отправлено сообщение"
REVIEW_SKIPPED = "⏭ Пропущено — ученик останется в «💰 Оплаты», пока не сменится дата"
REVIEW_FAILED = "⚠️ Не доставлено — ученик заблокировал бота?"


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
        pkg = package_text(s.lessons_per_package, s.price, s.currency)
        lines.append(f"{mark} {fmt_date(s.next_payment_date)} — {s.full_name}, {pkg}")
    return "\n".join(lines)


def confirm_broadcast(n: int) -> str:
    return f"Отправить это сообщение {n} {plural(n, 'ученику', 'ученикам', 'ученикам')}?"


def confirm_remind_all(n: int) -> str:
    who = f"{n} {plural(n, 'активному ученику', 'активным ученикам', 'активным ученикам')}"
    return (
        f"Отправить напоминание об оплате {who}?\n"
        "У каждого в тексте будет его сумма и число занятий.\n\n———\n"
        f"{reminder()}"
    )


def sending(n: int) -> str:
    return f"⏳ Отправляю {n}…"


def delivered(sent: int, failed: int) -> str:
    text = f"✅ Доставлено: {sent}"
    if failed:
        text += f"\n⚠️ Не доставлено: {failed} (ученик заблокировал бота или удалил аккаунт)"
    return text
