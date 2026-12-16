# Деплой на Wispbyte (бесплатный тариф)

Бесплатный сервер: 512 МБ RAM, 35% CPU, 1 ГБ диска, без вкладки Databases (это Premium).
Приложение под это подготовлено:

| Ограничение | Решение |
|---|---|
| Нет баз данных на Free | **SQLite** — файл `data/bot.db` на диске сервера (по умолчанию, настраивать ничего не нужно) |
| Нет HTTPS/домена | Бот работает в режиме **polling** — входящий HTTPS не нужен |
| Один порт | Админка и бот — один процесс; порт берётся из `SERVER_PORT`, который выдаёт панель |
| Нет Docker | Запуск `python main.py`, зависимости из `requirements.txt`, миграции применяются при старте |
| 512 МБ RAM | Один процесс без воркеров; в простое ~30–100 МБ |

> Точные названия полей в панели могут немного отличаться — Wispbyte построен на Pterodactyl,
> ориентируйтесь на смысл.

## 1. Подготовить архив

```bash
./scripts/make_wispbyte_zip.sh      # → dist/english-teacher-bot.zip
```

Архив собирается из последнего коммита, поэтому `.env` и локальная база в него не попадают.

## 2. Загрузить файлы

1. Панель → **Files** → **Upload** → `english-teacher-bot.zip`.
2. Правый клик по архиву → **Unarchive**. Файлы (`main.py`, `app/`, `requirements.txt`, …)
   должны лежать **в корне**, не во вложенной папке. Если оказались в папке — перенесите (Move) в `/`.
3. Архив можно удалить.

## 3. Создать `.env`

Files → **New File** → имя `.env`, вставьте и заполните:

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

`APP_PORT` **не задавайте** — порт подставится из панели автоматически.
Полный список переменных с пояснениями — в [`.env.example`](.env.example).

- Свой Telegram ID — у [@userinfobot](https://t.me/userinfobot).
- `SECRET_KEY` — например, `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

## 4. Startup

Вкладка **Startup**:

- **Docker Image / версия Python** — 3.11 или новее (лучше 3.12).
- **Main file / App py file** (`PY_FILE`) — `main.py`.
- **Requirements file** (`REQUIREMENTS_FILE`) — `requirements.txt`.
- Если есть переключатель установки зависимостей для загруженных файлов
  (например, **User Uploaded Files** / `USER_UPLOAD`) — включите (`1`/`true`),
  иначе `requirements.txt` может не устанавливаться.

## 5. Запуск

**Console → Start**. При первом запуске ставятся зависимости (1–3 минуты), затем в логе:

```
Running upgrade  -> 0001, initial: students, payments, broadcasts
Бот запущен в режиме polling
Uvicorn running on http://0.0.0.0:<порт>
```

Проверьте: напишите боту `/start` — вам (учителю) придёт уведомление о новом ученике.

## 6. Админ-кабинет

Адрес сервера и порт — вкладка **Network** (или «Address» на главной странице сервера):

```
http://<IP>:<порт>/admin
```

⚠️ Соединение без HTTPS: пароль передаётся открытым текстом. Используйте длинный уникальный
`ADMIN_PASSWORD`, не заходите в админку из публичного Wi-Fi.

## Обновление

1. Соберите новый архив (`./scripts/make_wispbyte_zip.sh`).
2. **Stop** → загрузите и распакуйте поверх (подтвердите замену файлов).
   **Не удаляйте папку `data/` и `.env`** — там база и настройки.
3. **Start**. Новые миграции применятся сами.

## Резервные копии

На бесплатном тарифе вся база — один файл `data/bot.db`. Регулярно скачивайте копию:

- Админка → **Резервная копия** — скачает консистентный снимок базы на ходу;
- или Files → `data/bot.db` → Download (лучше при остановленном сервере);
- или вкладка **Backups**, если она доступна на тарифе.

Восстановление: Stop → загрузите файл как `data/bot.db` → Start.

## Если что-то не так

| Симптом | Что проверить |
|---|---|
| `ModuleNotFoundError` | Зависимости не установились: Startup → requirements file = `requirements.txt`, включена установка для загруженных файлов; перезапустите |
| `ValidationError … bot_token / admin_password / secret_key` | Нет `.env` в корне или не заполнены обязательные переменные |
| `TelegramUnauthorizedError` | Неверный `BOT_TOKEN` |
| `TelegramConflictError` | Этот же бот запущен где-то ещё (например, локально) — остановите вторую копию |
| Админка не открывается | Порт в адресе должен совпадать с вкладкой Network; в логе — `Uvicorn running on …:<тот же порт>` |
| `SyntaxError` / `ImportError: cannot import name 'UTC'` | Версия Python ниже 3.11 — смените Docker Image |

## Когда вырастете из Free

- **Premium с Databases (MySQL):** создайте базу в панели и поменяйте одну строку в `.env`:
  `DATABASE_URL=mysql+aiomysql://USER:PASSWORD@HOST:3306/DBNAME`.
  Данные из SQLite автоматически не переносятся.
- **Свой домен с HTTPS:** можно перейти на `BOT_MODE=webhook` (см. README).
