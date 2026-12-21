"""Самообслуживание: скачивание и импорт регионов покрытия из каталога сервера карт.

Несколько выбранных регионов качаются и импортируются по одному (FIFO-очередь +
фоновый поток) — NAS клиента не рассчитан на параллельный тяжёлый I/O.
"""
from __future__ import annotations

import shutil
import threading
from datetime import datetime
from pathlib import Path
from queue import Queue
from typing import Any

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.coverage import CoverageRegion
from app.models.region_catalog import RegionImportJob
from app.services import maps_client
from app.services.coverage_import import import_dir, update_region_from_dir
from app.services.region_package import extract_package

_queue: Queue = Queue()
_worker_started = False
_worker_lock = threading.Lock()


def list_catalog(q: str = "") -> list[dict]:
    return maps_client.catalog_list(q)


def get_catalog_region(region_id: int) -> dict:
    return maps_client.catalog_get(region_id)


def list_updates() -> list[dict]:
    """Уже импортированные регионы, для которых на сервере карт опубликована более новая версия."""
    try:
        catalog = {r["id"]: r for r in maps_client.catalog_all()}
    except Exception:
        return []
    db = SessionLocal()
    try:
        rows = db.query(CoverageRegion).filter(CoverageRegion.catalog_region_id.isnot(None)).all()
        out: list[dict] = []
        for row in rows:
            cat = catalog.get(row.catalog_region_id)
            latest = cat.get("latest_version") if cat else None
            if latest is not None and (row.catalog_package_version or 0) < latest:
                out.append(
                    {
                        "region_id": row.id,
                        "catalog_region_id": row.catalog_region_id,
                        "slug": row.slug,
                        "name": row.name,
                        "current_version": row.catalog_package_version,
                        "latest_version": latest,
                    }
                )
        return out
    finally:
        db.close()


def _jobs_root() -> Path:
    root = Path(settings.upload_dir) / "coverage" / "incoming"
    root.mkdir(parents=True, exist_ok=True)
    return root


def start_import(catalog_region_id: int, created_by: int | None = None) -> RegionImportJob:
    """Создаёт строку задачи (переживает рестарт процесса) и ставит в очередь на загрузку."""
    region = maps_client.catalog_get(catalog_region_id)
    db = SessionLocal()
    try:
        job = RegionImportJob(
            catalog_region_id=catalog_region_id,
            slug=region["slug"],
            name=region["name"],
            status="pending",
            message="В очереди на загрузку",
            created_by=created_by,
        )
        db.add(job)
        db.commit()
        db.refresh(job)
    finally:
        db.close()
    _ensure_worker()
    _queue.put(job.id)
    return job


def resume_interrupted_jobs() -> int:
    """При старте процесса: задачи, прерванные перезапуском (очередь жила в памяти),
    снова ставятся в очередь. Импорт атомарен (один commit), скачивание докачивается по Range."""
    db = SessionLocal()
    try:
        rows = (
            db.query(RegionImportJob)
            .filter(RegionImportJob.status.in_(("pending", "downloading", "importing")))
            .order_by(RegionImportJob.id)
            .all()
        )
        for job in rows:
            job.status = "pending"
            job.message = "Возобновлено после перезапуска сервера"
        db.commit()
        ids = [j.id for j in rows]
    finally:
        db.close()
    if ids:
        _ensure_worker()
        for job_id in ids:
            _queue.put(job_id)
    return len(ids)


def _ensure_worker() -> None:
    global _worker_started
    with _worker_lock:
        if _worker_started:
            return
        _worker_started = True
        threading.Thread(target=_worker_loop, name="region-import-worker", daemon=True).start()


def _worker_loop() -> None:
    while True:
        job_id = _queue.get()
        try:
            _run_job(job_id)
        except Exception:
            pass


def _set(db, job: RegionImportJob, **fields: Any) -> None:
    for k, v in fields.items():
        setattr(job, k, v)
    db.commit()


def _run_job(job_id: int) -> None:
    db = SessionLocal()
    try:
        job = db.get(RegionImportJob, job_id)
        if job is None or job.status != "pending":
            return
        _set(db, job, status="downloading", started_at=datetime.utcnow(), message="Скачивание пакета…")

        job_dir = _jobs_root() / f"job-{job.id}"
        job_dir.mkdir(parents=True, exist_ok=True)
        archive = job_dir / "package.pwregion"

        def progress(downloaded: int, total: int | None) -> None:
            job.bytes_downloaded = downloaded
            if total:
                job.bytes_total = total
            db.commit()

        try:
            maps_client.catalog_download(job.catalog_region_id, str(archive), progress=progress)
        except Exception as exc:  # noqa: BLE001
            _set(
                db, job, status="failed", error=str(exc),
                message="Не удалось скачать пакет", finished_at=datetime.utcnow(),
            )
            return

        _set(db, job, status="importing", message="Распаковка и импорт…")
        extract_dir = job_dir / "extracted"
        try:
            manifest = extract_package(archive, extract_dir)
        except Exception as exc:  # noqa: BLE001
            _set(
                db, job, status="failed", error=str(exc),
                message="Повреждённый пакет региона", finished_at=datetime.utcnow(),
            )
            return

        existing = (
            db.query(CoverageRegion)
            .filter(CoverageRegion.catalog_region_id == job.catalog_region_id)
            .first()
        )
        try:
            if existing is not None:
                region = update_region_from_dir(
                    db, existing, str(extract_dir), package_version=manifest.get("package_version"),
                )
                done_message = "Готово: регион обновлён"
            else:
                region = import_dir(
                    db,
                    str(extract_dir),
                    name=manifest.get("name") or job.name,
                    move_tiles=True,
                    catalog_region_id=manifest.get("catalog_region_id") or job.catalog_region_id,
                    catalog_package_version=manifest.get("package_version"),
                )
                done_message = "Готово"
        except Exception as exc:  # noqa: BLE001
            _set(
                db, job, status="failed", error=str(exc),
                message="Не удалось импортировать регион", finished_at=datetime.utcnow(),
            )
            return

        _set(db, job, status="done", region_id=region.id, message=done_message, finished_at=datetime.utcnow())
        # Файл карты уже перемещён в coverage_root() create_region'ом — временную папку можно убрать.
        shutil.rmtree(job_dir, ignore_errors=True)
    finally:
        db.close()
