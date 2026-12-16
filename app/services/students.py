"""Бизнес-логика без зависимости от Telegram — используется хендлерами ученика и учителя."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Payment, PaymentStatus, Student, StudentStatus


async def get_student_by_tg(session: AsyncSession, tg_id: int) -> Student | None:
    return await session.scalar(select(Student).where(Student.tg_id == tg_id))


async def register_student(
    session: AsyncSession, tg_id: int, username: str | None, full_name: str
) -> tuple[Student, bool]:
    """Возвращает (ученик, создан_ли_сейчас). Обновляет имя/ник, если поменялись."""
    student = await get_student_by_tg(session, tg_id)
    if student:
        student.username = username
        student.full_name = full_name
        return student, False
    student = Student(
        tg_id=tg_id,
        username=username,
        full_name=full_name,
        price=settings.default_price,
        currency=settings.default_currency,
        lessons_per_package=settings.default_lessons,
        status=StudentStatus.pending,
    )
    session.add(student)
    try:
        await session.flush()
    except IntegrityError:
        # Параллельный /start того же пользователя успел создать запись первым
        # (например, несколько /start накопились, пока бот был offline).
        # Регистрация — первая запись в этой сессии, поэтому откат ничего лишнего не теряет.
        await session.rollback()
        existing = await get_student_by_tg(session, tg_id)
        if existing is None:
            raise
        return existing, False
    return student, True


async def active_students(session: AsyncSession) -> list[Student]:
    result = await session.scalars(select(Student).where(Student.status == StudentStatus.active))
    return list(result)


def approve_student(student: Student) -> bool:
    """True, если статус действительно поменялся (значит, надо уведомить ученика)."""
    if student.status == StudentStatus.active:
        return False
    student.status = StudentStatus.active
    return True


async def report_payment(session: AsyncSession, student: Student) -> tuple[Payment, bool]:
    """Ученик нажал «Оплачено». Повторные нажатия не плодят записи."""
    existing = await session.scalar(
        select(Payment).where(
            Payment.student_id == student.id, Payment.status == PaymentStatus.pending
        )
    )
    if existing:
        return existing, False
    payment = Payment(
        student_id=student.id,
        amount=student.price,
        currency=student.currency,
        lessons=student.lessons_per_package,
        status=PaymentStatus.pending,
    )
    session.add(payment)
    await session.flush()
    return payment, True


def confirm_payment(
    payment: Payment,
    lessons: int | None = None,
    amount: Decimal | None = None,
    currency: str | None = None,
) -> bool:
    """Подтверждает оплату. Занятия/сумма/валюта — если ученик заплатил не по своему пакету.

    Дату следующей оплаты ставит учитель отдельным шагом (set_payment_date).
    """
    if payment.status == PaymentStatus.confirmed:
        return False
    if lessons is not None:
        payment.lessons = lessons
    if amount is not None:
        payment.amount = amount
    if currency is not None:
        payment.currency = currency
    payment.status = PaymentStatus.confirmed
    payment.confirmed_at = datetime.now(UTC)
    return True


def set_payment_date(payment: Payment, student: Student, new_date: date | None) -> None:
    """Дата следующей оплаты (последнее оплаченное занятие) после подтверждённой оплаты.

    None — оставить прежнюю дату.
    """
    if new_date is not None:
        student.next_payment_date = new_date
    payment.paid_until = student.next_payment_date


def date_suggestions(student: Student, today: date, weeks=(1, 2, 4)) -> list[tuple[int, date]]:
    """Варианты «+N недель» от прежней даты оплаты (или от сегодня, если её не было)."""
    base = student.next_payment_date or today
    return [(w * 7, base + timedelta(weeks=w)) for w in weeks]


def reject_payment(payment: Payment) -> bool:
    if payment.status != PaymentStatus.pending:
        return False
    payment.status = PaymentStatus.rejected
    return True


# ---------- выборки для учителя ----------


async def count_by_status(session: AsyncSession) -> dict[StudentStatus, int]:
    rows = await session.execute(select(Student.status, func.count()).group_by(Student.status))
    counts = {status: 0 for status in StudentStatus}
    counts.update({status: n for status, n in rows.all()})
    return counts


async def list_students(
    session: AsyncSession, status: StudentStatus, offset: int = 0, limit: int = 8
) -> list[Student]:
    query = select(Student).where(Student.status == status)
    if status == StudentStatus.active:
        # сначала те, у кого оплата раньше; без даты — в конце
        query = query.order_by(Student.next_payment_date.is_(None), Student.next_payment_date)
    else:
        query = query.order_by(Student.created_at.desc())
    result = await session.scalars(query.order_by(Student.id).offset(offset).limit(limit))
    return list(result)


async def pending_payments(session: AsyncSession) -> list[Payment]:
    result = await session.scalars(
        select(Payment).where(Payment.status == PaymentStatus.pending).order_by(Payment.created_at)
    )
    return list(result)


async def due_students(session: AsyncSession, until: date) -> list[Student]:
    """Активные ученики, у которых дата оплаты не позже until (подошла или просрочена)."""
    result = await session.scalars(
        select(Student)
        .where(
            Student.status == StudentStatus.active,
            Student.next_payment_date.is_not(None),
            Student.next_payment_date <= until,
        )
        .order_by(Student.next_payment_date, Student.id)
    )
    return list(result)


async def students_for_review(
    session: AsyncSession, today: date, days_before: int
) -> list[Student]:
    """Кого показать учителю на ежедневном ревью: дата подошла и по этой дате ревью ещё не было."""
    until = today + timedelta(days=days_before)
    return [
        s for s in await due_students(session, until) if s.review_sent_for != s.next_payment_date
    ]


async def upcoming_payments(session: AsyncSession, limit: int = 10) -> list[Student]:
    result = await session.scalars(
        select(Student)
        .where(Student.status == StudentStatus.active, Student.next_payment_date.is_not(None))
        .order_by(Student.next_payment_date)
        .limit(limit)
    )
    return list(result)


async def record_payment_by_teacher(session: AsyncSession, student: Student) -> Payment:
    """Учитель сам отмечает, что деньги пришли (ученик мог не нажать «Оплачено»).

    Создаёт (или берёт уже ожидающую) запись; подтверждение — следующим шагом с выбором пакета.
    """
    payment, _ = await report_payment(session, student)
    return payment


# ---------- разбор ввода учителя ----------


def parse_date(text: str, today: date | None = None) -> date | None:
    """«28.12.2026», «28.12.26», «28.12» (текущий год), «2026-12-28»."""
    text = text.strip()
    today = today or date.today()
    for fmt in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    parts = text.split(".")
    if len(parts) == 2 and all(part.isdigit() for part in parts):
        try:
            return date(today.year, int(parts[1]), int(parts[0]))
        except ValueError:
            return None
    return None
