"""Клиент каталога регионов (карт) — читает прямо из GitHub, без своего сервера.

Каталог — JSON-файл в самом репозитории Alexandria (region-catalog/catalog.json),
отдаётся через raw.githubusercontent.com (публичный CDN GitHub, без ключей и лимитов
по IP на уровне обычного использования). Сами файлы регионов (.pwregion) лежат как
вложения GitHub Releases того же репозитория и скачиваются прямой ссылкой с
поддержкой Range (резюмируемая докачка).
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from app.core.config import settings

_CACHE_TTL = 300  # сек — каталог меняется редко, не дёргаем GitHub на каждый чих
_cache: dict[str, Any] = {"at": 0.0, "regions": []}


def _catalog_url() -> str:
    url = (settings.maps_catalog_url or "").strip()
    if not url:
        raise RuntimeError("MAPS_CATALOG_URL не задан")
    return url


def _fetch_catalog(force: bool = False) -> list[dict]:
    if not force and _cache["regions"] and (time.time() - _cache["at"]) < _CACHE_TTL:
        return _cache["regions"]
    req = urllib.request.Request(_catalog_url(), headers={"User-Agent": "Alexandria-Maps/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Каталог регионов недоступен: HTTP {e.code}") from e
    regions = data.get("regions", []) if isinstance(data, dict) else data
    _cache["regions"] = regions
    _cache["at"] = time.time()
    return regions


def _region_summary(r: dict) -> dict:
    return {
        "id": r["id"],
        "slug": r["slug"],
        "name": r["name"],
        "country": r.get("country", "RU"),
        "admin1": r.get("admin1"),
        "bbox": r["bbox"],
        "size_bytes": r.get("size_bytes"),
        "latest_version": r.get("latest_version", 0),
        "updated_at": r.get("updated_at"),
    }


def catalog_all() -> list[dict]:
    """Все записи каталога без склейки дублей — для проверки обновлений по id."""
    return [_region_summary(r) for r in _fetch_catalog()]


def catalog_list(q: str = "") -> list[dict]:
    regions = _fetch_catalog()
    needle = q.strip().lower()
    if needle:
        regions = [
            r for r in regions
            if needle in r.get("name", "").lower() or needle in (r.get("admin1") or "").lower()
        ]
    return [_region_summary(r) for r in sorted(_dedupe(regions), key=lambda r: r.get("name", ""))]


def _dedupe(regions: list[dict]) -> list[dict]:
    """Один регион — одна строка в списке выбора.

    Если в каталоге по ошибке опубликован один и тот же субъект дважды (разные id/slug),
    показываем запись с меньшим id — на неё ссылаются уже импортированные установки.
    catalog_get() по-прежнему отдаёт любую запись по id.
    """
    best: dict[tuple[str, str], dict] = {}
    for r in regions:
        key = ((r.get("country") or "RU").upper(), " ".join((r.get("name") or "").lower().split()))
        cur = best.get(key)
        if cur is None or r["id"] < cur["id"]:
            best[key] = r
    return list(best.values())


def catalog_get(region_id: int) -> dict:
    regions = _fetch_catalog()
    row = next((r for r in regions if r["id"] == region_id), None)
    if not row:
        raise RuntimeError("Регион не найден")
    out = _region_summary(row)
    out["versions"] = row.get("versions", [])
    return out


def _version_entry(row: dict, version: int | None) -> dict:
    versions = row.get("versions", [])
    if not versions:
        raise RuntimeError("У региона нет загруженных версий")
    want = version if version is not None else row.get("latest_version")
    entry = next((v for v in versions if v["version"] == want), None)
    if not entry:
        raise RuntimeError("Версия пакета не найдена")
    return entry


def catalog_download(
    region_id: int,
    dest_path: str,
    *,
    version: int | None = None,
    progress: Any = None,
) -> Path:
    """Качает .pwregion во временный `.part`-файл с резюмируемой загрузкой (Range) и
    переименовывает в dest_path только после полной успешной закачки."""
    regions = _fetch_catalog()
    row = next((r for r in regions if r["id"] == region_id), None)
    if not row:
        raise RuntimeError("Регион не найден")
    entry = _version_entry(row, version)
    url = entry["url"]

    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    resume_from = tmp.stat().st_size if tmp.exists() else 0

    headers = {"User-Agent": "Alexandria-Maps/1.0"}
    if resume_from:
        headers["Range"] = f"bytes={resume_from}-"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            partial = resume_from and resp.status == 206
            mode = "ab" if partial else "wb"
            start_at = resume_from if partial else 0
            total_header = resp.headers.get("Content-Length")
            total_bytes = (int(total_header) + start_at) if total_header else None
            with tmp.open(mode) as out:
                downloaded = start_at
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
                    downloaded += len(chunk)
                    if progress:
                        progress(downloaded, total_bytes)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Не удалось скачать пакет региона: HTTP {e.code}") from e
    tmp.replace(dest)
    return dest
