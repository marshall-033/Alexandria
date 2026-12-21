"""Шифрование секретов поставщиков (пароли, cookie) через Fernet."""
import base64
import hashlib

from cryptography.fernet import Fernet

from app.core.config import settings


def _fernet() -> Fernet:
    # Ключ выводим из SECRET_KEY приложения: отдельный секрет хранить не нужно.
    digest = hashlib.sha256(("alexandria-secretbox:" + settings.secret_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(text: str) -> str:
    if not text:
        return ""
    return _fernet().encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    # "" при пустом вводе или любом сбое (битый токен, смена SECRET_KEY).
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except Exception:
        return ""
