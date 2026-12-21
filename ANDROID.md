# Alexandria — Android-приложение

Приложение не привязано к одному NAS: при первом запуске вводится **адрес сервера**, затем вход **логин/пароль** или **QR-код**. Данные идут на ваш backend. Изменения уходят на сервер сразу (REST), списки и карточка объекта обновляются по **WebSocket** в реальном времени.

## Что есть в коде

1. Экран **«Адрес сервера»** (`/server`) — проверка `/api/health`, сохранение URL.
2. Вход: вкладки **Пароль** / **QR-код** (сканер камеры в APK + вставка токена).
3. После QR — задание пароля через `set-password` (без «текущего» пароля).
4. WebSocket `/api/ws` — синхронизация списков и объекта между телефоном и компьютером.
5. **Обновление APK** с того же канала, что и Docker (`version.json` → блок `android`): диалог «Установить» в цветах портала.
6. На портале: **Настройки → Скачать приложение для Android** — QR на `/api/android/apk` (скачивание сразу).

## Сборка APK (Mac/Windows с Android Studio / SDK)

Нужен **JDK 21** (Capacitor 7).

```bash
cd frontend
npm install
npm run build
npx cap sync android
cd android && ./gradlew assembleDebug
```

APK: `frontend/android/app/build/outputs/apk/debug/app-debug.apk`

Версия приложения: **2.1.5** (`versionName` / `versionCode` 215).

## Публикация обновления Android

1. Поднимите `versionName` / `versionCode` в `frontend/android/app/build.gradle` и блок `android` в `version.json`.
2. Соберите APK и приложите его к релизу на GitHub под именем `Alexandria.apk`.

```json
"android": {
  "version": "2.1.5",
  "versionCode": 215,
  "apk_url": "https://github.com/marshall-033/alexandria/releases/latest/download/Alexandria.apk",
  "changelog": ["2.1.5: …"]
}
```

Сервер сам подтягивает APK из канала обновлений и отдаёт его телефонам по `/api/android/apk`.

## Использование на телефоне

1. На компьютере: **Настройки → Скачать приложение для Android** → QR.
2. Камера телефона → скачивание APK → установить.
3. Адрес сервера, например: `http://192.168.1.10:3080`.
4. Логин/пароль **или** QR сотрудника → задать пароль.
5. При новой версии APK в канале — диалог обновления → **Установить**.

## Realtime

Правка на телефоне (объект, клиент, задача, чат) → сервер шлёт событие → на компьютере данные подтягиваются без ручного F5.

## Сеть

- `http://192.168.x.x:3080` — локальная сеть; в APK включён cleartext HTTP.
- Из интернета нужен HTTPS (прокси / VPN).
