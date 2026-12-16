#!/usr/bin/env bash
# Запуск на Wispbyte / Pterodactyl (и любом сервере без Docker).
#
#   1) если код из Git и включён AUTO_UPDATE — подтягивает последнюю версию ветки BRANCH
#   2) ставит uv (через pip, в .local/), если его нет
#   3) uv sync --frozen — зависимости строго по uv.lock в .venv
#   4) запускает python main.py (миграции + админка + бот)
#   5) пока работает — раз в UPDATE_INTERVAL секунд проверяет ветку на GitHub;
#      есть новый коммит → git reset на него → uv sync → мягкий перезапуск приложения.
#      Если uv sync упал — откатывается на прежнюю версию и продолжает работать.
#
# Команда запуска в панели — см. DEPLOY_WISPBYTE.md.
# Весь код внутри main(): bash разбирает функцию целиком до выполнения,
# поэтому обновление самого start.sh через git не ломает уже запущенный скрипт.

main() {
  set -uo pipefail
  cd "$(dirname "$0")" || exit 1
  ROOT="$PWD"

  UV_VERSION="${UV_VERSION:-0.11.25}"
  PYTHON="${PYTHON:-$(command -v python3 || command -v python)}"
  BRANCH="${BRANCH:-main}"
  AUTO_UPDATE="${AUTO_UPDATE:-0}"
  UPDATE_INTERVAL="${UPDATE_INTERVAL:-60}"

  export UV_PYTHON_DOWNLOADS=never # Python из образа, свой не качаем
  export UV_NO_CACHE=1             # без кэша пакетов: на Free всего 1 ГБ диска
  export UV_LINK_MODE=copy
  export UV_PROJECT_ENVIRONMENT="$ROOT/.venv"

  APP_PID=""
  trap shutdown INT TERM

  if auto_update_on; then
    if fetch_new; then
      git reset -q --hard "$NEW_SHA"
      log "Код обновлён до $(short HEAD)"
    fi
  fi

  ensure_uv || exit 1
  sync_deps || exit 1
  start_app

  local last_check
  last_check=$(date +%s)
  while true; do
    sleep 5 &
    wait $!

    if ! kill -0 "$APP_PID" 2>/dev/null; then
      wait "$APP_PID"
      local code=$?
      log "Приложение завершилось с кодом $code"
      exit "$code"
    fi

    if auto_update_on && (($(date +%s) - last_check >= UPDATE_INTERVAL)); then
      last_check=$(date +%s)
      if fetch_new; then
        deploy "$NEW_SHA"
      fi
    fi
  done
}

log() { echo "==> [$(date '+%H:%M:%S')] $*"; }
short() { git rev-parse --short "$1" 2>/dev/null || echo "-"; }

auto_update_on() {
  [[ -d .git ]] && [[ "$AUTO_UPDATE" == "1" || "$AUTO_UPDATE" == "true" ]] && ((UPDATE_INTERVAL > 0))
}

# true, если в удалённой ветке есть коммит, отличный от текущего (кладёт его в NEW_SHA)
fetch_new() {
  if ! git fetch -q origin "$BRANCH" 2>/dev/null; then
    log "git fetch origin $BRANCH не удался — проверьте GIT_ADDRESS / ACCESS_TOKEN / BRANCH"
    return 1
  fi
  NEW_SHA=$(git rev-parse FETCH_HEAD)
  [[ "$NEW_SHA" != "$(git rev-parse HEAD 2>/dev/null)" ]]
}

ensure_uv() {
  if command -v uv >/dev/null 2>&1; then
    UV="$(command -v uv)"
    return 0
  fi
  UV="$ROOT/.local/bin/uv"
  if [[ -x "$UV" ]] && [[ "$("$UV" --version | cut -d' ' -f2)" == "$UV_VERSION" ]]; then
    return 0
  fi
  log "Устанавливаю uv $UV_VERSION"
  "$PYTHON" -m pip install --quiet --disable-pip-version-check --prefix "$ROOT/.local" "uv==$UV_VERSION"
}

sync_deps() {
  log "uv sync"
  "$UV" sync --frozen --no-dev --no-install-project --python "$PYTHON"
}

start_app() {
  "$ROOT/.venv/bin/python" main.py &
  APP_PID=$!
  log "Приложение запущено (версия $(short HEAD))"
}

stop_app() {
  [[ -n "$APP_PID" ]] && kill -0 "$APP_PID" 2>/dev/null || return 0
  kill -TERM "$APP_PID" 2>/dev/null
  for _ in $(seq 1 30); do
    kill -0 "$APP_PID" 2>/dev/null || break
    sleep 1
  done
  kill -KILL "$APP_PID" 2>/dev/null
  wait "$APP_PID" 2>/dev/null
  APP_PID=""
}

deploy() {
  local new="$1" old
  old=$(git rev-parse HEAD)
  log "Новая версия: $(short "$old") → $(short "$new")"
  git reset -q --hard "$new"
  if sync_deps; then
    log "Перезапуск приложения"
    stop_app
    start_app
  else
    log "uv sync не удался — откат на $(short "$old"), приложение продолжает работать"
    git reset -q --hard "$old"
    sync_deps
  fi
}

shutdown() {
  log "Остановка"
  stop_app
  exit 0
}

main "$@"
exit $?
