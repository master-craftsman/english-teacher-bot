import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Date, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy import text as sa_text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import settings
from app.db import Base


class StudentStatus(str, enum.Enum):
    pending = "pending"  # зарегистрировался, ждёт подтверждения учителя
    active = "active"  # подтверждён, видит оплату и получает уведомления
    blocked = "blocked"  # больше не занимается


class PaymentStatus(str, enum.Enum):
    pending = "pending"  # ученик нажал «Оплачено», учитель ещё не проверил
    confirmed = "confirmed"
    rejected = "rejected"


def _enum(cls: type[enum.Enum]) -> Enum:
    return Enum(cls, native_enum=False, length=16, values_callable=lambda e: [m.value for m in e])


class Student(Base):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(primary_key=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(64))
    full_name: Mapped[str] = mapped_column(String(255))
    status: Mapped[StudentStatus] = mapped_column(
        _enum(StudentStatus), default=StudentStatus.pending, index=True
    )
    # Пакет по умолчанию: столько занятий за такую сумму в такой валюте
    lessons_per_package: Mapped[int] = mapped_column(
        Integer, default=lambda: settings.default_lessons, server_default="8"
    )
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=lambda: settings.default_price)
    currency: Mapped[str] = mapped_column(
        String(3), default=lambda: settings.default_currency, server_default="RUB"
    )
    # Дата следующей оплаты = дата последнего оплаченного занятия (ставит учитель)
    next_payment_date: Mapped[date | None] = mapped_column(Date)
    # Для какой даты оплаты ученик уже показывался учителю на ревью (чтобы не повторять)
    review_sent_for: Mapped[date | None] = mapped_column(Date)
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sa_text("CURRENT_TIMESTAMP")
    )

    payments: Mapped[list["Payment"]] = relationship(
        back_populates="student", cascade="all, delete-orphan", passive_deletes=True
    )

    def __str__(self) -> str:
        return f"{self.full_name} (@{self.username})" if self.username else self.full_name


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), server_default="RUB")
    lessons: Mapped[int | None] = mapped_column(Integer)
    # Чек/скриншот: id сообщения ученика в его чате с ботом (копируется учителю)
    receipt_message_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[PaymentStatus] = mapped_column(
        _enum(PaymentStatus), default=PaymentStatus.pending, index=True
    )
    paid_until: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sa_text("CURRENT_TIMESTAMP")
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    student: Mapped[Student] = relationship(back_populates="payments", lazy="joined")

    def __str__(self) -> str:
        return f"#{self.id} · {self.amount} {self.currency}"


class Broadcast(Base):
    __tablename__ = "broadcasts"

    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    sent_count: Mapped[int] = mapped_column(Integer, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sa_text("CURRENT_TIMESTAMP")
    )
