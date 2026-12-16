# English Teacher Bot

Telegram-бот для учителя английского: регистрация учеников, напоминания об оплате абонемента,
отметка «Оплачено» и кабинет учителя — прямо в Telegram, без веб-админки.

**Стек:** FastAPI · SQLAlchemy 2 (async) · Alembic · aiogram 3 · SQLite / MySQL / PostgreSQL

🚀 **Хостинг на Wispbyte (бесплатный тариф) с автодеплоем: [DEPLOY_WISPBYTE.md](DEPLOY_WISPBYTE.md)**

`git push` в `main` → CI (ruff + pytest) → ветка `production` → сервер сам подтягивает код за ~минуту.

## Как это выглядит для ученика

1. `/start` → «Вы зарегистрировались в боте. После подтверждения преподавателем вы будете получать уведомления об оплате.»
2. Учитель подтверждает → «✅ Преподаватель подтвердил вас…» и появляется кнопка **💳 Моя оплата**.
3. **💳 Моя оплата** → «Информация об оплате: Стоимость: 6000 ₽, Дата следующей оплаты: 27.07.2026» + кнопка **✅ Оплачено**.
4. Напоминание «**Hey there!** У вас прошёл последний урок по абонементу…» + **✅ Оплачено**.
5. **✅ Оплачено** → «Спасибо! Сообщение об оплате отправлено преподавателю.»
6. Учитель подтверждает оплату → дата следующей оплаты сдвигается на `PAYMENT_PERIOD_DAYS` (по умолчанию 28 дней).

## Кабинет учителя (в Telegram)

Учитель — это пользователь, чей Telegram ID указан в `TEACHER_IDS`. Ему бот вместо регистрации
показывает меню:

| Кнопка | Что делает |
|---|---|
| **👥 Ученики** | Вкладки ⏳ новые / ✅ активные / 🚫 архив, по 8 на страницу. Карточка ученика: подтвердить / отклонить, 🔔 напомнить об оплате, ✅ оплата получена (если ученик не нажал «Оплачено»), 💵 цена, 📅 дата оплаты, 📝 заметка, в архив / вернуть |
| **💰 Оплаты** | Оплаты на проверке с кнопками «✅ Оплата пришла / ❌ Не пришла» + ближайшие даты оплат (🔴 просрочено, 🟡 ≤ 3 дней) |
| **📣 Рассылка** | Любое сообщение (текст, фото, видео, файл, голосовое) всем активным ученикам — с подтверждением |
| **🔔 Напомнить всем** | Напоминание «Hey there!» с кнопкой «✅ Оплачено» всем активным |
| **💾 Бэкап** | Присылает файл базы SQLite в чат |

Команды учителя: `/menu`, `/cancel` (прервать ввод), `/backup`.

Уведомления приходят сами: о новом ученике (с кнопками «Подтвердить / Отклонить»)
и об отметке «Оплачено» (с кнопками «Оплата пришла / Не пришла»).

## Запуск локально

```bash
cp .env.example .env          # заполните BOT_TOKEN и TEACHER_IDS
uv sync
uv run python main.py         # миграции применятся сами, база — data/bot.db (SQLite)
```

Бот работает в режиме polling (`BOT_MODE=polling`). Напишите ему `/start` со своего аккаунта — откроется кабинет учителя.

Свой Telegram ID можно узнать у [@userinfobot](https://t.me/userinfobot).

## Настройки

Всё настраивается переменными окружения — полный список с комментариями в [`.env.example`](.env.example).
Обязательные (без значений по умолчанию): `BOT_TOKEN`, `TEACHER_IDS`,
а при `BOT_MODE=webhook` ещё и `WEBHOOK_SECRET`.

| Переменная | По умолчанию | Что делает |
|---|---|---|
| `DEFAULT_PRICE` | `6000` | цена абонемента для новых учеников, ₽ |
| `PAYMENT_PERIOD_DAYS` | `28` | на сколько дней сдвигается дата оплаты после подтверждения |
| `PAYMENT_DEADLINE_HOURS` | `24` | «за N часов до занятия» в напоминании |
| `BROADCAST_DELAY_SECONDS` | `0.05` | пауза между сообщениями рассылки |
| `TEACHER_IDS` | — | Telegram ID учителей (JSON-список): кабинет в боте и уведомления |
| `DATABASE_URL` | `sqlite+aiosqlite:///data/bot.db` | SQLite, MySQL (`mysql+aiomysql://…`) или PostgreSQL (`postgresql+asyncpg://…`) |
| `SCHOOL_TITLE` | `English Teacher` | название в меню учителя |
| `APP_HOST` / `APP_PORT` / `LOG_LEVEL` | `0.0.0.0` / `8000` / `INFO` | HTTP-сервер; если `APP_PORT` не задан — берётся `SERVER_PORT` панели хостинга |
| `RUN_MIGRATIONS` | `true` | применять миграции при старте |
| `WEBHOOK_PATH` | `/webhook` | путь вебхука |

## Свой VPS с Docker (Postgres + webhook)

```env
BOT_MODE=webhook
WEBHOOK_BASE_URL=https://your-domain.com
WEBHOOK_SECRET=<случайная строка>
POSTGRES_USER=bot
POSTGRES_PASSWORD=<пароль>
POSTGRES_DB=bot
```

`DATABASE_URL` для контейнера compose соберёт сам из `POSTGRES_*`.

```bash
docker compose up -d --build
```

При старте миграции применяются автоматически, webhook ставится на `${WEBHOOK_BASE_URL}/webhook`.
Нужен HTTPS (nginx/Caddy перед контейнером).

## Структура

```
app/
  __main__.py        запуск: миграции + uvicorn (python main.py / python -m app)
  main.py            FastAPI: lifespan (polling/webhook), /webhook, /health, меню команд
  config.py          настройки из .env
  db.py, models.py   SQLAlchemy: Student, Payment, Broadcast
  texts.py           все тексты бота
  bot/
    student.py       ученик: /start, «Моя оплата», «Оплачено»
    teacher.py       кабинет учителя: ученики, оплаты, рассылка, бэкап
    keyboards.py, filters.py, middlewares.py, loader.py
  services/
    students.py      бизнес-логика (регистрация, подтверждение, оплаты) — без Telegram
    notify.py        отправка сообщений ученикам и учителю
    backup.py        консистентная копия SQLite
migrations/          Alembic
tests/               pytest
main.py              точка входа (миграции + сервер + бот)
start.sh             запуск на сервере без Docker: uv sync --frozen → main.py + автообновление из Git
.github/workflows/   CI: линтер, тесты, выкладка зелёного main в ветку production
requirements.txt     запасной вариант для pip (генерируется из uv.lock)
scripts/             сборка архива для Wispbyte
```

## Разработка

```bash
uv run pytest
uv run ruff check . && uv run ruff format .
uv run alembic revision --autogenerate -m "..."   # после изменения моделей
uv export --no-dev --no-hashes --no-emit-project -o requirements.txt   # после изменения зависимостей
```

## Идеи на потом

- Автоматические напоминания по расписанию (за N дней до `next_payment_date`) — APScheduler/cron.
- Учёт уроков в абонементе (сколько осталось) и автонапоминание после последнего.
- Приём чека/скриншота прямо в боте и пересылка учителю.
