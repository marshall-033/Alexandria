#!/usr/bin/env python3
"""Публикует .pwregion как вложение GitHub Release и обновляет каталог регионов
в самом репозитории (region-catalog/catalog.json) — без своего сервера и лицензий.

Требует авторизованный `gh` (GitHub CLI): `gh auth login`.

Пример:
  python3 scripts/coverage/publish_region.py --repo owner/alexandria \
    --package deploy/region-pipeline/packages/stavropolsky-kray-v1.pwregion --publish --push
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import shutil
import subprocess
import tarfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CATALOG_PATH = REPO_ROOT / "region-catalog" / "catalog.json"


def _sha256(path: Path) -> tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def _load_catalog() -> dict:
    if CATALOG_PATH.exists():
        return json.loads(CATALOG_PATH.read_text("utf-8"))
    return {"regions": []}


def _save_catalog(catalog: dict) -> None:
    catalog["updated_at"] = datetime.datetime.utcnow().isoformat() + "Z"
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_PATH.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", "utf-8")


def _gh_release_upload(repo: str, tag: str, title: str, asset: Path) -> None:
    exists = subprocess.run(
        ["gh", "release", "view", tag, "--repo", repo], capture_output=True
    ).returncode == 0
    if not exists:
        subprocess.run(
            ["gh", "release", "create", tag, "--repo", repo, "--title", title,
             "--notes", f"Пакет региона {title}"],
            check=True,
        )
    subprocess.run(
        ["gh", "release", "upload", tag, str(asset), "--repo", repo, "--clobber"],
        check=True,
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="owner/name репозитория на GitHub")
    ap.add_argument("--package", required=True, help="путь к .pwregion")
    ap.add_argument("--changelog", default="")
    ap.add_argument("--publish", action="store_true", help="сделать регион видимым в каталоге")
    ap.add_argument("--push", action="store_true", help="закоммитить и запушить catalog.json")
    a = ap.parse_args()

    if not shutil.which("gh"):
        raise SystemExit("Нужен GitHub CLI (gh). Установи и выполни: gh auth login")

    package = Path(a.package)
    with tarfile.open(package, "r:gz") as tar:
        manifest = json.loads(tar.extractfile("manifest.json").read().decode())

    slug = manifest["slug"]
    version = int(manifest["package_version"])
    sha256, size = _sha256(package)

    catalog = _load_catalog()
    regions = catalog.setdefault("regions", [])
    row = next((r for r in regions if r["slug"] == slug), None)
    if row is None:
        next_id = max((r["id"] for r in regions), default=0) + 1
        row = {
            "id": next_id, "slug": slug, "name": manifest["name"],
            "country": manifest.get("country", "RU"),
            "admin1": manifest.get("admin1", manifest["name"]),
            "bbox": manifest["bbox"], "versions": [], "latest_version": 0,
            "published": False,
        }
        regions.append(row)
        print(f"Зарегистрирован регион «{slug}» (id={next_id})")

    if any(v["version"] == version for v in row["versions"]):
        raise SystemExit(f"Версия {version} для «{slug}» уже есть в каталоге")

    tag = f"region-{slug}-v{version}"
    asset_name = f"{slug}-v{version}.pwregion"
    uploaded = package
    if package.name != asset_name:
        uploaded = package.with_name(asset_name)
        shutil.copyfile(package, uploaded)

    _gh_release_upload(a.repo, tag, f"{manifest['name']} v{version}", uploaded)
    print(f"Загружено в релиз {tag}")

    url = f"https://github.com/{a.repo}/releases/download/{tag}/{asset_name}"
    now = datetime.datetime.utcnow().isoformat() + "Z"
    row["versions"].append({
        "version": version, "size_bytes": size, "sha256": sha256,
        "changelog": a.changelog, "published_at": now, "url": url,
    })
    row["latest_version"] = version
    row["size_bytes"] = size
    row["sha256"] = sha256
    row["bbox"] = manifest["bbox"]
    row["updated_at"] = now
    if a.publish:
        row["published"] = True

    _save_catalog(catalog)
    print(f"Каталог обновлён: {CATALOG_PATH.relative_to(REPO_ROOT)} (published={row['published']})")

    if a.push:
        subprocess.run(["git", "add", str(CATALOG_PATH)], cwd=REPO_ROOT, check=True)
        subprocess.run(
            ["git", "commit", "-m", f"region-catalog: {slug} v{version}"],
            cwd=REPO_ROOT, check=True,
        )
        subprocess.run(["git", "push"], cwd=REPO_ROOT, check=True)
    else:
        print("Не забудь закоммитить и запушить region-catalog/catalog.json (или добавь --push)")


if __name__ == "__main__":
    main()
