#!/usr/bin/env sh
# Self-update клиента: только docker pull образов (без git).
# Запускается helper-контейнером из backend-образа.
set -eu

INSTALL_ROOT="${INSTALL_ROOT:-/install}"
JOB_FILE="${INSTALL_ROOT}/.update_job.json"
STARTED_AT="${UPDATE_JOB_STARTED_AT:-}"
CHANNEL_URL="${UPDATE_CHANNEL_URL:-}"
REG_USER="${UPDATE_REGISTRY_USER:-}"
REG_TOKEN="${UPDATE_REGISTRY_TOKEN:-}"

cd "$INSTALL_ROOT"

write_job() {
  status="$1"
  message="$2"
  finished="$3"
  now=$(date -u +"%Y-%m-%dT%H:%M:%S")
  started="${STARTED_AT:-$now}"
  fin_line="null"
  if [ -n "$finished" ]; then
    fin_line="\"$finished\""
  fi
  msg=$(printf '%s' "$message" | sed 's/"/\\"/g')
  log_snip=""
  if [ -f /tmp/pw-update.log ]; then
    log_snip=$(tail -c 6000 /tmp/pw-update.log | sed 's/\\/\\\\/g; s/"/\\"/g' | tr '\n' ' ' | tr '\r' ' ')
  fi
  cat > "$JOB_FILE" <<EOF
{
  "status": "$status",
  "started_at": "$started",
  "finished_at": $fin_line,
  "message": "$msg",
  "log": "$log_snip",
  "elapsed_hint_min": "2–8"
}
EOF
}

trap 'write_job failed "Ошибка обновления (скрипт прерван)" "$(date -u +"%Y-%m-%dT%H:%M:%S")"' EXIT

echo "==> Alexandria image update in $INSTALL_ROOT" | tee /tmp/pw-update.log
write_job running "Проверка канала обновлений…" ""

if [ ! -f docker-compose.yml ] && [ ! -f compose.yml ]; then
  echo "ERROR: в $INSTALL_ROOT нет docker-compose.yml" | tee -a /tmp/pw-update.log
  exit 1
fi
COMPOSE_FILE=docker-compose.yml
[ -f compose.yml ] && [ ! -f docker-compose.yml ] && COMPOSE_FILE=compose.yml

ENV_FILE=".env"
[ -f "$ENV_FILE" ] || {
  echo "ERROR: нет $ENV_FILE" | tee -a /tmp/pw-update.log
  exit 1
}

if [ -x /usr/local/bin/docker ]; then
  DOCKER=/usr/local/bin/docker
else
  DOCKER=docker
fi

if ! $DOCKER info >/dev/null 2>&1; then
  echo "ERROR: нет доступа к Docker socket" | tee -a /tmp/pw-update.log
  exit 1
fi

run_compose() {
  if $DOCKER compose version >/dev/null 2>&1; then
    $DOCKER compose "$@"
  else
    echo "ERROR: docker compose не найден" | tee -a /tmp/pw-update.log
    exit 1
  fi
}

# Подтянуть version.json и прописать образы в .env
if [ -n "$CHANNEL_URL" ]; then
  write_job running "Чтение version.json…" ""
  AUTH_HDR=""
  if [ -n "$REG_TOKEN" ]; then
    AUTH_HDR="Authorization: token ${REG_TOKEN}"
  fi
  TMP_JSON=$(mktemp)
  if [ -n "$AUTH_HDR" ]; then
    curl -fsSL -H "$AUTH_HDR" "$CHANNEL_URL" -o "$TMP_JSON" || true
  else
    curl -fsSL "$CHANNEL_URL" -o "$TMP_JSON" || true
  fi
  if [ -s "$TMP_JSON" ]; then
    BACKEND_IMG=$(python3 -c "import json; d=json.load(open('$TMP_JSON')); print((d.get('images') or {}).get('backend') or '')" 2>/dev/null || true)
    FRONTEND_IMG=$(python3 -c "import json; d=json.load(open('$TMP_JSON')); print((d.get('images') or {}).get('frontend') or '')" 2>/dev/null || true)
    if [ -n "$BACKEND_IMG" ]; then
      if grep -q '^BACKEND_IMAGE=' "$ENV_FILE"; then
        sed -i.bak "s|^BACKEND_IMAGE=.*|BACKEND_IMAGE=${BACKEND_IMG}|" "$ENV_FILE"
      else
        echo "BACKEND_IMAGE=${BACKEND_IMG}" >> "$ENV_FILE"
      fi
      echo "==> BACKEND_IMAGE=$BACKEND_IMG" | tee -a /tmp/pw-update.log
    fi
    if [ -n "$FRONTEND_IMG" ]; then
      if grep -q '^FRONTEND_IMAGE=' "$ENV_FILE"; then
        sed -i.bak "s|^FRONTEND_IMAGE=.*|FRONTEND_IMAGE=${FRONTEND_IMG}|" "$ENV_FILE"
      else
        echo "FRONTEND_IMAGE=${FRONTEND_IMG}" >> "$ENV_FILE"
      fi
      echo "==> FRONTEND_IMAGE=$FRONTEND_IMG" | tee -a /tmp/pw-update.log
    fi
    rm -f "$ENV_FILE.bak" 2>/dev/null || true
  else
    echo "WARN: не удалось скачать version.json — pull текущих тегов из .env" | tee -a /tmp/pw-update.log
  fi
  rm -f "$TMP_JSON"
fi

# Login в registry при наличии учётных данных
if [ -n "$REG_USER" ] && [ -n "$REG_TOKEN" ]; then
  write_job running "Вход в registry…" ""
  # хост из BACKEND_IMAGE
  # shellcheck disable=SC1091
  set -a
  . "./$ENV_FILE"
  set +a
  REG_HOST=$(printf '%s' "${BACKEND_IMAGE:-}" | cut -d/ -f1)
  if [ -n "$REG_HOST" ]; then
    echo "$REG_TOKEN" | $DOCKER login "$REG_HOST" -u "$REG_USER" --password-stdin 2>&1 | tee -a /tmp/pw-update.log || true
  fi
fi

export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-prorabot}"
write_job running "Скачивание образов…" ""
run_compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" pull 2>&1 | tee -a /tmp/pw-update.log

write_job running "Перезапуск контейнеров…" ""
run_compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" up -d 2>&1 | tee -a /tmp/pw-update.log

echo "==> done" | tee -a /tmp/pw-update.log
run_compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" ps 2>&1 | tee -a /tmp/pw-update.log

trap - EXIT
write_job success "Готово. Обновите страницу." "$(date -u +"%Y-%m-%dT%H:%M:%S")"
echo "==> success"
