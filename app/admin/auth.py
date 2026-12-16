import secrets

from sqladmin.authentication import AuthenticationBackend
from starlette.requests import Request

from app.config import settings


class AdminAuth(AuthenticationBackend):
    async def login(self, request: Request) -> bool:
        form = await request.form()
        ok = secrets.compare_digest(
            str(form.get("username", "")), settings.admin_username
        ) & secrets.compare_digest(str(form.get("password", "")), settings.admin_password)
        if ok:
            request.session.update({"admin": True})
        return ok

    async def logout(self, request: Request) -> bool:
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        return bool(request.session.get("admin"))
