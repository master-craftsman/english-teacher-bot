# Деплой на Wispbyte (бесплатный тариф)

Бесплатный сервер: 512 МБ RAM, 35% CPU, 1 ГБ диска, без вкладки Databases (это Premium).
Приложение под это подготовлено:

| Ограничение | Решение |
|---|---|
| Нет баз данных на Free | **SQLite** — файл `data/bot.db` на диске сервера (по умолчанию, настраивать ничего не нужно) |
| Нет HTTPS/домена | Бот работает в режиме **polling** — входящий HTTPS не нужен |
| Один порт | Админка и бот — один процесс; порт берётся из `SERVER_PORT`, который выдаёт панель |
| Своего Docker нет | `start.sh`: uv ставит зависимости по `uv.lock`, затем `main.py`; миграции применяются при старте |
| 512 МБ RAM, 1 ГБ диска | Один процесс без воркеров; на диске ~170 МБ (`.venv` + uv, кэш uv отключён) |

Зависимости ставятся через **uv** строго по `uv.lock` — скриптом `start.sh`, который панель
запускает при каждом старте:

1. `git pull`, если код из Git и включён Auto Update;
2. ставит uv (один раз, через pip в `.local/`);
3. `uv sync --frozen` — создаёт/обновляет `.venv` (при перезапуске без изменений — 1–2 секунды);
4. `python main.py` — миграции, админка и бот.

## 1. Startup

Вкладка **Startup**:

**Startup command** → **Edit** → замените всё на:

```bash
bash start.sh
```

| Поле | Значение |
|---|---|
| Docker image | **Python 3.11** (`ghcr.io/parkervcp/yolks:python_3.11`) или новее |
| Packages | оставить пустым |
| App py file (`PY_FILE`) | `main.py` |
| Requirements file (`REQUIREMENTS_FILE`) | не используется (можно оставить `requirements.txt`) |
| User Uploaded Files | `1`, если заливаете файлы архивом (способ А); `0` — если через Git (способ Б) |
| Auto Update | для способа Б — включить, `start.sh` сам сделает `git pull` |

> Если команду запуска поменять нельзя — стандартная тоже сработает: она поставит пакеты
> обычным pip из `requirements.txt` и запустит `main.py`. Просто без uv.

## 2. Залить код

### Способ А — архивом (проще для начала)

```bash
./scripts/make_wispbyte_zip.sh      # → dist/english-teacher-bot.zip
```

1. **Files** → **Upload** → `english-teacher-bot.zip`.
2. Правый клик по архиву → **Unarchive**. `main.py`, `app/`, `requirements.txt` должны оказаться
   **в корне**, а не во вложенной папке.
3. Архив можно удалить.

Обновление: Stop → залить новый архив и распаковать поверх → Start. Новые зависимости uv поставит сам.

### Способ Б — из GitHub с автообновлением

Удобно: `git push` → перезапуск сервера → новая версия.

1. Залейте репозиторий на GitHub (можно приватный).
2. Создайте токен: GitHub → Settings → Developer settings → **Fine-grained token**
   с доступом *Contents: Read-only* только к этому репозиторию.
3. В **Startup**:
   - Git Repo Address (`GIT_ADDRESS`) — `https://github.com/<вы>/english-teacher-bot`
   - Git Branch (`BRANCH`) — `main` (или пусто)
   - Git Username (`USERNAME`) — ваш логин GitHub
   - Git Access Token (`ACCESS_TOKEN`) — токен из п.2
   - User Uploaded Files — `0`
   - Auto Update — включить (`start.sh` при каждом старте делает `git pull`)
4. Код клонируется при **установке** сервера: Settings → **Reinstall Server**
   (на пустом сервере). Перед переустановкой уже работающего сервера скачайте `data/bot.db`.

`.env` и `data/` в git не попадают, поэтому `git pull` их не трогает.

## 3. Переменные окружения

Вкладка **Environment** → **Environment file** `/.env` → **Create it** (или **Paste a .env**)
и вставьте, заполнив своими значениями:

```env
BOT_TOKEN=123456:ваш-токен-от-BotFather
BOT_MODE=polling
TEACHER_IDS=[ваш_telegram_id]

DATABASE_URL=sqlite+aiosqlite:///data/bot.db

ADMIN_USERNAME=admin
ADMIN_PASSWORD=длинный-сложный-пароль
SECRET_KEY=случайная-строка-32+-символа
SCHOOL_TITLE=English with Lola

DEFAULT_PRICE=6000
PAYMENT_PERIOD_DAYS=28
PAYMENT_DEADLINE_HOURS=24
```

- `APP_PORT` **не задавайте** — порт подставится из вкладки **Ports** автоматически (`SERVER_PORT`).
- Свой Telegram ID — у [@userinfobot](https://t.me/userinfobot).
- `SECRET_KEY` — например, `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
- Полный список переменных — в [`.env.example`](.env.example).
- Изменения `.env` применяются при следующем старте сервера.

## 4. Запуск

**Console → Start**. Первый старт — около минуты (uv ставит зависимости), дальше — секунды. В логе:

```
==> Устанавливаю uv 0.11.25
==> uv sync
==> Запуск
Running upgrade  -> 0001, initial: students, payments, broadcasts
Бот запущен в режиме polling
Uvicorn running on http://0.0.0.0:<порт>
```

Проверьте: напишите боту `/start` — вам (учителю) придёт уведомление о новом ученике.

## 5. Админ-кабинет

IP и порт — вкладка **Ports** (или адрес на главной странице сервера):

```
http://<IP>:<порт>/admin
```

⚠️ Соединение без HTTPS: пароль передаётся открытым текстом. Используйте длинный уникальный
`ADMIN_PASSWORD`, не заходите в админку из публичного Wi-Fi.

## Обновление

- **Архивом:** Stop → залить и распаковать новый архив поверх → Start.
- **Через Git:** `git push` → Restart (с включённым Auto Update).

**Не удаляйте `data/` и `.env`** — там база и настройки. Новые миграции применятся сами.

## Резервные копии

На бесплатном тарифе вся база — один файл `data/bot.db`. Регулярно скачивайте копию:

- Админка → **Резервная копия** — скачает консистентный снимок базы на ходу;
- или Files → `data/bot.db` → Download (лучше при остановленном сервере);
- или вкладка **Backups**, если она доступна на тарифе;
- во вкладке **Schedules** можно настроить, например, ежесуточный Restart.

Восстановление: Stop → загрузите файл как `data/bot.db` → Start.

## Если что-то не так

| Симптом | Что проверить |
|---|---|
| `ModuleNotFoundError` | Startup command не `bash start.sh`, или упал `uv sync` — смотрите вывод после `==> uv sync`. Сбросить окружение: удалить папку `.venv` и перезапустить |
| `start.sh: No such file` | Файлы распаковались во вложенную папку — перенесите в корень |
| `uv.lock … needs to be updated` | Меняли зависимости без `uv lock` — выполните локально `uv lock` и залейте `uv.lock` |
| `ValidationError … bot_token / admin_password / secret_key` | Не создан `/.env` во вкладке Environment или не заполнены обязательные переменные |
| `TelegramUnauthorizedError` | Неверный `BOT_TOKEN` |
| `TelegramConflictError` | Этот же бот запущен где-то ещё (например, локально) — остановите вторую копию |
| Админка не открывается | Порт в адресе должен совпадать с вкладкой Ports; в логе — `Uvicorn running on …:<тот же порт>` |
| `SyntaxError` / `ImportError: cannot import name 'UTC'` | Docker image ниже Python 3.11 — смените в Startup |

## Когда вырастете из Free

- **Premium с Databases (MySQL):** создайте базу в панели и поменяйте одну строку в `.env`:
  `DATABASE_URL=mysql+aiomysql://USER:PASSWORD@HOST:3306/DBNAME`.
  Данные из SQLite автоматически не переносятся.
- **Свой домен с HTTPS:** можно перейти на `BOT_MODE=webhook` (см. README).
