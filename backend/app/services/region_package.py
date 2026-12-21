"""Формат пакета региона каталога (.pwregion): tar.gz вокруг вывода
scripts/coverage/prepare_region.py (region.json, cities.json, houses.ndjson,
tiles.pmtiles, опционально boundary.geojson) + manifest.json.

manifest.json:
{
  "schema_version": 1, "catalog_region_id": 42, "slug": "stavropol",
  "name": "Ставропольский край", "country": "RU", "admin1": "Ставропольский край",
  "bbox": [w, s, e, n], "package_version": 3,
  "sha256": "...", "file_sha256": {"tiles.pmtiles": "...", ...},
  "size_bytes": 1234567890, "min_app_version": "2.4.0",
  "source": "OSM/Geofabrik 2026-10-xx", "license": "ODbL"
}

Один пакет = один субъект РФ (или аналогичная единица) — без мегабандлов на всю страну.
"""
import hashlib
import json
import tarfile
from pathlib import Path

MANIFEST_SCHEMA_VERSION = 1
MANIFEST_NAME = "manifest.json"
REQUIRED_FILES = ("region.json", "cities.json", "houses.ndjson", "tiles.pmtiles")
OPTIONAL_FILES = ("boundary.geojson",)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(
    region_dir: str | Path,
    *,
    catalog_region_id: int,
    slug: str,
    name: str,
    bbox: list[float],
    package_version: int,
    country: str = "RU",
    admin1: str = "",
    min_app_version: str = "",
    source: str = "",
    license: str = "ODbL",
) -> dict:
    """Считает контрольные суммы файлов пакета и собирает manifest.json (без sha256 всего архива — его считает упаковщик уже после tar.gz)."""
    d = Path(region_dir)
    missing = [f for f in REQUIRED_FILES if not (d / f).exists()]
    if missing:
        raise ValueError(f"В пакете региона нет обязательных файлов: {', '.join(missing)}")
    file_sha256 = {}
    size_bytes = 0
    for f in (*REQUIRED_FILES, *OPTIONAL_FILES):
        p = d / f
        if not p.exists():
            continue
        file_sha256[f] = _sha256_file(p)
        size_bytes += p.stat().st_size
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "catalog_region_id": catalog_region_id,
        "slug": slug,
        "name": name,
        "country": country,
        "admin1": admin1 or name,
        "bbox": list(bbox),
        "package_version": package_version,
        "file_sha256": file_sha256,
        "size_bytes": size_bytes,
        "min_app_version": min_app_version,
        "source": source,
        "license": license,
    }


def pack_region(region_dir: str | Path, manifest: dict, archive_path: str | Path) -> str:
    """Пишет manifest.json в папку региона и упаковывает всё в tar.gz. Возвращает sha256 архива."""
    d = Path(region_dir)
    (d / MANIFEST_NAME).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    out = Path(archive_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out, "w:gz") as tar:
        for f in (MANIFEST_NAME, *REQUIRED_FILES, *OPTIONAL_FILES):
            p = d / f
            if p.exists():
                tar.add(p, arcname=f)
    return _sha256_file(out)


def read_manifest(archive_path: str | Path) -> dict:
    with tarfile.open(archive_path, "r:gz") as tar:
        member = tar.getmember(MANIFEST_NAME)
        fh = tar.extractfile(member)
        if fh is None:
            raise ValueError("Повреждённый пакет: нет manifest.json")
        return json.loads(fh.read().decode("utf-8"))


def verify_archive_sha256(archive_path: str | Path, expected_sha256: str) -> bool:
    return _sha256_file(Path(archive_path)) == expected_sha256


def _safe_extract(tar: tarfile.TarFile, dest: Path) -> None:
    """Защита от path traversal (../, абсолютные пути) при распаковке архива извне."""
    dest = dest.resolve()
    for member in tar.getmembers():
        target = (dest / member.name).resolve()
        if not str(target).startswith(str(dest) + "/") and target != dest:
            raise ValueError(f"Небезопасный путь в архиве: {member.name}")
    tar.extractall(dest)


def extract_package(archive_path: str | Path, dest_dir: str | Path) -> dict:
    """Распаковывает .pwregion и возвращает manifest.json. Проверяет sha256 каждого файла из манифеста."""
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive_path, "r:gz") as tar:
        _safe_extract(tar, dest)
    manifest_path = dest / MANIFEST_NAME
    if not manifest_path.exists():
        raise ValueError("Повреждённый пакет: нет manifest.json")
    manifest = json.loads(manifest_path.read_text("utf-8"))
    for fname, expected in (manifest.get("file_sha256") or {}).items():
        fpath = dest / fname
        if not fpath.exists():
            raise ValueError(f"В пакете не хватает файла: {fname}")
        if _sha256_file(fpath) != expected:
            raise ValueError(f"Контрольная сумма не совпадает: {fname}")
    return manifest
