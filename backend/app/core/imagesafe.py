"""Проверка загружаемых изображений (magic bytes + перекодирование)."""
from __future__ import annotations

import io
from pathlib import Path

from fastapi import HTTPException

# Pillow optional at import — fail clearly if missing
try:
    from PIL import Image, ImageOps, UnidentifiedImageError
except ImportError:  # pragma: no cover
    Image = None  # type: ignore
    UnidentifiedImageError = Exception  # type: ignore

_ALLOWED_FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}


def save_safe_image(raw: bytes, dest: Path, max_bytes: int = 15 * 1024 * 1024, max_side: int | None = None) -> str:
    """
    Проверяет, что байты — реальное изображение, пересохраняет без EXIF.
    Возвращает расширение файла (.jpg/.png/…).
    """
    if len(raw) > max_bytes:
        raise HTTPException(400, "Файл слишком большой (макс. 15 МБ)")
    if Image is None:
        raise HTTPException(500, "Сервер без поддержки изображений (Pillow)")
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError) as e:
        raise HTTPException(400, "Файл не является изображением") from e

    fmt = (img.format or "").upper()
    if fmt not in _ALLOWED_FORMATS:
        raise HTTPException(400, "Допустимы только jpg, png, webp, gif")

    # Убираем потенциальный вредоносный payload: только пиксели
    if img.mode not in ("RGB", "RGBA", "L", "P"):
        img = img.convert("RGBA" if "A" in img.getbands() else "RGB")

    # фото с телефона: поворот хранится в EXIF — применяем его до того, как EXIF будет отброшен
    if fmt in ("JPEG", "WEBP"):
        try:
            img = ImageOps.exif_transpose(img)
        except Exception:
            pass
    if max_side and max(img.size) > max_side and fmt != "GIF":
        img.thumbnail((max_side, max_side), Image.LANCZOS)

    ext = _ALLOWED_FORMATS[fmt]
    dest.parent.mkdir(parents=True, exist_ok=True)
    save_kw: dict = {}
    if fmt == "JPEG":
        if img.mode == "RGBA":
            img = img.convert("RGB")
        save_kw["quality"] = 88 if max_side else 90
        save_kw["optimize"] = True
    img.save(dest, format=fmt, **save_kw)
    return ext
