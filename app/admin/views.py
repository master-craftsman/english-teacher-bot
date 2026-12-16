import asyncio
import os
import sqlite3
import tempfile
from datetime import datetime

from sqladmin import BaseView, ModelView, action, expose
from sqlalchemy import select
from sqlalchemy.engine import make_url
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import FileResponse, PlainTextResponse, RedirectResponse

from app import texts
from app.bot.loader import bot
from app.config import settings
from app.db import SessionLocal
from app.models import Broadcast, Payment, Student, StudentStatus
from app.services import notify
from app.services.students import active_students, approve_student, confirm_payment, reject_payment

STUDENT_STATUS = {
    "pending": "⏳ Ждёт подтверждения",
    "active": "✅ Активен",
    "blocked": "🚫 Заблокирован",
}
PAYMENT_STATUS = {
    "pending": "⏳ На проверке",
    "confirmed": "✅ Подтверждена",
    "rejected": "❌ Отклонена",
}


def _pks(request: Request) -> list[int]:
    return [int(pk) for pk in request.query_params.get("pks", "").split(",") if pk]


def _back(request: Request, view: ModelView) -> RedirectResponse:
    url = request.headers.get("referer") or str(
        request.url_for("admin:list", identity=view.identity)
    )
    return RedirectResponse(url, status_code=302)


def _status(attr: str, labels: dict[str, str]):
    return lambda m, _: labels.get(getattr(m, attr).value, getattr(m, attr))


class StudentAdmin(ModelView, model=Student):
    name = "Ученик"
    name_plural = "Ученики"
    icon = "fa-solid fa-user-graduate"
    can_create = False  # ученики появляются сами через /start в боте

    column_list = [
        Student.id,
        Student.full_name,
        Student.username,
        Student.status,
        Student.price,
        Student.next_payment_date,
        Student.created_at,
    ]
    column_searchable_list = [Student.full_name, Student.username]
    column_sortable_list = [
        Student.full_name,
        Student.status,
        Student.next_payment_date,
        Student.created_at,
    ]
    column_default_sort = [(Student.created_at, True)]
    column_details_exclude_list = [Student.payments]
    form_columns = [
        Student.full_name,
        Student.status,
        Student.price,
        Student.next_payment_date,
        Student.note,
    ]
    column_labels = {
        Student.full_name: "Имя",
        Student.username: "Telegram",
        Student.tg_id: "Telegram ID",
        Student.status: "Статус",
        Student.price: "Стоимость, ₽",
        Student.next_payment_date: "Следующая оплата",
        Student.note: "Заметка",
        Student.created_at: "Зарегистрирован",
    }
    column_formatters = {
        Student.status: _status("status", STUDENT_STATUS),
        Student.username: lambda m, _: f"@{m.username}" if m.username else "—",
    }
    column_formatters_detail = column_formatters

    async def _selected(self, session, request: Request) -> list[Student]:
        return list(await session.scalars(select(Student).where(Student.id.in_(_pks(request)))))

    @action(
        name="approve",
        label="✅ Подтвердить",
        confirmation_message="Подтвердить выбранных учеников? Им придёт сообщение в бот.",
    )
    async def approve(self, request: Request):
        async with SessionLocal() as session:
            changed = [s for s in await self._selected(session, request) if approve_student(s)]
            await session.commit()
        for student in changed:
            await notify.notify_approved(bot, student)
        return _back(request, self)

    @action(
        name="remind",
        label="🔔 Напомнить об оплате",
        confirmation_message="Отправить выбранным ученикам напоминание «Hey there!» об оплате?",
    )
    async def remind(self, request: Request):
        async with SessionLocal() as session:
            students = await self._selected(session, request)
        for student in students:
            if student.status == StudentStatus.active:
                await notify.send_reminder(bot, student)
        return _back(request, self)

    @action(
        name="block",
        label="🚫 Заблокировать",
        confirmation_message="Заблокировать выбранных учеников? Они перестанут получать сообщения.",
    )
    async def block(self, request: Request):
        async with SessionLocal() as session:
            for student in await self._selected(session, request):
                student.status = StudentStatus.blocked
            await session.commit()
        return _back(request, self)


class PaymentAdmin(ModelView, model=Payment):
    name = "Оплата"
    name_plural = "Оплаты"
    icon = "fa-solid fa-ruble-sign"
    can_create = False
    can_edit = False

    column_list = [
        Payment.id,
        Payment.student,
        Payment.amount,
        Payment.status,
        Payment.created_at,
        Payment.paid_until,
    ]
    column_sortable_list = [Payment.status, Payment.created_at]
    column_default_sort = [(Payment.created_at, True)]
    column_labels = {
        Payment.student: "Ученик",
        Payment.amount: "Сумма, ₽",
        Payment.status: "Статус",
        Payment.created_at: "Отмечено учеником",
        Payment.confirmed_at: "Подтверждено",
        Payment.paid_until: "Оплачено до",
    }
    column_formatters = {Payment.status: _status("status", PAYMENT_STATUS)}
    column_formatters_detail = column_formatters

    async def _selected(self, session, request: Request) -> list[Payment]:
        return list(await session.scalars(select(Payment).where(Payment.id.in_(_pks(request)))))

    @action(
        name="confirm",
        label="✅ Подтвердить оплату",
        confirmation_message="Подтвердить оплату? Дата следующей оплаты сдвинется на период абонемента.",
    )
    async def confirm(self, request: Request):
        async with SessionLocal() as session:
            changed = [
                p for p in await self._selected(session, request) if confirm_payment(p, p.student)
            ]
            await session.commit()
        for payment in changed:
            await notify.notify_payment_confirmed(bot, payment.student)
        return _back(request, self)

    @action(name="reject", label="❌ Отклонить", confirmation_message="Отклонить оплату?")
    async def reject(self, request: Request):
        async with SessionLocal() as session:
            for payment in await self._selected(session, request):
                reject_payment(payment)
            await session.commit()
        return _back(request, self)


class BroadcastAdmin(ModelView, model=Broadcast):
    name = "Рассылка"
    name_plural = "История рассылок"
    icon = "fa-solid fa-clock-rotate-left"
    can_create = False
    can_edit = False
    column_list = [
        Broadcast.created_at,
        Broadcast.text,
        Broadcast.sent_count,
        Broadcast.failed_count,
    ]
    column_default_sort = [(Broadcast.created_at, True)]
    column_labels = {
        Broadcast.created_at: "Когда",
        Broadcast.text: "Текст",
        Broadcast.sent_count: "Доставлено",
        Broadcast.failed_count: "Ошибок",
    }
    column_formatters = {
        Broadcast.text: lambda m, _: (m.text[:80] + "…") if len(m.text) > 80 else m.text
    }


class BroadcastView(BaseView):
    name = "Написать всем"
    icon = "fa-solid fa-bullhorn"

    @expose("/broadcast", methods=["GET", "POST"])
    async def broadcast(self, request: Request):
        context: dict = {"reminder_text": texts.REMINDER}
        async with SessionLocal() as session:
            students = await active_students(session)
            context["active_count"] = len(students)

            if request.method == "POST":
                form = await request.form()
                text = str(form.get("text", "")).strip()
                kind = form.get("kind", "text")
                if kind == "reminder":
                    sent = failed = 0
                    for s in students:
                        ok = await notify.send_reminder(bot, s)
                        sent, failed = sent + ok, failed + (not ok)
                    text = texts.REMINDER
                elif text:
                    sent, failed = await notify.broadcast(bot, students, text)
                else:
                    context["error"] = "Введите текст сообщения"
                    return await self.templates.TemplateResponse(request, "broadcast.html", context)
                session.add(Broadcast(text=text, sent_count=sent, failed_count=failed))
                await session.commit()
                context["result"] = {"sent": sent, "failed": failed}

        return await self.templates.TemplateResponse(request, "broadcast.html", context)


def _sqlite_backup(src: str, dst: str) -> None:
    """Консистентная копия SQLite «на ходу» (бот может писать в базу в этот момент)."""
    with sqlite3.connect(src) as source, sqlite3.connect(dst) as target:
        source.backup(target)


class BackupView(BaseView):
    name = "Резервная копия"
    icon = "fa-solid fa-download"

    @expose("/backup", methods=["GET"])
    async def backup(self, request: Request):
        url = make_url(settings.database_url)
        if url.get_backend_name() != "sqlite" or not url.database:
            return PlainTextResponse(
                "Скачивание копии доступно только для SQLite. "
                "Для MySQL/PostgreSQL используйте резервное копирование самой СУБД.",
                status_code=400,
            )
        fd, tmp = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        await asyncio.to_thread(_sqlite_backup, url.database, tmp)
        return FileResponse(
            tmp,
            filename=f"bot-backup-{datetime.now():%Y-%m-%d_%H-%M}.db",
            media_type="application/octet-stream",
            background=BackgroundTask(os.remove, tmp),
        )
