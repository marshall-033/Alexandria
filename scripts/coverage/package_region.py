#!/usr/bin/env python3
"""Упаковывает папку, собранную prepare_region.py, в архив .pwregion (tar.gz) с manifest.json.

Пример:
  python3 scripts/coverage/package_region.py --dir ./stavropol --slug stavropol \
    --catalog-region-id 12 --package-version 1 --min-app-version 2.4.0 \
    --source "OSM/Geofabrik 2026-10-20" --out ./packages/stavropol-v1.pwregion
"""
import argparse
import hashlib
import json
import tarfile
from pathlib import Path

REQUIRED_FILES = ["region.json", "cities.json", "houses.ndjson", "boundary.geojson"]
OPTIONAL_FILES = ["tiles.pmtiles"]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="папка вывода prepare_region.py")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--catalog-region-id", type=int, default=None)
    ap.add_argument("--package-version", type=int, required=True)
    ap.add_argument("--min-app-version", default="2.4.0")
    ap.add_argument("--source", default="OSM/Geofabrik")
    ap.add_argument("--license-tag", default="ODbL")
    ap.add_argument("--country", default="RU")
    ap.add_argument("--admin1", default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    src = Path(a.dir)
    region = json.loads((src / "region.json").read_text(encoding="utf-8"))

    files = [f for f in REQUIRED_FILES if (src / f).exists()]
    missing = [f for f in REQUIRED_FILES if f not in files]
    if missing:
        raise SystemExit(f"Не хватает файлов в {src}: {missing}")
    for f in OPTIONAL_FILES:
        if (src / f).exists():
            files.append(f)

    file_sha256 = {f: sha256_file(src / f) for f in files}
    size_bytes = sum((src / f).stat().st_size for f in files)

    manifest = {
        "schema_version": 1,
        "catalog_region_id": a.catalog_region_id,
        "slug": a.slug,
        "name": region["name"],
        "country": a.country,
        "admin1": a.admin1 or region["name"],
        "bbox": region["bbox"],
        "package_version": a.package_version,
        "file_sha256": file_sha256,
        "size_bytes": size_bytes,
        "min_app_version": a.min_app_version,
        "source": a.source,
        "license": a.license_tag,
    }
    manifest_path = src / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out, "w:gz") as tar:
        tar.add(manifest_path, arcname="manifest.json")
        for f in files:
            tar.add(src / f, arcname=f)

    archive_sha = sha256_file(out)
    print(f"{a.slug} v{a.package_version}: {out} ({out.stat().st_size} bytes, sha256={archive_sha})")


if __name__ == "__main__":
    main()
