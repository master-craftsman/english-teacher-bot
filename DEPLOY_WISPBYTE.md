# Деплой на Wispbyte (бесплатный тариф) с автообновлением из GitHub

**Флоу:** `git push` в `main` → GitHub Actions гоняет линтер и тесты → если всё зелёное,
коммит попадает в ветку `production` → сервер на Wispbyte в течение ~минуты сам подтягивает код,
ставит зависимости через **uv** и мягко перезапускает бота. Сломанный код до сервера не доходит.

```
git push ──► GitHub: main ──CI ✅──► production ──(раз в минуту)──► Wispbyte: start.sh
                                                                     ├─ git reset на новый коммит
                                                                     ├─ uv sync --frozen
                                                                     └─ перезапуск main.py
```

Если `uv sync` на сервере упадёт — `start.sh` откатится на прежнюю версию, бот продолжит работать.

## Почему так устроено

| Ограничение Free (512 МБ, 35% CPU, 1 ГБ) | Решение |
|---|---|
| Нет баз данных (Premium) | **SQLite** — файл `data/bot.db` на диске сервера, git его не трогает |
| Нет HTTPS/домена | Бот работает в режиме **polling** |
| Нет HTTPS для веб-админки | Кабинет учителя — прямо в боте, наружу ничего не открыто, кроме `/health` |
| Своего Docker нет | `start.sh`: uv ставит зависимости по `uv.lock`, затем `main.py` |
| 1 ГБ диска | На диске ~170 МБ (`.venv` + uv), кэш uv отключён |

---

## 1. GitHub

1. Создайте репозиторий (лучше **приватный**) и запушьте код:

   ```bash
   git remote add origin git@github.com:<вы>/english-teacher-bot.git
   git push -u origin main
   ```

   Адрес — SSH (`git@github.com:…`): по HTTPS GitHub не принимает пароль, нужен токен.
   Проверить, что SSH-ключ привязан к GitHub: `ssh -T git@github.com`.

2. Дождитесь зелёного прогона во вкладке **Actions** — появится ветка `production`.
   Если job `release` упал с 403: Settings → Actions → General → Workflow permissions →
   **Read and write permissions**.

3. Создайте токен для сервера (только чтение одного репозитория):
   GitHub → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** →
   Generate new token → Repository access: *Only select repositories* → ваш репозиторий →
   Permissions → **Contents: Read-only**. Срок действия — на ваш выбор (по истечении обновите
   его в панели и в `.git/config` на сервере, либо удалите папку `.git` — склонируется заново).

## 2. Startup (панель Wispbyte)

Вкладка **Startup**:

**Docker image** — **Python 3.11** (`ghcr.io/parkervcp/yolks:python_3.11`) или новее.

**Packages** — пусто.

**Variables:**

| Переменная | Значение |
|---|---|
| Git Repo Address (`GIT_ADDRESS`) | `https://github.com/<вы>/english-teacher-bot` |
| Git Branch (`BRANCH`) | `production` |
| Git Username (`USERNAME`) | ваш логин GitHub |
| Git Access Token (`ACCESS_TOKEN`) | токен из шага 1.3 |
| Auto Update | **включить** |
| User Uploaded Files | `0` |
| App py file (`PY_FILE`) | `main.py` |
| Requirements file | не используется |

**Startup command** → **Edit** → замените целиком на:

```bash
if [[ ! -d .git ]]; then R="${GIT_ADDRESS#https://}"; [[ -n "${ACCESS_TOKEN:-}" ]] && R="${USERNAME}:${ACCESS_TOKEN}@${R}"; git init -q && git remote add origin "https://${R}" && git fetch -q origin "${BRANCH:-main}" && git reset -q --hard FETCH_HEAD || exit 1; fi; exec bash start.sh
```

Что она делает: при самом первом старте клонирует репозиторий прямо в папку сервера
(переустанавливать сервер не нужно, `.env` не затрагивается), дальше просто запускает `start.sh`.

Нажмите **Save** и убедитесь, что после перезагрузки страницы в поле осталась именно эта команда,
а не стандартная (`if [[ -d .git ]] && … /usr/local/bin/python /home/container/${PY_FILE}`).

**Заглушка `main.py`.** Панель перед запуском проверяет, что файл из `PY_FILE` существует,
а на пустом сервере его ещё нет. Files → **New File** → имя `main.py`, содержимое пустое → Save.
При первом старте клонирование заменит его настоящим.

> Публичный репозиторий клонируется без токена — `USERNAME` и `ACCESS_TOKEN` можно оставить пустыми.

> Токен сохраняется в `.git/config` на сервере — поэтому он только на чтение и только к одному репозиторию.
> Сервер ходит в GitHub по HTTPS с токеном, а не по SSH: в панели есть готовые поля для токена,
> а SSH потребовал бы класть приватный ключ и `known_hosts` на сервер вручную.

## 3. Переменные окружения

Вкладка **Environment** → **Environment file** `/.env` → **Create it** / **Paste a .env**:

```env
BOT_TOKEN=123456:ваш-токен-от-BotFather
BOT_MODE=polling
TEACHER_IDS=[ваш_telegram_id]

DATABASE_URL=sqlite+aiosqlite:///data/bot.db

SCHOOL_TITLE=English with Lola

# Пакет по умолчанию для новых учеников и валюты на выбор
DEFAULT_LESSONS=8
DEFAULT_PRICE=6000
DEFAULT_CURRENCY=RUB
CURRENCIES=RUB,USD,EUR,KZT
PAYMENT_DEADLINE_HOURS=24

# Ежедневное ревью напоминаний учителю
REVIEW_TIME=10:00
TIMEZONE=Europe/Moscow

# Как часто проверять GitHub на новую версию, секунд (0 — не проверять)
UPDATE_INTERVAL=60
```

- `APP_PORT` **не задавайте** — порт подставится из вкладки **Ports** (`SERVER_PORT`).
- `TEACHER_IDS` — ваш Telegram ID (узнать у [@userinfobot](https://t.me/userinfobot)); у этих людей бот откроет кабинет учителя.
- Полный список переменных — в [`.env.example`](.env.example).
- Изменения `.env` применяются при следующем старте (Restart).

## 4. Запуск

**Console → Start**. Первый старт — около минуты, дальше — секунды. В консоли:

```
==> [12:00:01] Устанавливаю uv 0.11.25
==> [12:00:06] uv sync
==> [12:00:12] Приложение запущено (версия a1b2c3d)
Running upgrade  -> 0001, initial: students, payments, broadcasts
Бот запущен в режиме polling, версия a1b2c3d
Uvicorn running on http://0.0.0.0:<порт>
```

Проверьте: напишите боту `/start` со своего аккаунта — откроется кабинет учителя.
С другого аккаунта `/start` — это регистрация ученика, вам придёт уведомление.

## 5. Кабинет учителя

Всё управление — в самом боте: **👥 Ученики**, **💰 Оплаты**, **📣 Рассылка**, **🔔 Напомнить всем**,
**💾 Бэкап** (подробнее — в README). Веб-админки нет, поэтому открывать в браузере ничего не нужно.

Какая версия сейчас на сервере: `http://<IP>:<порт>/health` → `{"status":"ok","version":"a1b2c3d"}`
(IP и порт — вкладка **Ports**).

---

## Ежедневная работа

```bash
# правите код
uv run pytest            # по желанию, CI всё равно проверит
git commit -am "..."
git push                 # через 1–3 минуты новая версия на сервере
```

В консоли сервера появится:

```
==> [14:02:10] Новая версия: a1b2c3d → e4f5a6b
==> [14:02:10] uv sync
==> [14:02:11] Перезапуск приложения
==> [14:02:13] Приложение запущено (версия e4f5a6b)
```

- Поменяли зависимости → `uv add <пакет>` / `uv lock`, закоммитьте `uv.lock`
  и обновите `requirements.txt` (`uv export --no-dev --no-hashes --no-emit-project -o requirements.txt`) —
  CI проверяет, что он актуален.
- Новые миграции применяются автоматически при перезапуске.
- Изменения в самом `start.sh` вступают в силу после ручного **Restart**.
- Откатиться: `git revert <коммит> && git push`.

## Резервные копии

Вся база — один файл `data/bot.db`. Регулярно скачивайте копию:

- в боте **💾 Бэкап** (или `/backup`) — консистентный снимок «на ходу» придёт файлом в чат;
- или Files → `data/bot.db` → Download (лучше при остановленном сервере);
- или вкладка **Backups**, если доступна на тарифе.

Восстановление: Stop → загрузите файл как `data/bot.db` → Start.

## Если что-то не так

| Симптом | Что проверить |
|---|---|
| `can't open file '/home/container/main.py'` и в логе строка `…/usr/local/bin/python /home/container/${PY_FILE}` | Работает стандартная команда запуска — замените её на нашу (шаг 2) и создайте заглушку `main.py` |
| «Startup file not found» в панели | Создайте пустой `main.py` в Files (шаг 2) |
| `fatal: could not read Username` / `Authentication failed` | `USERNAME` / `ACCESS_TOKEN` / доступ токена к репозиторию |
| `couldn't find remote ref production` | CI ещё не создал ветку `production` — дождитесь зелёного прогона или временно `BRANCH=main` |
| `git fetch origin … не удался` в логе | То же; сервер продолжит работать на текущей версии |
| Пуш есть, а сервер не обновился | Прогон CI красный (вкладка Actions)? Auto Update включён? `UPDATE_INTERVAL` > 0? |
| `uv sync не удался — откат` | Битый/неактуальный `uv.lock` — `uv lock` локально и запушьте |
| `ValidationError … bot_token / teacher_ids` | Не создан `/.env` во вкладке Environment или не заполнены `BOT_TOKEN` / `TEACHER_IDS` |
| `TelegramUnauthorizedError` | Неверный `BOT_TOKEN` |
| `TelegramConflictError` | Этот же бот запущен где-то ещё (например, локально) — остановите вторую копию |
| На `/start` бот регистрирует вас как ученика | Ваш ID не в `TEACHER_IDS` (формат `[123456789]`); после правки `.env` — Restart |
| `SyntaxError` / `cannot import name 'UTC'` | Docker image ниже Python 3.11 |
| Нужно начать с чистого листа | Stop → удалить `.git` и `.venv` (не `data/` и `.env`!) → Start |

## Без GitHub (архивом)

Если нужно залить код вручную: `./scripts/make_wispbyte_zip.sh` → Files → Upload →
Unarchive в корень. Startup command — просто `bash start.sh`, Git-переменные пустые,
User Uploaded Files = `1`. Автообновления в этом режиме нет.

## Когда вырастете из Free

- **Premium с Databases (MySQL):** создайте базу в панели и поменяйте строку в `.env`:
  `DATABASE_URL=mysql+aiomysql://USER:PASSWORD@HOST:3306/DBNAME`
  (драйвер MySQL `start.sh` доустановит сам при следующем старте)
  (данные из SQLite автоматически не переносятся).
- **Свой домен с HTTPS:** можно перейти на `BOT_MODE=webhook` (см. README).
