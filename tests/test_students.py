from datetime import date
from decimal import Decimal

from app import texts
from app.models import PaymentStatus, Student, StudentStatus
from app.services.money import money, parse_package
from app.services.students import (
    approve_student,
    confirm_payment,
    count_by_status,
    date_suggestions,
    parse_date,
    register_student,
    reject_payment,
    report_payment,
    set_payment_date,
    students_for_review,
)

CURRENCIES = ["RUB", "USD", "EUR", "KZT"]


async def test_register_is_idempotent(session):
    s1, created1 = await register_student(session, 42, "anna", "Anna")
    s2, created2 = await register_student(session, 42, "anna_new", "Anna K")
    assert created1 and not created2
    assert s1.id == s2.id
    assert s2.username == "anna_new"
    assert s1.status == StudentStatus.pending
    assert s1.price == 6000
    assert s1.currency == "RUB"
    assert s1.lessons_per_package == 8


async def test_approve_only_once(session):
    student, _ = await register_student(session, 1, None, "Bob")
    assert approve_student(student) is True
    assert approve_student(student) is False


async def test_payment_uses_student_package_and_date_is_set_by_teacher(session):
    student, _ = await register_student(session, 1, None, "Bob")
    approve_student(student)
    student.lessons_per_package, student.price, student.currency = 2, Decimal(50), "USD"
    student.next_payment_date = date(2026, 11, 30)

    payment, created = await report_payment(session, student)
    again, created_again = await report_payment(session, student)
    assert created and not created_again and payment.id == again.id
    assert (payment.lessons, payment.amount, payment.currency) == (2, Decimal(50), "USD")

    assert confirm_payment(payment) is True
    assert confirm_payment(payment) is False
    assert payment.status == PaymentStatus.confirmed
    assert student.next_payment_date == date(2026, 11, 30)  # дату меняет только учитель

    set_payment_date(payment, student, date(2026, 12, 28))
    assert student.next_payment_date == payment.paid_until == date(2026, 12, 28)


async def test_confirm_with_custom_package(session):
    student, _ = await register_student(session, 1, None, "Bob")
    payment, _ = await report_payment(session, student)
    confirm_payment(payment, lessons=2, amount=Decimal(1800), currency="KZT")
    assert (payment.lessons, payment.amount, payment.currency) == (2, Decimal(1800), "KZT")
    # «оставить как есть»
    student.next_payment_date = date(2027, 1, 10)
    set_payment_date(payment, student, None)
    assert payment.paid_until == date(2027, 1, 10)


def test_date_suggestions_from_previous_date_or_today():
    s = Student(full_name="A", next_payment_date=date(2026, 12, 28))
    assert date_suggestions(s, date(2026, 12, 17)) == [
        (7, date(2027, 1, 4)), (14, date(2027, 1, 11)), (28, date(2027, 1, 25)),
    ]  # fmt: skip
    s.next_payment_date = None
    assert date_suggestions(s, date(2026, 12, 17))[0] == (7, date(2026, 12, 24))


async def test_review_selects_due_students_once_per_date(session):
    today = date(2026, 12, 17)
    rows = {
        "due_today": date(2026, 12, 17),
        "overdue": date(2026, 12, 10),
        "tomorrow": date(2026, 12, 18),
        "no_date": None,
    }
    for i, (name, d) in enumerate(rows.items()):
        session.add(Student(tg_id=i, full_name=name, status=StudentStatus.active, price=1,
                            next_payment_date=d))  # fmt: skip
    session.add(Student(tg_id=99, full_name="archived", status=StudentStatus.blocked, price=1,
                        next_payment_date=today))  # fmt: skip
    await session.flush()

    due = await students_for_review(session, today, days_before=0)
    assert sorted(s.full_name for s in due) == ["due_today", "overdue"]
    assert "tomorrow" in {s.full_name for s in await students_for_review(session, today, 1)}

    for s in due:
        s.review_sent_for = s.next_payment_date
    await session.flush()
    assert await students_for_review(session, today, 0) == []

    # учитель поставил новую дату — ученик снова попадёт на ревью, когда она подойдёт
    due[0].next_payment_date = today
    due[0].review_sent_for = date(2026, 1, 1)
    await session.flush()
    assert len(await students_for_review(session, today, 0)) == 1


async def test_reject(session):
    student, _ = await register_student(session, 1, None, "Bob")
    payment, _ = await report_payment(session, student)
    assert reject_payment(payment) is True
    _, created = await report_payment(session, student)
    assert created  # после отклонения можно отметить оплату снова


def test_payment_info_text():
    s = Student(full_name="A", lessons_per_package=8, price=Decimal(6000), currency="RUB",
                next_payment_date=date(2026, 7, 27))  # fmt: skip
    text = texts.payment_info(s)
    assert "Стоимость: 6000 ₽ за 8 занятий" in text
    assert "Дата следующей оплаты: 27.07.2026" in text
    s.lessons_per_package, s.price, s.currency = 2, Decimal("25.5"), "USD"
    assert "Стоимость: 25,50 $ за 2 занятия" in texts.payment_info(s)


def test_money():
    assert money(Decimal(6000), "RUB") == "6000 ₽"
    assert money(Decimal("25.5"), "USD") == "25,50 $"
    assert money(Decimal(30000), "KZT") == "30000 ₸"
    assert money(Decimal(10), "XYZ") == "10 XYZ"


def test_parse_package():
    assert parse_package("8 6000", CURRENCIES) == (8, Decimal("6000.00"), None)
    assert parse_package("2 1800 ₽", CURRENCIES) == (2, Decimal("1800.00"), "RUB")
    assert parse_package("4 100 usd", CURRENCIES) == (4, Decimal("100.00"), "USD")
    assert parse_package("2 25,50$", CURRENCIES) == (2, Decimal("25.50"), "USD")
    assert parse_package("8 30 000 тг", CURRENCIES) == (8, Decimal("30000.00"), "KZT")
    assert parse_package("1 20 €", CURRENCIES) == (1, Decimal("20.00"), "EUR")
    assert parse_package("8 6000 GBP", CURRENCIES) is None  # не в списке CURRENCIES
    assert parse_package("6000", CURRENCIES) is None
    assert parse_package("0 6000", CURRENCIES) is None
    assert parse_package("восемь 6000", CURRENCIES) is None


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
    assert "за 24 часа до следующего занятия" in texts.reminder()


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


def test_review_schedule_next_run():
    from datetime import datetime

    from app.config import settings
    from app.services.review import seconds_until_next_run

    tz = settings.tz  # Europe/Moscow, REVIEW_TIME 10:00
    assert seconds_until_next_run(datetime(2026, 12, 17, 9, 30, tzinfo=tz)) == 30 * 60
    assert seconds_until_next_run(datetime(2026, 12, 17, 10, 0, tzinfo=tz)) == 24 * 3600
    assert seconds_until_next_run(datetime(2026, 12, 17, 23, 0, tzinfo=tz)) == 11 * 3600
