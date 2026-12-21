#!/usr/bin/env bash
# Запуск клиентского стека из ЭТОЙ папки (compose + .env). Без git.
set -euo pipefail
cd "$(dirname "$0")"

need() { command -v "$1" >/dev/null 2>&1 || { echo "Нужен: $1"; exit 1; }; }
need docker
docker compose version >/dev/null 2>&1 || { echo "Нужен Docker Compose v2"; exit 1; }

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Создан .env из шаблона — заполните SECRET_KEY и POSTGRES_PASSWORD"
  exit 1
fi

# shellcheck disable=SC1091
set -a && . ./.env && set +a

rand() {
  if command -v openssl >/dev/null 2>&1; then openssl rand -hex 32
  else head -c 48 /dev/urandom | od -An -tx1 | tr -d ' \n' | head -c 64
  fi
}

CHANGED=0
if [ -z "${SECRET_KEY:-}" ]; then
  SECRET_KEY="$(rand)"
  if grep -q '^SECRET_KEY=' .env; then sed -i.bak "s|^SECRET_KEY=.*|SECRET_KEY=${SECRET_KEY}|" .env
  else echo "SECRET_KEY=${SECRET_KEY}" >> .env; fi
  CHANGED=1
fi
if [ -z "${POSTGRES_PASSWORD:-}" ]; then
  POSTGRES_PASSWORD="$(rand | head -c 32)"
  if grep -q '^POSTGRES_PASSWORD=' .env; then sed -i.bak "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=${POSTGRES_PASSWORD}|" .env
  else echo "POSTGRES_PASSWORD=${POSTGRES_PASSWORD}" >> .env; fi
  CHANGED=1
fi
rm -f .env.bak 2>/dev/null || true
chmod 600 .env 2>/dev/null || true

# INSTALL_HOST_PATH = эта папка
HERE="$(pwd -P)"
if grep -q '^INSTALL_HOST_PATH=' .env; then
  sed -i.bak "s|^INSTALL_HOST_PATH=.*|INSTALL_HOST_PATH=${HERE}|" .env
else
  echo "INSTALL_HOST_PATH=${HERE}" >> .env
fi
rm -f .env.bak 2>/dev/null || true

if [ -n "${UPDATE_REGISTRY_USER:-}" ] && [ -n "${UPDATE_REGISTRY_TOKEN:-}" ]; then
  HOST="${BACKEND_IMAGE%%/*}"
  echo "$UPDATE_REGISTRY_TOKEN" | docker login "$HOST" -u "$UPDATE_REGISTRY_USER" --password-stdin || true
fi

echo "==> docker compose pull && up -d"
docker compose --env-file .env pull
docker compose --env-file .env up -d

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
PORT="${APP_PORT:-3080}"
echo
echo "Готово. Откройте http://${IP:-СЕРВЕР}:${PORT}"
echo "1) Введите лицензию"
echo "2) Пройдите мастер первичной настройки и создайте учётную запись директора"
[ "$CHANGED" = 1 ] && echo "(секреты в .env сгенерированы автоматически)"
