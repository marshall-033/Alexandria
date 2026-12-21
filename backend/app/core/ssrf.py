"""Защита от SSRF: запрет запросов к внутренним/метаданным адресам."""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse


_BLOCKED_HOSTS = {"localhost", "metadata.google.internal"}


def assert_public_http_url(url: str) -> None:
    """Разрешает только http(s) на публичные хосты (не loopback/private/link-local)."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Разрешены только http/https URL")
    host = (parsed.hostname or "").lower()
    if not host or host in _BLOCKED_HOSTS or host.endswith(".local"):
        raise ValueError("Запрещённый хост")
    # Блокируем прямые IP из частных диапазонов
    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
        ):
            raise ValueError("Запрещённый IP-адрес")
        return
    except ValueError as e:
        if "Запрещённый" in str(e):
            raise
        # hostname — резолвим ниже
        pass

    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as e:
        raise ValueError("Не удалось разрешить хост") from e
    for info in infos:
        ip_str = info[4][0]
        ip = ipaddress.ip_address(ip_str)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
        ):
            raise ValueError("Хост указывает на внутреннюю сеть")
