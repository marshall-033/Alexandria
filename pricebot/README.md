# pricebot
Минимальный HTTP-сервис рендера веб-страниц в headless Chromium (Playwright).
## Окружение
- `PRICEBOT_TOKEN` — обязательный токен; если пуст, `/render` отвечает 503.
- Все эндпоинты кроме `GET /health` требуют заголовок `X-Pricebot-Token` (иначе 401).
## API
- `GET /health` -> `{"ok": true}` (без авторизации).
- `POST /render` (JSON): `url`, `cookies`, `wait_ms`, `wait_selector`, `timeout_ms`, `login`.
- Ответ: `status`, `final_url`, `html`, `cookies`; ошибка рендера — 502 с `detail`, плохой `url` — 400.
- Одновременно выполняется не более 2 рендеров; cookie, пароли и html не логируются.
