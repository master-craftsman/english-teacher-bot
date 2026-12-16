from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.bot import student, teacher
from app.bot.middlewares import DbSessionMiddleware, PerUserLockMiddleware
from app.config import settings

bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))

dp = Dispatcher()
dp.update.outer_middleware(PerUserLockMiddleware())
dp.update.outer_middleware(DbSessionMiddleware())
# Порядок важен: учитель первым — у него свой /start (меню кабинета)
dp.include_routers(teacher.router, student.router)
