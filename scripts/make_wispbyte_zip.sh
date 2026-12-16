#!/usr/bin/env sh
# Собирает архив для загрузки в File Manager Wispbyte из последнего коммита.
# .env, .venv, data/ и прочее из .gitignore в архив не попадают.
set -e
cd "$(dirname "$0")/.."
mkdir -p dist
uv export --no-dev --no-hashes --no-emit-project --format requirements-txt -q -o requirements.txt
if ! git diff --quiet -- requirements.txt; then
  echo "requirements.txt изменился — закоммитьте его и запустите скрипт снова" >&2
  exit 1
fi
git archive --format=zip -o dist/english-teacher-bot.zip HEAD
echo "Готово: dist/english-teacher-bot.zip"
