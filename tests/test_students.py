from datetime import date

from app import texts
from app.models import PaymentStatus, StudentStatus
from app.services.students import (
    approve_student,
    confirm_payment,
    count_by_status,
    parse_date,
    parse_price,
    register_student,
    reject_payment,
    report_payment,
)


async def test_register_is_idempotent(session):
    s1, created1 = await register_student(session, 42, "anna", "Anna")
    s2, created2 = await register_student(session, 42, "anna_new", "Anna K")
    assert created1 and not created2
    assert s1.id == s2.id
    assert s2.username == "anna_new"
    assert s1.status == StudentStatus.pending
    assert s1.price == 6000


async def test_approve_only_once(session):
    student, _ = await register_student(session, 1, None, "Bob")
    assert approve_student(student) is True
    assert approve_student(student) is False


async def test_payment_flow_moves_next_date(session):
    student, _ = await register_student(session, 1, None, "Bob")
    approve_student(student)
    student.next_payment_date = date(2026, 11, 30)

    payment, created = await report_payment(session, student)
    again, created_again = await report_payment(session, student)
    assert created and not created_again and payment.id == again.id

    assert confirm_payment(payment, student) is True
    assert student.next_payment_date == date(2026, 12, 28)  # +28 дней, как на скринкасте
    assert payment.status == PaymentStatus.confirmed
    assert payment.paid_until == date(2026, 12, 28)
    assert confirm_payment(payment, student) is False  # повторно не сдвигаем


async def test_confirm_without_date_counts_from_today(session):
    student, _ = await register_student(session, 1, None, "Bob")
    payment, _ = await report_payment(session, student)
    confirm_payment(payment, student, today=date(2026, 7, 6))
    assert student.next_payment_date == date(2026, 8, 3)


async def test_reject(session):
    student, _ = await register_student(session, 1, None, "Bob")
    payment, _ = await report_payment(session, student)
    assert reject_payment(payment) is True
    _, created = await report_payment(session, student)
    assert created  # после отклонения можно отметить оплату снова


def test_payment_info_text():
    text = texts.payment_info(6000, date(2026, 7, 27))
    assert "Стоимость: 6000 ₽" in text
    assert "Дата следующей оплаты: 27.07.2026" in text


def test_plural():
    assert [texts.plural(n, "час", "часа", "часов") for n in (1, 2, 5, 11, 21, 24, 48)] == [
        "час",
        "часа",
        "часов",
        "часов",
        "час",
        "часа",
        "часов",
    ]
    assert "за 24 часа до следующего занятия" in texts.REMINDER


def test_port_from_panel_server_port(monkeypatch):
    from app.config import Settings

    monkeypatch.delenv("APP_PORT", raising=False)
    monkeypatch.setenv("SERVER_PORT", "25565")
    assert Settings(_env_file=None).app_port == 25565
    monkeypatch.setenv("APP_PORT", "9000")
    assert Settings(_env_file=None).app_port == 9000


def test_default_database_is_sqlite(monkeypatch):
    from app.config import Settings

    monkeypatch.delenv("DATABASE_URL")
    assert Settings(_env_file=None).database_url.startswith("sqlite+aiosqlite")


def test_settings_require_token_and_teacher(monkeypatch):
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    monkeypatch.delenv("BOT_TOKEN")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
    monkeypatch.setenv("BOT_TOKEN", "1:x")
    monkeypatch.setenv("TEACHER_IDS", "[]")
    with pytest.raises(ValidationError, match="TEACHER_IDS"):
        Settings(_env_file=None)


def test_parse_price():
    assert parse_price("6000") == 6000
    assert parse_price("7 500 ₽") == 7500
    assert parse_price("6000р") == 6000
    assert parse_price("дорого") is None
    assert parse_price("0") is None


def test_parse_date():
    today = date(2026, 12, 16)
    assert parse_date("28.12.2026", today) == date(2026, 12, 28)
    assert parse_date("28.12.26", today) == date(2026, 12, 28)
    assert parse_date("28.12", today) == date(2026, 12, 28)
    assert parse_date("2026-12-28", today) == date(2026, 12, 28)
    assert parse_date("29.02", date(2028, 1, 1)) == date(2028, 2, 29)
    assert parse_date("31.02", today) is None
    assert parse_date("завтра", today) is None


async def test_count_by_status(session):
    a, _ = await register_student(session, 1, None, "A")
    await register_student(session, 2, None, "B")
    approve_student(a)
    await session.flush()
    counts = await count_by_status(session)
    assert counts[StudentStatus.active] == 1
    assert counts[StudentStatus.pending] == 1
    assert counts[StudentStatus.blocked] == 0


def test_relative_sqlite_path_is_anchored_to_project_root(monkeypatch):
    from app.config import ROOT, Settings

    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///data/bot.db")
    assert Settings(_env_file=None).database_url == f"sqlite+aiosqlite:///{ROOT / 'data/bot.db'}"
