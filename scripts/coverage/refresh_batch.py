#!/usr/bin/env python3
"""Би-месячное автообновление всех регионов (NAS, по расписанию DSM Task Scheduler).

В отличие от run_batch.py (разовая первая публикация всех регионов):
  - сам скачивает свежий PBF (rolling-URL Geofabrik) и находит свежую сборку *.pmtiles
    (у build.protomaps.com нет стабильного "latest", перебираем даты назад);
  - публикует новую версию региона ТОЛЬКО если содержимое реально изменилось
    (сравнение по file_sha256 из manifest.json с прошлым запуском, refresh_state.json);
  - номер версии берёт как (текущий latest_version в region-catalog/catalog.json) + 1.

Публикация идёт через GitHub Releases (см. publish_region.py) — нужен авторизованный
`gh` (GitHub CLI: gh auth login), без лицензий и своего сервера.

Запуск:
  python3 scripts/coverage/refresh_batch.py \
    --regions regions/final.json --work work \
    --repo owner/alexandria
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

GEOFABRIK_PBF_URL = "https://download.geofabrik.de/russia-latest.osm.pbf"
PROTOMAPS_BASE = "https://build.protomaps.com"


def log(path: Path, msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line)
    with path.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


CATALOG_PATH = Path(__file__).resolve().parents[2] / "region-catalog" / "catalog.json"


def catalog_latest_versions() -> dict:
    if not CATALOG_PATH.exists():
        return {}
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return {r["slug"]: r.get("latest_version") or 0 for r in catalog.get("regions", [])}


def fetch_pbf(dest: Path, log_path: Path) -> None:
    log(log_path, f"Скачивание свежего PBF: {GEOFABRIK_PBF_URL}")
    tmp = dest.with_suffix(".tmp")
    subprocess.run(["curl", "-fL", "--retry", "3", "-o", str(tmp), GEOFABRIK_PBF_URL], check=True)
    tmp.rename(dest)


def find_latest_pmtiles(log_path: Path, max_days_back: int = 30) -> str:
    """У build.protomaps.com нет /latest.json — перебираем даты назад, пока не найдём 200."""
    today = date.today()
    for i in range(max_days_back):
        d = today - timedelta(days=i)
        url = f"{PROTOMAPS_BASE}/{d.strftime('%Y%m%d')}.pmtiles"
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                if resp.status == 200:
                    log(log_path, f"Найдена сборка pmtiles: {url}")
                    return url
        except urllib.error.HTTPError as e:
            if e.code != 404:
                log(log_path, f"HEAD {url} -> {e.code}")
        except Exception as e:  # noqa: BLE001
            log(log_path, f"HEAD {url} -> {e}")
    raise SystemExit(f"Не удалось найти свежую сборку *.pmtiles на {PROTOMAPS_BASE} за последние {max_days_back} дней")


def load_state(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def save_state(path: Path, state: dict) -> None:
    path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--regions", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--repo", required=True, help="owner/name репозитория на GitHub")
    ap.add_argument("--source-tag", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--skip-pbf-fetch", action="store_true", help="использовать уже скачанный PBF (отладка)")
    ap.add_argument("--push", action="store_true", help="коммитить и пушить catalog.json после каждой публикации")
    a = ap.parse_args()

    work = Path(a.work)
    (work / "pbf" / "regions").mkdir(parents=True, exist_ok=True)
    (work / "out").mkdir(parents=True, exist_ok=True)
    (work / "packages").mkdir(parents=True, exist_ok=True)
    (work / "logs").mkdir(parents=True, exist_ok=True)

    run_tag = time.strftime("%Y%m%d-%H%M%S")
    log_path = work / "logs" / f"refresh-{run_tag}.log"
    state_path = work / "refresh_state.json"
    state = load_state(state_path)

    source_tag = a.source_tag or f"OSM/Geofabrik {date.today().isoformat()}"
    pbf_path = work / "pbf" / "russia-latest.osm.pbf"
    if not a.skip_pbf_fetch:
        fetch_pbf(pbf_path, log_path)
    pmtiles_source = find_latest_pmtiles(log_path)

    server_versions = catalog_latest_versions()

    regions = json.loads(Path(a.regions).read_text(encoding="utf-8"))
    if a.limit:
        regions = regions[: a.limit]

    scripts_dir = Path(__file__).parent
    total = len(regions)
    changed = unchanged = failed = 0

    for i, r in enumerate(regions, 1):
        slug = r["slug"]
        name = r["name"]
        region_pbf = work / "pbf" / "regions" / f"{slug}.osm.pbf"
        out_path = work / "out" / slug
        pkg_path = work / "packages" / f"{slug}.pwregion"

        try:
            bbox_str = ",".join(str(v) for v in r["bbox"])
            subprocess.run(
                ["osmium", "extract", "--bbox", bbox_str, "--strategy=smart", "--overwrite",
                 "-o", str(region_pbf), str(pbf_path)],
                check=True, capture_output=True, text=True,
            )

            if out_path.exists():
                shutil.rmtree(out_path)
            subprocess.run(
                [sys.executable, str(scripts_dir / "prepare_region.py"),
                 "--name", name, "--pbf", str(region_pbf),
                 "--pmtiles-source", pmtiles_source, "--out", str(out_path)],
                check=True, capture_output=True, text=True,
            )

            next_version = (server_versions.get(slug) or 0) + 1
            subprocess.run(
                [sys.executable, str(scripts_dir / "package_region.py"),
                 "--dir", str(out_path), "--slug", slug, "--package-version", str(next_version),
                 "--source", source_tag, "--admin1", name, "--out", str(pkg_path)],
                check=True, capture_output=True, text=True,
            )

            manifest = json.loads((out_path / "manifest.json").read_text(encoding="utf-8"))
            prev_hashes = state.get(slug, {}).get("file_sha256")
            if prev_hashes == manifest["file_sha256"]:
                unchanged += 1
                log(log_path, f"[{i}/{total}] {slug} — без изменений, публикация не нужна")
            else:
                publish_cmd = [
                    sys.executable, str(scripts_dir / "publish_region.py"),
                    "--repo", a.repo, "--package", str(pkg_path),
                    "--changelog", f"Автообновление {date.today().isoformat()}", "--publish",
                ]
                if a.push:
                    publish_cmd.append("--push")
                subprocess.run(publish_cmd, check=True, capture_output=True, text=True, env=os.environ)
                state[slug] = {
                    "file_sha256": manifest["file_sha256"],
                    "package_version": next_version,
                    "updated_at": run_tag,
                }
                save_state(state_path, state)
                changed += 1
                log(log_path, f"[{i}/{total}] {slug} — опубликована версия {next_version}")
        except subprocess.CalledProcessError as e:
            failed += 1
            log(log_path, f"[{i}/{total}] {slug} — ОШИБКА: {e.cmd}\nSTDOUT: {e.stdout}\nSTDERR: {e.stderr}")
        finally:
            region_pbf.unlink(missing_ok=True)
            if out_path.exists():
                shutil.rmtree(out_path, ignore_errors=True)
            pkg_path.unlink(missing_ok=True)

    log(log_path, f"=== готово: изменено {changed}, без изменений {unchanged}, ошибок {failed} из {total} ===")


if __name__ == "__main__":
    main()
