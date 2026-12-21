#!/usr/bin/env python3
"""Прогоняет весь пайплайн (extract -> prepare -> package -> publish) по всем
регионам из final.json, последовательно (экономя память — по одному региону за раз).

Пишет прогресс в done.log / errors.log, чтобы можно было прервать и продолжить.

Публикация — через GitHub Releases (см. publish_region.py), нужен авторизованный `gh`.

Запуск:
  python3 scripts/coverage/run_batch.py \
    --regions deploy/region-pipeline/regions/final.json \
    --pbf deploy/region-pipeline/pbf/russia-latest.osm.pbf \
    --pmtiles-source https://build.protomaps.com/20261021.pmtiles \
    --work deploy/region-pipeline \
    --repo owner/alexandria
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


def log(path: Path, msg: str) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(msg + "\n")


def done_set(path: Path) -> set:
    if not path.exists():
        return set()
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--regions", required=True)
    ap.add_argument("--pbf", required=True)
    ap.add_argument("--pmtiles-source", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--repo", required=True, help="owner/name репозитория на GitHub")
    ap.add_argument("--source-tag", default="OSM/Geofabrik 2026-10-20")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--push", action="store_true", help="коммитить и пушить catalog.json после каждой публикации")
    a = ap.parse_args()

    work = Path(a.work)
    done_path = work / "done.log"
    errors_path = work / "errors.log"
    progress_path = work / "progress.log"

    regions = json.loads(Path(a.regions).read_text(encoding="utf-8"))
    if a.limit:
        regions = regions[: a.limit]
    done = done_set(done_path)

    pbf_regions_dir = work / "pbf" / "regions"
    out_dir = work / "out"
    pkg_dir = work / "packages"
    for d in (pbf_regions_dir, out_dir, pkg_dir):
        d.mkdir(parents=True, exist_ok=True)

    scripts_dir = Path(__file__).parent
    total = len(regions)

    for i, r in enumerate(regions, 1):
        slug = r["slug"]
        name = r["name"]
        if slug in done:
            continue

        t0 = time.time()
        log(progress_path, f"[{i}/{total}] {slug} ({name}) — start")

        region_pbf = pbf_regions_dir / f"{slug}.osm.pbf"
        out_path = out_dir / slug
        pkg_path = pkg_dir / f"{slug}-v1.pwregion"

        try:
            bbox_str = ",".join(str(v) for v in r["bbox"])
            subprocess.run(
                ["osmium", "extract", "--bbox", bbox_str, "--strategy=smart", "--overwrite",
                 "-o", str(region_pbf), a.pbf],
                check=True, capture_output=True, text=True,
            )

            if out_path.exists():
                shutil.rmtree(out_path)
            subprocess.run(
                [sys.executable, str(scripts_dir / "prepare_region.py"),
                 "--name", name, "--pbf", str(region_pbf),
                 "--pmtiles-source", a.pmtiles_source, "--out", str(out_path)],
                check=True, capture_output=True, text=True,
            )

            subprocess.run(
                [sys.executable, str(scripts_dir / "package_region.py"),
                 "--dir", str(out_path), "--slug", slug, "--package-version", "1",
                 "--source", a.source_tag, "--admin1", name, "--out", str(pkg_path)],
                check=True, capture_output=True, text=True,
            )

            publish_cmd = [
                sys.executable, str(scripts_dir / "publish_region.py"),
                "--repo", a.repo, "--package", str(pkg_path),
                "--changelog", "Первая публикация", "--publish",
            ]
            if a.push:
                publish_cmd.append("--push")
            subprocess.run(publish_cmd, check=True, capture_output=True, text=True, env=os.environ)

            log(done_path, slug)
            dt = time.time() - t0
            log(progress_path, f"[{i}/{total}] {slug} — OK ({dt:.0f}s)")
        except subprocess.CalledProcessError as e:
            log(errors_path, f"{slug}: {e.cmd}\nSTDOUT: {e.stdout}\nSTDERR: {e.stderr}\n---")
            log(progress_path, f"[{i}/{total}] {slug} — FAILED, see errors.log")
        finally:
            region_pbf.unlink(missing_ok=True)
            if out_path.exists():
                shutil.rmtree(out_path, ignore_errors=True)
            pkg_path.unlink(missing_ok=True)

    log(progress_path, "=== batch finished ===")


if __name__ == "__main__":
    main()
