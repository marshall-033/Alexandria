"""Режим техобслуживания: доступ только у system.updates (директор/сисадмин)."""
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.auth import Perm
from app.core.database import get_db
from app.models.models import CompanySettings, User

router = APIRouter(prefix="/maintenance", tags=["maintenance"])


class ToggleBody(BaseModel):
    enabled: bool


def _settings_row(db: Session) -> CompanySettings:
    row = db.query(CompanySettings).first()
    if row is None:
        row = CompanySettings()
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def _status_dict(db: Session, row: CompanySettings) -> dict:
    enabled_by_name = None
    if row.maintenance_enabled_by_id:
        u = db.get(User, row.maintenance_enabled_by_id)
        enabled_by_name = u.full_name or u.username if u else None
    return {
        "enabled": bool(row.maintenance_mode),
        "enabled_at": row.maintenance_enabled_at,
        "enabled_by_name": enabled_by_name,
    }


@router.get("/status")
def get_status(user: Perm("system.updates"), db: Session = Depends(get_db)):
    return _status_dict(db, _settings_row(db))


@router.post("/toggle")
def toggle(data: ToggleBody, user: Perm("system.updates"), db: Session = Depends(get_db)):
    row = _settings_row(db)
    row.maintenance_mode = data.enabled
    if data.enabled:
        row.maintenance_enabled_at = datetime.utcnow()
        row.maintenance_enabled_by_id = user.id
    else:
        row.maintenance_enabled_at = None
        row.maintenance_enabled_by_id = None
    db.commit()
    db.refresh(row)
    return _status_dict(db, row)
