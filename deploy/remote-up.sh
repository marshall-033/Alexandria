#!/bin/sh
# Запускается НА Synology после копирования файлов

set -e

cd "$(dirname "$0")/.."

# Все переменные окружения стека — сначала дефолтим и экспортируем их ЦЕЛИКОМ,
# до выбора docker-биномки. Это важно: ниже они запекаются буквальными значениями
# в sudo-wrapper (см. комментарий там), поэтому на момент генерации wrapper'а
# у каждой уже должно быть финальное значение, а не пустая строка.
export APP_PORT="${APP_PORT:-3080}"
export SECRET_KEY="${SECRET_KEY:-change-me-in-production}"
export REQUIRE_SECURE_SECRET="${REQUIRE_SECURE_SECRET:-true}"
export MAPS_CATALOG_URL="${MAPS_CATALOG_URL:-}"
export UPDATE_CHANNEL_URL="${UPDATE_CHANNEL_URL:-https://raw.githubusercontent.com/marshall-033/alexandria/main/version.json}"
export UPDATE_GIT_URL="${UPDATE_GIT_URL:-https://github.com/marshall-033/alexandria.git}"
export UPDATE_GIT_TOKEN="${UPDATE_GIT_TOKEN:-}"
export UPDATE_GIT_REF="${UPDATE_GIT_REF:-main}"
export ENABLE_SELF_UPDATE="${ENABLE_SELF_UPDATE:-false}"
export INSTALL_HOST_PATH="${INSTALL_HOST_PATH:-$PWD}"
# Имя стека: alexandria (раньше prorabot); другие стеки (alexandria-dev и т.п.) передают своё
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-alexandria}"
# Полный сброс БД/томов перед запуском — только для технического стека (alexandria-dev),
# каждая новая выкладка туда должна имитировать установку с нуля (лицензия + мастер заново)
export WIPE_ON_DEPLOY="${WIPE_ON_DEPLOY:-false}"

# Synology: docker может быть здесь; у admin-пользователей без доступа к sock — через sudo
if [ -x /usr/local/bin/docker ]; then
  DOCKER_BIN=/usr/local/bin/docker
else
  DOCKER_BIN=docker
fi

if "$DOCKER_BIN" info >/dev/null 2>&1; then
  DOCKER="$DOCKER_BIN"
elif [ -n "${SUDO_PASS:-}" ]; then
  # /tmp на Synology часто noexec — wrapper в каталоге проекта.
  # sudo по умолчанию сбрасывает окружение (env_reset) — APP_PORT/COMPOSE_PROJECT_NAME
  # до docker compose иначе не доходят. Поэтому запекаем текущие (уже дефолтнутые выше)
  # значения в сам wrapper через `env VAR=значение`, а не полагаемся на наследование через sudo.
  WRAP="$(pwd)/deploy/.docker-sudo-wrap"
  cat > "$WRAP" <<EOF
#!/bin/sh
echo "\$SUDO_PASS" | sudo -S -p '' /usr/bin/env \\
  APP_PORT='${APP_PORT}' \\
  COMPOSE_PROJECT_NAME='${COMPOSE_PROJECT_NAME}' \\
  SECRET_KEY='${SECRET_KEY}' \\
  REQUIRE_SECURE_SECRET='${REQUIRE_SECURE_SECRET}' \\
  MAPS_CATALOG_URL='${MAPS_CATALOG_URL}' \\
  UPDATE_CHANNEL_URL='${UPDATE_CHANNEL_URL}' \\
  UPDATE_GIT_URL='${UPDATE_GIT_URL}' \\
  UPDATE_GIT_TOKEN='${UPDATE_GIT_TOKEN}' \\
  UPDATE_GIT_REF='${UPDATE_GIT_REF}' \\
  ENABLE_SELF_UPDATE='${ENABLE_SELF_UPDATE}' \\
  INSTALL_HOST_PATH='${INSTALL_HOST_PATH}' \\
  /usr/local/bin/docker "\$@"
EOF
  chmod +x "$WRAP"
  DOCKER="$WRAP"
  trap 'rm -f "$WRAP"' EXIT
  echo "==> Docker через sudo (нет прямого доступа к docker.sock)"
else
  DOCKER="$DOCKER_BIN"
fi

echo "==> Docker: $($DOCKER --version)"
echo "==> Порт приложения: ${APP_PORT}"
echo "==> Проект: ${COMPOSE_PROJECT_NAME}"
echo "==> Каталог регионов: ${MAPS_CATALOG_URL:-(не задан)}"
echo "==> Self-update: ${ENABLE_SELF_UPDATE}"
echo "==> Сборка и запуск (это может занять 5–15 мин на NAS)..."

if $DOCKER compose version >/dev/null 2>&1; then
  COMPOSE="$DOCKER compose"
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE=docker-compose
else
  echo "Ошибка: docker compose не найден. Установи Container Manager в DSM."
  exit 1
fi

if [ "$WIPE_ON_DEPLOY" = "true" ]; then
  echo "==> Полный сброс стека ${COMPOSE_PROJECT_NAME}: удаляю контейнеры и тома (БД/загрузки)"
  $COMPOSE -f docker-compose.yml -f deploy/docker-compose.override.yml down -v --remove-orphans || true
fi

OLD_PROJECT=prorabot

# Разовый переезд со стека prorabot: тома копируются, старые остаются как резервная копия.
# Строго только для канонического стека alexandria — новые стеки (alexandria-dev и т.п.)
# не должны неожиданно унаследовать древние данные prorabot.
if [ "$COMPOSE_PROJECT_NAME" = "alexandria" ] && $DOCKER volume inspect "${OLD_PROJECT}_postgres_data" >/dev/null 2>&1 \
   && ! $DOCKER volume inspect "${COMPOSE_PROJECT_NAME}_postgres_data" >/dev/null 2>&1; then
  echo "==> Переезд стека ${OLD_PROJECT} → ${COMPOSE_PROJECT_NAME}: останавливаю старые контейнеры"
  for name in ${OLD_PROJECT}-frontend-1 ${OLD_PROJECT}-backend-1 ${OLD_PROJECT}-postgres-1; do
    $DOCKER stop "$name" >/dev/null 2>&1 || true
  done
  for vol in postgres_data uploads_data; do
    if $DOCKER volume inspect "${OLD_PROJECT}_${vol}" >/dev/null 2>&1; then
      echo "==> Копирую том ${OLD_PROJECT}_${vol} → ${COMPOSE_PROJECT_NAME}_${vol}"
      $DOCKER volume create --label com.docker.compose.project="$COMPOSE_PROJECT_NAME" \
        --label com.docker.compose.volume="$vol" "${COMPOSE_PROJECT_NAME}_${vol}" >/dev/null
      $DOCKER run --rm -v "${OLD_PROJECT}_${vol}:/from:ro" -v "${COMPOSE_PROJECT_NAME}_${vol}:/to" \
        alpine:3.20 sh -c 'cp -a /from/. /to/'
    fi
  done
  for name in ${OLD_PROJECT}-frontend-1 ${OLD_PROJECT}-backend-1 ${OLD_PROJECT}-postgres-1; do
    $DOCKER rm "$name" >/dev/null 2>&1 || true
  done
fi

# Освободить APP_PORT: старый стек мог называться иначе
for c in $($DOCKER ps -q --filter "publish=${APP_PORT}" 2>/dev/null); do
  name=$($DOCKER inspect -f '{{.Name}}' "$c" 2>/dev/null | sed 's#^/##')
  case "$name" in
    "${COMPOSE_PROJECT_NAME}"-*) ;;
    *)
      echo "==> Порт ${APP_PORT} занят контейнером $name — останавливаю..."
      $DOCKER stop "$c" >/dev/null 2>&1 || true
      $DOCKER rm "$c" >/dev/null 2>&1 || true
      ;;
  esac
done
# Старые контейнеры проекта pro-rabot (если ещё висят без порта)
for name in pro-rabot-frontend-1 pro-rabot-backend-1 pro-rabot-postgres-1; do
  $DOCKER stop "$name" >/dev/null 2>&1 || true
  $DOCKER rm "$name" >/dev/null 2>&1 || true
done

$COMPOSE -f docker-compose.yml -f deploy/docker-compose.override.yml up -d --build

echo ""
echo "============================================"
echo "  ${COMPOSE_PROJECT_NAME} запущен!"
echo "  http://$(hostname -I 2>/dev/null | awk '{print $1}'):${APP_PORT}"
echo "  или http://<IP-NAS>:${APP_PORT}"
echo "============================================"
$COMPOSE ps
