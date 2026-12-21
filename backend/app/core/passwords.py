"""Правила сложности паролей Alexandria.

Хранение: только salted bcrypt (см. hash_password / verify_password в auth.py).
Здесь — политика ввода; хеширование и соль — отдельно, никогда plaintext в БД.
"""
import re

_SPECIAL = re.compile(r"[!@#$%^&*()_+\-=\[\]{};':\"\\|,.<>/?`~]")

# Частые пароли / словарные (credential stuffing)
_COMMON = {
    "password",
    "password1",
    "password!",
    "Password1",
    "Password!",
    "Password1!",
    "12345678",
    "123456789",
    "qwerty123",
    "Qwerty123",
    "Qwerty1!",
    "admin123",
    "Admin123",
    "Admin123!",
    "manager123",
    "employee123",
    "letmein1",
    "welcome1",
    "changeme",
    "ChangeMe1!",
}


def validate_password(password: str) -> None:
    """≥8 символов, заглавная, цифра, спецсимвол; не из списка частых."""
    if not password or len(password) < 8:
        raise ValueError("Пароль должен быть не короче 8 символов")
    if not any(c.isupper() for c in password):
        raise ValueError("Пароль должен содержать хотя бы одну заглавную букву")
    if not any(c.isdigit() for c in password):
        raise ValueError("Пароль должен содержать хотя бы одну цифру")
    if not _SPECIAL.search(password):
        raise ValueError("Пароль должен содержать хотя бы один спецсимвол (!@#$%…)")
    if password in _COMMON or password.lower() in {c.lower() for c in _COMMON}:
        raise ValueError("Пароль слишком простой — выберите другой")


def password_policy_hint() -> str:
    return "Не менее 8 символов: заглавная буква, цифра и спецсимвол"
