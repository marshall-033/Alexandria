from __future__ import annotations

APP_VERSION = "1.0.0"
APP_NAME = "Alexandria"

# История с открытого релиза 1.0.0 (версии 2.x–3.x закрытой сборки не публикуются).
CHANGELOG = [
    "1.0.0: первый открытый релиз Alexandria — объекты электромонтажа и слаботочки, план с трассами и коробками, автосмета, рабочая документация по ГОСТ (ЭОМ и СС: PDF + DXF с листами на вкладках), шкафы и серверные, каталог с поставщиками и автообновлением цен, роли и регулярная смена пароля, руководство пользователя",
]


def _version_parts(v: str) -> list[int]:
    out: list[int] = []
    for p in str(v).split("."):
        try:
            out.append(int("".join(ch for ch in p if ch.isdigit()) or "0"))
        except ValueError:
            out.append(0)
    return out


def changelog_since(current: str, changelog: list[str] | None = None) -> list[str]:
    """Строки changelog с версией строго новее current (без служебных заметок)."""
    cur = _version_parts(current)
    out: list[str] = []
    for line in changelog or CHANGELOG:
        head = line.split(":", 1)[0].strip()
        if not head or not head[0].isdigit():
            continue
        if _version_parts(head) > cur:
            out.append(line)
    return out


ANDROID_VERSION = "2.1.17"
ANDROID_VERSION_CODE = 227
ANDROID_CHANGELOG = [
    "2.1.17: мобильный UI — карточки списков, объект с редактируемыми полями, чаты/профиль/настройки",
]
ANDROID_APK_URL = (
    "https://github.com/marshall-033/alexandria/releases/latest/download/Alexandria.apk"
)


def local_android_manifest() -> dict:
    return {
        "version": ANDROID_VERSION,
        "versionCode": ANDROID_VERSION_CODE,
        "apk_url": ANDROID_APK_URL,
        "changelog": ANDROID_CHANGELOG[:1],
    }


def local_manifest() -> dict:
    return {
        "name": APP_NAME,
        "version": APP_VERSION,
        "released_at": "2026-12-21",
        # В канал обновлений — только актуальный пункт, не вся история.
        "changelog": [CHANGELOG[0]] if CHANGELOG else [],
        "changelog_full": CHANGELOG,
        "min_version": "1.0.0",
        "images": {
            "backend": "ghcr.io/marshall-033/alexandria-backend:" + APP_VERSION,
            "frontend": "ghcr.io/marshall-033/alexandria-frontend:" + APP_VERSION,
        },
        "android": local_android_manifest(),
        "install": {
            "method": "docker-images",
            "notes": "Клиент: папка deploy/client → bash up.sh. Образы публикует GitHub Actions",
        },
    }
