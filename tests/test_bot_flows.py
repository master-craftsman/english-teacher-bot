"""Сквозные сценарии через настоящий Dispatcher с фейковым Telegram."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from aiogram.methods import CopyMessage, SendDocument

from app import texts
from app.bot.keyboards import (
    Confirm,
    PayAction,
    PayDate,
    Review,
    SetCurrency,
    StudentCard,
    StudentList,
    TeacherAction,
)
from app.bot.loader import dp
from app.models import Broadcast, Payment, PaymentStatus, Student, StudentStatus
from tests.conftest import TEACHER_ID
from tests.tg import (
    callback_update,
    document_update,
    make_bot,
    message_update,
    photo_update,
    sent_to,
    texts_to,
)

STUDENT = 500
STRANGER = 777


@pytest.fixture
def bot():
    return make_bot()


async def feed(bot, update):
    await dp.feed_update(bot, update)


async def get_student(session, tg_id=STUDENT) -> Student:
    session.expire_all()
    from sqlalchemy import select

    return await session.scalar(select(Student).where(Student.tg_id == tg_id))


async def test_full_student_and_teacher_flow(bot, session):
    # 1. ученик регистрируется → учителю уведомление
    await feed(bot, message_update(bot, STUDENT, "/start", "Anna"))
    assert texts.REGISTERED in texts_to(bot, STUDENT)
    assert any("Новый ученик" in t for t in texts_to(bot, TEACHER_ID))

    # 2. учитель открывает «Ученики» → вкладка новых, там Anna
    await feed(bot, message_update(bot, TEACHER_ID, texts.BTN_STUDENTS, "Teacher"))
    assert "новые" in texts_to(bot, TEACHER_ID)[-1]

    # 3. учитель подтверждает из карточки → ученику «подтвердил вас»
    student = await get_student(session)
    await feed(
        bot, callback_update(bot, TEACHER_ID, StudentCard(action="approve", id=student.id).pack())
    )
    assert (await get_student(session)).status == StudentStatus.active
    assert texts.APPROVED in texts_to(bot, STUDENT)

    # 4. учитель ставит дату оплаты через ввод
    await feed(
        bot, callback_update(bot, TEACHER_ID, StudentCard(action="date", id=student.id).pack())
    )
    await feed(bot, message_update(bot, TEACHER_ID, "30.11.2026", "Teacher"))
    assert (await get_student(session)).next_payment_date == date(2026, 11, 30)

    # 5. ученик смотрит оплату (сумма и занятия), жмёт «Оплачено» дважды и присылает чек
    await feed(bot, message_update(bot, STUDENT, texts.MY_PAYMENT_BUTTON, "Anna"))
    assert "Стоимость: 6000 ₽ за 8 занятий" in texts_to(bot, STUDENT)[-1]
    assert "Дата следующей оплаты: 30.11.2026" in texts_to(bot, STUDENT)[-1]
    for _ in range(2):
        await feed(bot, callback_update(bot, STUDENT, "paid", "Anna"))
    assert texts.ASK_RECEIPT in texts_to(bot, STUDENT)
    assert not any("отметил(а) оплату" in t for t in texts_to(bot, TEACHER_ID))  # ждём чек
    await feed(bot, photo_update(bot, STUDENT, "перевод по СБП", "Anna"))
    assert texts.PAYMENT_REPORTED_WITH_RECEIPT in texts_to(bot, STUDENT)
    # учителю: копия чека как есть (с подписью ученика) и под ней инфо с кнопками
    to_teacher = sent_to(bot, TEACHER_ID)
    copies = [i for i, r in enumerate(to_teacher) if isinstance(r, CopyMessage)]
    assert len(copies) == 1 and to_teacher[copies[0]].from_chat_id == STUDENT
    info = to_teacher[copies[0] + 1]
    assert "Чек — сообщением выше" in info.text and info.reply_markup is not None

    # 6. учитель подтверждает «как обычно» → бот спрашивает дату → +4 недели от прежней
    from sqlalchemy import select

    payment = await session.scalar(select(Payment))
    await feed(bot, callback_update(bot, TEACHER_ID, PayAction(action="std", id=payment.id).pack()))
    assert not any("подтвердил оплату" in t for t in texts_to(bot, STUDENT))  # ждём дату
    await feed(bot, callback_update(bot, TEACHER_ID, PayDate(id=payment.id, days=28).pack()))
    assert (await get_student(session)).next_payment_date == date(2026, 12, 28)
    confirmed = [t for t in texts_to(bot, STUDENT) if "подтвердил оплату" in t]
    assert confirmed and "6000 ₽ за 8 занятий" in confirmed[-1] and "28.12.2026" in confirmed[-1]


async def test_stranger_cannot_use_teacher_actions(bot, session):
    await feed(bot, message_update(bot, STUDENT, "/start", "Anna"))
    student = await get_student(session)

    await feed(
        bot, callback_update(bot, STRANGER, StudentCard(action="approve", id=student.id).pack())
    )
    await feed(
        bot, callback_update(bot, STUDENT, TeacherAction(action="approve", id=student.id).pack())
    )
    await feed(bot, message_update(bot, STRANGER, texts.BTN_BACKUP))

    assert (await get_student(session)).status == StudentStatus.pending
    assert not [r for r in bot.session.requests if isinstance(r, SendDocument)]


async def test_teacher_start_shows_menu_not_registration(bot, session):
    await feed(bot, message_update(bot, TEACHER_ID, "/start", "Teacher"))
    assert "кабинет учителя" in texts_to(bot, TEACHER_ID)[-1]
    assert await get_student(session, TEACHER_ID) is None


async def test_edit_package_currency_and_menu_button_escapes_input(bot, session):
    await feed(bot, message_update(bot, STUDENT, "/start", "Anna"))
    student = await get_student(session)
    package = StudentCard(action="package", id=student.id).pack()

    await feed(bot, callback_update(bot, TEACHER_ID, package))
    await feed(bot, message_update(bot, TEACHER_ID, "дорого", "Teacher"))
    assert "Не понял" in texts_to(bot, TEACHER_ID)[-1]
    await feed(bot, message_update(bot, TEACHER_ID, "4 100 USD", "Teacher"))
    st = await get_student(session)
    assert (st.lessons_per_package, st.price, st.currency) == (4, Decimal(100), "USD")

    await feed(bot, callback_update(bot, TEACHER_ID, SetCurrency(id=student.id, code="EUR").pack()))
    assert (await get_student(session)).currency == "EUR"

    # кнопка меню во время ввода не считается пакетом
    await feed(bot, callback_update(bot, TEACHER_ID, package))
    await feed(bot, message_update(bot, TEACHER_ID, texts.BTN_PAYMENTS, "Teacher"))
    assert (await get_student(session)).lessons_per_package == 4
    assert "Не понял" not in texts_to(bot, TEACHER_ID)[-1]


async def test_broadcast_copies_to_active_students_only(bot, session):
    session.add_all(
        [
            Student(tg_id=1, full_name="A", status=StudentStatus.active, price=6000),
            Student(tg_id=2, full_name="B", status=StudentStatus.active, price=6000),
            Student(tg_id=3, full_name="C", status=StudentStatus.pending, price=6000),
        ]
    )
    await session.commit()

    await feed(bot, message_update(bot, TEACHER_ID, texts.BTN_BROADCAST, "Teacher"))
    await feed(bot, message_update(bot, TEACHER_ID, "Друзья, небольшой апдейт 🙌", "Teacher"))
    assert texts.confirm_broadcast(2) in texts_to(bot, TEACHER_ID)[-1]
    await feed(bot, callback_update(bot, TEACHER_ID, Confirm(action="broadcast").pack()))

    copies = [r for r in bot.session.requests if isinstance(r, CopyMessage)]
    assert sorted(c.chat_id for c in copies) == [1, 2]
    from sqlalchemy import select

    record = await session.scalar(select(Broadcast))
    assert record.sent_count == 2 and "апдейт" in record.text


async def test_teacher_records_custom_payment_with_manual_date(bot, session):
    s = Student(tg_id=STUDENT, full_name="Anna", status=StudentStatus.active, price=6000,
                lessons_per_package=8, currency="RUB", next_payment_date=date.today())  # fmt: skip
    session.add(s)
    await session.commit()

    # «✅ Оплата получена» в карточке → выбор пакета → «Другая сумма» → 2 занятия за 1800
    await feed(bot, callback_update(bot, TEACHER_ID, StudentCard(action="paid", id=s.id).pack()))
    from sqlalchemy import select

    payment = await session.scalar(select(Payment))
    await feed(
        bot, callback_update(bot, TEACHER_ID, PayAction(action="custom", id=payment.id).pack())
    )
    await feed(bot, message_update(bot, TEACHER_ID, "2 1800", "Teacher"))
    await feed(bot, callback_update(bot, TEACHER_ID, PayDate(id=payment.id, days=-1).pack()))
    await feed(bot, message_update(bot, TEACHER_ID, "15.01.2027", "Teacher"))

    session.expire_all()
    payment = await session.scalar(select(Payment))
    assert payment.status == PaymentStatus.confirmed
    assert (payment.lessons, payment.amount, payment.currency) == (2, Decimal(1800), "RUB")
    assert (await get_student(session)).next_payment_date == date(2027, 1, 15)
    # пакет ученика по умолчанию не изменился
    assert (await get_student(session)).lessons_per_package == 8
    assert any("1800 ₽ за 2 занятия" in t for t in texts_to(bot, STUDENT))


async def test_review_job_and_teacher_sends_reminder(bot, session, monkeypatch):
    from app.services import review

    today = date(2026, 12, 17)
    session.add_all(
        [
            Student(tg_id=STUDENT, full_name="Anna", status=StudentStatus.active, price=6000,
                    next_payment_date=today),
            Student(tg_id=501, full_name="Later", status=StudentStatus.active, price=6000,
                    next_payment_date=today + timedelta(days=5)),
        ]
    )  # fmt: skip
    await session.commit()

    assert await review.run_review(bot, today) == 1
    assert await review.run_review(bot, today) == 0  # повторно не присылаем
    teacher_texts = texts_to(bot, TEACHER_ID)
    assert any("Ревью напоминаний" in t for t in teacher_texts)
    assert any("Anna" in t for t in teacher_texts) and not any("Later" in t for t in teacher_texts)
    assert texts_to(bot, STUDENT) == []  # ученику само ничего не ушло

    student = await get_student(session)
    await feed(bot, callback_update(bot, TEACHER_ID, Review(action="send", id=student.id).pack()))
    reminder = texts_to(bot, STUDENT)[-1]
    assert "Hey there!" in reminder and "К оплате: <b>6000 ₽ за 8 занятий</b>" in reminder
    assert (await get_student(session)).reminded_at is not None


async def test_payments_screen_shows_due_students_with_review_buttons(bot, session):
    session.add(Student(tg_id=STUDENT, full_name="Anna", status=StudentStatus.active, price=6000,
                        next_payment_date=date.today() - timedelta(days=2)))  # fmt: skip
    await session.commit()
    await feed(bot, message_update(bot, TEACHER_ID, texts.BTN_PAYMENTS, "Teacher"))
    assert any("Anna" in t and "просрочено" in t for t in texts_to(bot, TEACHER_ID))


async def test_backup_sends_sqlite_file(bot, session):
    await feed(bot, message_update(bot, TEACHER_ID, texts.BTN_BACKUP, "Teacher"))
    docs = [r for r in sent_to(bot, TEACHER_ID) if isinstance(r, SendDocument)]
    assert len(docs) == 1


async def test_students_list_pagination(bot, session):
    session.add_all(
        [
            Student(tg_id=10 + i, full_name=f"S{i}", status=StudentStatus.active, price=6000)
            for i in range(11)
        ]
    )
    await session.commit()
    await feed(bot, callback_update(bot, TEACHER_ID, StudentList(status="active", page=1).pack()))
    assert "стр. 2/2" in texts_to(bot, TEACHER_ID)[-1]


async def test_parallel_start_does_not_crash(bot, session):
    """Несколько /start подряд (например, накопились, пока бот был offline) обрабатываются параллельно."""
    import asyncio

    from sqlalchemy import func, select

    updates = [message_update(bot, STUDENT, "/start", "Anna") for _ in range(5)]
    results = await asyncio.gather(*(feed(bot, u) for u in updates), return_exceptions=True)
    assert not [r for r in results if isinstance(r, Exception)]
    assert await session.scalar(select(func.count()).select_from(Student)) == 1
    assert sum("Новый ученик" in t for t in texts_to(bot, TEACHER_ID)) == 1


async def test_parallel_paid_taps_create_one_payment(bot, session):
    import asyncio

    from sqlalchemy import func, select

    session.add(Student(tg_id=STUDENT, full_name="Anna", status=StudentStatus.active, price=6000))
    await session.commit()
    taps = [callback_update(bot, STUDENT, "paid", "Anna") for _ in range(4)]
    await asyncio.gather(*(feed(bot, u) for u in taps))
    assert await session.scalar(select(func.count()).select_from(Payment)) == 1
    assert sum(t == texts.ASK_RECEIPT for t in texts_to(bot, STUDENT)) == 4


async def test_review_not_marked_when_teacher_unreachable(bot, session, monkeypatch):
    from app.services import review

    session.add(Student(tg_id=STUDENT, full_name="Anna", status=StudentStatus.active, price=6000,
                        next_payment_date=date(2026, 12, 17)))  # fmt: skip
    await session.commit()

    async def fail(*args, **kwargs):
        return False

    monkeypatch.setattr(review, "safe_send", fail)
    assert await review.run_review(bot, date(2026, 12, 17)) == 0
    monkeypatch.undo()
    assert await review.run_review(bot, date(2026, 12, 17)) == 1  # на следующей попытке дойдёт


async def _active(session, **kw) -> Student:
    s = Student(tg_id=STUDENT, full_name="Anna", status=StudentStatus.active, price=6000,
                lessons_per_package=8, currency="RUB", **kw)  # fmt: skip
    session.add(s)
    await session.commit()
    return s


async def test_paid_without_receipt_notifies_teacher(bot, session):
    await _active(session)
    await feed(bot, callback_update(bot, STUDENT, "paid", "Anna"))
    await feed(bot, message_update(bot, STUDENT, "оплатила", "Anna"))  # текст вместо чека
    assert texts.RECEIPT_EXPECTED in texts_to(bot, STUDENT)
    await feed(bot, callback_update(bot, STUDENT, "paid_noreceipt", "Anna"))
    assert texts.PAYMENT_REPORTED in texts_to(bot, STUDENT)
    teacher = [t for t in texts_to(bot, TEACHER_ID) if "отметил(а) оплату" in t]
    assert len(teacher) == 1 and "Без чека" in teacher[0]


async def test_receipt_without_pressing_paid(bot, session):
    from sqlalchemy import select

    await _active(session)
    await feed(bot, photo_update(bot, STUDENT, name="Anna"))
    payment = await session.scalar(select(Payment))
    assert payment.status == PaymentStatus.pending and payment.receipt_message_id
    assert any(isinstance(r, CopyMessage) for r in sent_to(bot, TEACHER_ID))


async def test_pending_student_photo_is_ignored(bot, session):
    await feed(bot, message_update(bot, STUDENT, "/start", "Anna"))
    await feed(bot, photo_update(bot, STUDENT, name="Anna"))
    assert not any(isinstance(r, CopyMessage) for r in bot.session.requests)


async def test_reject_notifies_student_and_buttons_work_under_receipt(bot, session):
    from sqlalchemy import select

    await _active(session)
    await feed(bot, photo_update(bot, STUDENT, name="Anna"))
    pid = (await session.scalar(select(Payment))).id

    reject = PayAction(action="reject", id=pid).pack()
    await feed(bot, callback_update(bot, TEACHER_ID, reject, photo=True))
    session.expire_all()
    assert (await session.get(Payment, pid)).status == PaymentStatus.rejected
    msg = [t for t in texts_to(bot, STUDENT) if "не получили" in t]
    assert msg and "6000 ₽ за 8 занятий" in msg[0]
    # под чеком у учителя меняется подпись, а не текст
    from aiogram.methods import EditMessageCaption

    assert any(isinstance(r, EditMessageCaption) for r in sent_to(bot, TEACHER_ID))

    # повторное нажатие на старые кнопки — не обрабатываем второй раз
    std = PayAction(action="std", id=pid).pack()
    await feed(bot, callback_update(bot, TEACHER_ID, std, photo=True))
    session.expire_all()
    assert (await session.get(Payment, pid)).status == PaymentStatus.rejected

    # после отклонения ученик может отметить оплату заново
    await feed(bot, callback_update(bot, STUDENT, "paid", "Anna"))
    await feed(bot, photo_update(bot, STUDENT, name="Anna"))
    assert len((await session.scalars(select(Payment))).all()) == 2


async def test_confirm_from_receipt_asks_date_in_new_message(bot, session):
    from sqlalchemy import select

    await _active(session, next_payment_date=date(2026, 12, 17))
    await feed(bot, photo_update(bot, STUDENT, name="Anna"))
    payment = await session.scalar(select(Payment))
    std = PayAction(action="std", id=payment.id).pack()
    await feed(bot, callback_update(bot, TEACHER_ID, std, photo=True))
    assert any("До какой даты оплачено" in t for t in texts_to(bot, TEACHER_ID))
    await feed(bot, callback_update(bot, TEACHER_ID, PayDate(id=payment.id, days=14).pack()))
    assert (await get_student(session)).next_payment_date == date(2026, 12, 31)


async def test_receipt_formats_pdf_and_link(bot, session):
    from sqlalchemy import select

    await _active(session)
    # PDF без нажатия «Оплачено» — принимается
    await feed(bot, document_update(bot, STUDENT, "application/pdf", "Anna"))
    assert texts.PAYMENT_REPORTED_WITH_RECEIPT in texts_to(bot, STUDENT)
    payment = await session.scalar(select(Payment))
    assert payment.receipt_message_id

    # ссылка вне «Оплачено» — не считается чеком; после «Оплачено» — считается
    before = len(bot.session.requests)
    await feed(bot, message_update(bot, STUDENT, "https://bank.example/receipt/123", "Anna"))
    assert not [r for r in bot.session.requests[before:] if isinstance(r, CopyMessage)]
    await feed(bot, callback_update(bot, STUDENT, "paid", "Anna"))
    await feed(bot, message_update(bot, STUDENT, "вот чек https://bank.example/r/1", "Anna"))
    assert [r for r in bot.session.requests[before:] if isinstance(r, CopyMessage)]


async def test_unsupported_file_is_not_a_receipt(bot, session):
    await _active(session)
    await feed(bot, callback_update(bot, STUDENT, "paid", "Anna"))
    await feed(bot, document_update(bot, STUDENT, "application/zip", "Anna"))
    assert texts.RECEIPT_EXPECTED in texts_to(bot, STUDENT)
    assert not any(isinstance(r, CopyMessage) for r in bot.session.requests)
