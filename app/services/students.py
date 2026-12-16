"""Бизнес-логика без зависимости от Telegram — используется и ботом, и админкой."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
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
        status=StudentStatus.pending,
    )
    session.add(student)
    await session.flush()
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
    payment = Payment(student_id=student.id, amount=student.price, status=PaymentStatus.pending)
    session.add(payment)
    await session.flush()
    return payment, True


def confirm_payment(payment: Payment, student: Student, today: date | None = None) -> bool:
    """Подтверждает оплату и сдвигает дату следующей оплаты на период абонемента.

    Если дата не была назначена — считаем от сегодняшнего дня.
    """
    if payment.status == PaymentStatus.confirmed:
        return False
    base = student.next_payment_date or today or date.today()
    student.next_payment_date = base + timedelta(days=settings.payment_period_days)
    payment.status = PaymentStatus.confirmed
    payment.confirmed_at = datetime.now(UTC)
    payment.paid_until = student.next_payment_date
    return True


def reject_payment(payment: Payment) -> bool:
    if payment.status != PaymentStatus.pending:
        return False
    payment.status = PaymentStatus.rejected
    return True
