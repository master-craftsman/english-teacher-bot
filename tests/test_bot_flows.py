"""Сквозные сценарии через настоящий Dispatcher с фейковым Telegram."""

from datetime import date, timedelta

import pytest
from aiogram.methods import CopyMessage, SendDocument

from app import texts
from app.bot.keyboards import Confirm, StudentCard, StudentList, TeacherAction
from app.bot.loader import dp
from app.models import Broadcast, Payment, PaymentStatus, Student, StudentStatus
from tests.conftest import TEACHER_ID
from tests.tg import callback_update, make_bot, message_update, sent_to, texts_to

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

    # 5. ученик смотрит оплату и жмёт «Оплачено» дважды → одна запись, учителю одно уведомление
    await feed(bot, message_update(bot, STUDENT, texts.MY_PAYMENT_BUTTON, "Anna"))
    assert "Дата следующей оплаты: 30.11.2026" in texts_to(bot, STUDENT)[-1]
    for _ in range(2):
        await feed(bot, callback_update(bot, STUDENT, "paid", "Anna"))
    assert sum("отметил(а) оплату" in t for t in texts_to(bot, TEACHER_ID)) == 1

    # 6. учитель подтверждает оплату из уведомления → +28 дней, ученику сообщение
    from sqlalchemy import select

    payment = await session.scalar(select(Payment))
    await feed(
        bot, callback_update(bot, TEACHER_ID, TeacherAction(action="confirm", id=payment.id).pack())
    )
    assert (await get_student(session)).next_payment_date == date(2026, 12, 28)
    assert any("подтвердил оплату" in t for t in texts_to(bot, STUDENT))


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


async def test_edit_price_validation_and_menu_button_escapes_input(bot, session):
    await feed(bot, message_update(bot, STUDENT, "/start", "Anna"))
    student = await get_student(session)

    await feed(
        bot, callback_update(bot, TEACHER_ID, StudentCard(action="price", id=student.id).pack())
    )
    await feed(bot, message_update(bot, TEACHER_ID, "дорого", "Teacher"))
    assert texts.BAD_PRICE in texts_to(bot, TEACHER_ID)[-1]
    await feed(bot, message_update(bot, TEACHER_ID, "7 500 ₽", "Teacher"))
    assert (await get_student(session)).price == 7500

    # кнопка меню во время ввода не считается ценой
    await feed(
        bot, callback_update(bot, TEACHER_ID, StudentCard(action="price", id=student.id).pack())
    )
    await feed(bot, message_update(bot, TEACHER_ID, texts.BTN_PAYMENTS, "Teacher"))
    assert (await get_student(session)).price == 7500
    assert texts.BAD_PRICE not in texts_to(bot, TEACHER_ID)[-1]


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


async def test_teacher_marks_payment_received(bot, session):
    s = Student(tg_id=STUDENT, full_name="Anna", status=StudentStatus.active, price=6000,
                next_payment_date=date.today())  # fmt: skip
    session.add(s)
    await session.commit()

    await feed(bot, callback_update(bot, TEACHER_ID, StudentCard(action="paid", id=s.id).pack()))
    student = await get_student(session)
    assert student.next_payment_date == date.today() + timedelta(days=28)
    from sqlalchemy import select

    payment = await session.scalar(select(Payment))
    assert payment.status == PaymentStatus.confirmed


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
    assert sum("отметил(а) оплату" in t for t in texts_to(bot, TEACHER_ID)) == 1
