#!/bin/sh
# Автообновление Alexandria — запускается из helper-контейнера alexandria-self-update.
set -e

INSTALL_ROOT="${INSTALL_ROOT:-.}"
REF="${UPDATE_GIT_REF:-main}"
JOB_FILE="${INSTALL_ROOT}/.update_job.json"
STARTED_AT="${UPDATE_JOB_STARTED_AT:-}"
cd "$INSTALL_ROOT"

write_job() {
  status="$1"
  message="$2"
  finished="$3"
  # простой JSON без python (скрипт в busy/alpine/debian)
  now=$(date -u +"%Y-%m-%dT%H:%M:%S")
  started="${STARTED_AT:-$now}"
  fin_line="null"
  if [ -n "$finished" ]; then
    fin_line="\"$finished\""
  fi
  # экранируем кавычки в message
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
  "elapsed_hint_min": "5–15"
}
EOF
}

trap 'write_job failed "Ошибка обновления (скрипт прерван)" "$(date -u +"%Y-%m-%dT%H:%M:%S")"' EXIT

echo "==> Alexandria self-update in $INSTALL_ROOT (ref=$REF)" | tee /tmp/pw-update.log
write_job running "Скачивание обновления… Обычно 5–15 мин." ""

export PATH="/usr/local/bin:/usr/bin:/bin:${PATH:-}"
export DOCKER_CLI_PLUGIN_EXTRA_DIRS="/usr/local/lib/docker/cli-plugins"

if [ -x /usr/local/bin/docker ]; then
  DOCKER=/usr/local/bin/docker
else
  DOCKER=docker
fi

if ! $DOCKER info >/dev/null 2>&1; then
  echo "ERROR: нет доступа к Docker (нужен /var/run/docker.sock)" | tee -a /tmp/pw-update.log
  exit 1
fi

run_compose() {
  if $DOCKER compose version >/dev/null 2>&1; then
    $DOCKER compose "$@"
  elif command -v docker-compose >/dev/null 2>&1; then
    docker-compose "$@"
  else
    echo "ERROR: docker compose не найден" | tee -a /tmp/pw-update.log
    exit 1
  fi
}

echo "==> $($DOCKER compose version 2>&1)" | tee -a /tmp/pw-update.log

HOST_OWNER=""
if command -v stat >/dev/null 2>&1; then
  HOST_OWNER=$(stat -c '%u:%g' . 2>/dev/null || true)
fi

git config --global --add safe.directory "$INSTALL_ROOT" 2>/dev/null || true
git config --global --add safe.directory '*' 2>/dev/null || true
chmod -R u+w . 2>/dev/null || true

if [ -n "$UPDATE_GIT_TOKEN" ] && [ -n "$UPDATE_GIT_URL" ]; then
  case "$UPDATE_GIT_URL" in
    https://*)
      AUTH_URL=$(echo "$UPDATE_GIT_URL" | sed "s#https://#https://oauth2:${UPDATE_GIT_TOKEN}@#")
      ;;
    *)
      AUTH_URL="$UPDATE_GIT_URL"
      ;;
  esac
else
  AUTH_URL="$UPDATE_GIT_URL"
fi

ENV_BAK=$(mktemp -d)
[ -f deploy/.env ] && cp -f deploy/.env "$ENV_BAK/deploy.env" || true
[ -f deploy/deploy.env ] && cp -f deploy/deploy.env "$ENV_BAK/deploy.env.legacy" || true
[ -f deploy/client/.env ] && cp -f deploy/client/.env "$ENV_BAK/client.env" || true
[ -f deploy/client/.env.generated ] && cp -f deploy/client/.env.generated "$ENV_BAK/client.env.generated" || true

write_job running "Загрузка кода из репозитория…" ""

if [ ! -d .git ]; then
  if [ -z "$AUTH_URL" ]; then
    echo "ERROR: нет .git и не задан UPDATE_GIT_URL" | tee -a /tmp/pw-update.log
    exit 1
  fi
  echo "==> git init + fetch" | tee -a /tmp/pw-update.log
  rm -rf .git 2>/dev/null || true
  git init
  git checkout -B "$REF" 2>/dev/null || git checkout -b "$REF"
  git remote remove origin 2>/dev/null || true
  git remote add origin "$AUTH_URL"
  git fetch --depth 1 origin "$REF"
  git checkout -f -B "$REF" FETCH_HEAD
else
  echo "==> git fetch / reset" | tee -a /tmp/pw-update.log
  if [ -n "$AUTH_URL" ]; then
    git remote set-url origin "$AUTH_URL" 2>/dev/null || {
      git remote remove origin 2>/dev/null || true
      git remote add origin "$AUTH_URL"
    }
  fi
  git fetch --depth 1 origin "$REF"
  git checkout -f -B "$REF" "origin/$REF" 2>/dev/null || git reset --hard "origin/$REF"
fi

mkdir -p deploy deploy/client
[ -f "$ENV_BAK/deploy.env" ] && cp -f "$ENV_BAK/deploy.env" deploy/.env || true
[ -f "$ENV_BAK/deploy.env.legacy" ] && cp -f "$ENV_BAK/deploy.env.legacy" deploy/deploy.env || true
[ -f "$ENV_BAK/client.env" ] && cp -f "$ENV_BAK/client.env" deploy/client/.env || true
[ -f "$ENV_BAK/client.env.generated" ] && cp -f "$ENV_BAK/client.env.generated" deploy/client/.env.generated || true
rm -rf "$ENV_BAK"

chmod +x deploy/self-update.sh deploy/remote-up.sh 2>/dev/null || true

if [ -n "$HOST_OWNER" ] && [ "$HOST_OWNER" != "0:0" ]; then
  echo "==> chown $HOST_OWNER" | tee -a /tmp/pw-update.log
  chown -R "$HOST_OWNER" . 2>/dev/null || true
fi

export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-prorabot}"
export APP_PORT="${APP_PORT:-3080}"

if [ -f deploy/.env ]; then
  set -a
  # shellcheck disable=SC1091
  . "./deploy/.env"
  set +a
fi
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-prorabot}"

write_job running "Сборка и перезапуск контейнеров… Обычно 5–15 мин." ""

echo "==> docker compose up -d --build" | tee -a /tmp/pw-update.log
# Клиентская установка: compose из deploy/client; издатель — корневой compose + override
if [ -f deploy/client/.env ] && [ -f deploy/client/docker-compose.yml ]; then
  set -a
  # shellcheck disable=SC1091
  . "./deploy/client/.env"
  set +a
  export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-prorabot}"
  run_compose -f deploy/client/docker-compose.yml --env-file deploy/client/.env up -d --build 2>&1 | tee -a /tmp/pw-update.log
  run_compose -f deploy/client/docker-compose.yml --env-file deploy/client/.env ps 2>&1 | tee -a /tmp/pw-update.log
else
  run_compose -f docker-compose.yml -f deploy/docker-compose.override.yml up -d --build 2>&1 | tee -a /tmp/pw-update.log
  run_compose -f docker-compose.yml -f deploy/docker-compose.override.yml ps 2>&1 | tee -a /tmp/pw-update.log
fi

echo "==> done" | tee -a /tmp/pw-update.log

trap - EXIT
write_job success "Готово. Обновите страницу." "$(date -u +"%Y-%m-%dT%H:%M:%S")"
echo "==> success"
