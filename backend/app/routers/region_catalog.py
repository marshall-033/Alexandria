"""Самообслуживание: выбор и загрузка регионов покрытия из каталога сервера карт."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.auth import Perm
from app.core.database import get_db
from app.models.region_catalog import RegionImportJob
from app.services import region_catalog_client

router = APIRouter(prefix="/region-catalog", tags=["region-catalog"])


class ImportBody(BaseModel):
    catalog_region_id: int


def _job_out(job: RegionImportJob) -> dict:
    return {
        "id": job.id,
        "catalog_region_id": job.catalog_region_id,
        "slug": job.slug,
        "name": job.name,
        "status": job.status,
        "bytes_downloaded": job.bytes_downloaded,
        "bytes_total": job.bytes_total,
        "message": job.message,
        "error": job.error,
        "region_id": job.region_id,
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
    }


@router.get("/available")
def available(_: Perm("coverage.regions"), q: str = ""):
    try:
        return region_catalog_client.list_catalog(q)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e)) from e


@router.get("/updates")
def updates(_: Perm("coverage.regions")):
    try:
        return region_catalog_client.list_updates()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e)) from e


@router.post("/import")
def start_import(data: ImportBody, user: Perm("coverage.regions")):
    try:
        job = region_catalog_client.start_import(data.catalog_region_id, created_by=user.id)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e)) from e
    return _job_out(job)


@router.get("/jobs")
def list_jobs(_: Perm("coverage.regions"), db: Session = Depends(get_db)):
    rows = db.query(RegionImportJob).order_by(RegionImportJob.created_at.desc()).limit(50).all()
    return [_job_out(r) for r in rows]


@router.get("/jobs/{job_id}")
def get_job(job_id: int, _: Perm("coverage.regions"), db: Session = Depends(get_db)):
    job = db.get(RegionImportJob, job_id)
    if not job:
        raise HTTPException(404, "Задача не найдена")
    return _job_out(job)
