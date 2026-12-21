"""Мастер первичной настройки: язык → покрытие → данные организации (необязательно) →
директор → готово. Выполняется до создания первого реального пользователя — доверие
по той же модели, что у активации лицензии (gate выше уже всё проверил).
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.auth import hash_password
from app.core.database import get_db
from app.models.models import CompanySettings, Role, User, UserRole
from app.services import region_catalog_client

router = APIRouter(prefix="/onboarding", tags=["onboarding"])


def _settings_row(db: Session) -> CompanySettings:
    row = db.query(CompanySettings).first()
    if row is None:
        row = CompanySettings()
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def _guard_not_completed(row: CompanySettings) -> None:
    if row.onboarding_completed_at:
        raise HTTPException(409, "Первичная настройка уже завершена")


class LanguageBody(BaseModel):
    language: str = Field(min_length=2, max_length=10)


class CoverageBody(BaseModel):
    catalog_region_ids: list[int] = Field(default_factory=list)


class OrganizationBody(BaseModel):
    company_name: str | None = None
    inn: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None


class DirectorBody(BaseModel):
    username: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=8, max_length=200)
    full_name: str = Field(min_length=2, max_length=255)


@router.get("/status")
def get_status(db: Session = Depends(get_db)):
    row = _settings_row(db)
    return {"step": row.onboarding_step, "completed": bool(row.onboarding_completed_at)}


@router.post("/language")
def set_language(data: LanguageBody, db: Session = Depends(get_db)):
    row = _settings_row(db)
    _guard_not_completed(row)
    row.language = data.language
    row.onboarding_step = "coverage"
    db.commit()
    return {"step": row.onboarding_step}


@router.get("/catalog")
def get_catalog(q: str = "", db: Session = Depends(get_db)):
    row = _settings_row(db)
    _guard_not_completed(row)
    try:
        return region_catalog_client.list_catalog(q)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e)) from e


@router.post("/coverage")
def set_coverage(data: CoverageBody, db: Session = Depends(get_db)):
    row = _settings_row(db)
    _guard_not_completed(row)
    jobs = []
    for region_id in data.catalog_region_ids:
        try:
            job = region_catalog_client.start_import(region_id, created_by=None)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, str(e)) from e
        jobs.append({"id": job.id, "catalog_region_id": job.catalog_region_id, "name": job.name})
    row.onboarding_step = "organization"
    db.commit()
    return {"step": row.onboarding_step, "jobs": jobs}


@router.post("/organization")
def set_organization(data: OrganizationBody, db: Session = Depends(get_db)):
    row = _settings_row(db)
    _guard_not_completed(row)
    for field in ("company_name", "inn", "phone", "email", "address"):
        value = getattr(data, field)
        if value is not None:
            setattr(row, field, value)
    row.onboarding_step = "director"
    db.commit()
    return {"step": row.onboarding_step}


@router.post("/director")
def create_director(data: DirectorBody, db: Session = Depends(get_db)):
    row = _settings_row(db)
    _guard_not_completed(row)
    if db.query(User).filter(User.username == data.username).first():
        raise HTTPException(400, "Это имя пользователя уже занято")

    old_admin = db.query(User).filter(User.username == "admin").first()
    if old_admin:
        db.delete(old_admin)

    director_role = db.query(Role).filter(Role.key == "director").first()
    director = User(
        username=data.username,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
        role=UserRole.admin,
        role_id=director_role.id if director_role else None,
        must_change_password=False,
        password_changed_at=datetime.utcnow(),
        pdn_consent=True,
    )
    db.add(director)
    row.onboarding_step = "complete"
    db.commit()
    return {"step": row.onboarding_step}


@router.post("/complete")
def complete(db: Session = Depends(get_db)):
    row = _settings_row(db)
    if row.onboarding_completed_at:
        raise HTTPException(409, "Первичная настройка уже завершена")
    row.onboarding_completed_at = datetime.utcnow()
    row.onboarding_step = "done"
    db.commit()
    return {"completed": True}
