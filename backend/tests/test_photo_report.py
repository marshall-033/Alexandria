"""Состояние точки фотоотчёта вычисляется из фото и решения менеджера."""
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

from app.services.photo_report import _state

T0 = datetime(2026, 12, 20, 12, 0)


def photo(minutes: int):
    return NS(uploaded_at=T0 + timedelta(minutes=minutes))


def mark(status: str, minutes: int = 0):
    return NS(status=status, updated_at=T0 + timedelta(minutes=minutes))


def test_no_photos():
    assert _state([], None) == "none"


def test_pending_and_ok():
    assert _state([photo(1)], None) == "pending"
    assert _state([photo(1)], mark("ok", 5)) == "ok"


def test_rework_until_new_photo():
    assert _state([photo(1)], mark("rework", 5)) == "rework"
    assert _state([photo(1), photo(9)], mark("rework", 5)) == "fixed"


def test_rework_without_photos_stays_rework():
    assert _state([], mark("rework", 5)) == "rework"
