from pathlib import Path

from fastapi import FastAPI
from sqladmin import Admin

from app.admin.auth import AdminAuth
from app.admin.views import (
    BackupView,
    BroadcastAdmin,
    BroadcastView,
    PaymentAdmin,
    StudentAdmin,
)
from app.config import settings
from app.db import engine

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"


def setup_admin(app: FastAPI) -> Admin:
    admin = Admin(
        app,
        engine,
        title=f"{settings.school_title} — кабинет",
        authentication_backend=AdminAuth(secret_key=settings.secret_key),
        templates_dir=str(TEMPLATES_DIR),
    )
    for view in (StudentAdmin, PaymentAdmin, BroadcastAdmin, BroadcastView, BackupView):
        admin.add_view(view)
    return admin
