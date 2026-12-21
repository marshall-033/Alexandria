"""Фотоотчёт монтажа по точкам плана: фото монтажника, проверка и возврат менеджером."""
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, Perm, ensure_project_access, has_perm
from app.core.config import settings
from app.core.database import get_db
from app.core.imagesafe import save_safe_image
from app.models.models import CrmTask, Photo, Project, ProjectAccess, ProjectStatus, ReportMark
from app.routers.realtime import notify
from app.services.photo_report import build_report, report_targets

router = APIRouter(prefix="/projects", tags=["report"])

MAX_PHOTOS_PER_TARGET = 30
PHOTO_MAX_SIDE = 2560  # фото с телефона ужимаем: для отчёта хватает, место на NAS не бесконечное
CLOSED = (ProjectStatus.completed, ProjectStatus.archived)


def _project(db: Session, user, project_id: int) -> Project:
    ensure_project_access(db, user, project_id)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Объект не найден")
    return project


@router.get("/{project_id}/report")
def get_report(project_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    project = _project(db, user, project_id)
    rep = build_report(db, project)
    rep["status"] = project.status.value if project.status else None
    return rep


@router.post("/{project_id}/report/photos")
async def upload_report_photo(
    project_id: int,
    user: CurrentUser,
    target: str = Form(...),
    caption: str = Form(""),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    project = _project(db, user, project_id)
    manager = has_perm(user, "projects.edit")
    if project.status in CLOSED and not manager:
        raise HTTPException(400, "Объект закрыт — фотоотчёт уже в архиве")
    if not manager and project.status == ProjectStatus.review:
        raise HTTPException(400, "Объект на проверке — дождитесь решения менеджера")
    if target not in {t["key"] for t in report_targets(db, project)}:
        raise HTTPException(400, "Точка не найдена на плане — обновите страницу")
    n = db.query(Photo).filter(Photo.project_id == project_id, Photo.target == target).count()
    if n >= MAX_PHOTOS_PER_TARGET:
        raise HTTPException(400, f"Не больше {MAX_PHOTOS_PER_TARGET} фото на точку")

    raw = await file.read()
    dir_path = Path(settings.upload_dir) / "photos" / str(project_id)
    dir_path.mkdir(parents=True, exist_ok=True)
    base = uuid.uuid4().hex
    tmp_path = dir_path / base
    try:
        ext = save_safe_image(raw, tmp_path, max_side=PHOTO_MAX_SIDE)
    except HTTPException:
        tmp_path.unlink(missing_ok=True)
        raise
    final = f"{base}{ext}"
    tmp_path.rename(dir_path / final)
    photo = Photo(project_id=project_id, filename=final, caption=(caption or "").strip()[:500] or None,
                  target=target, uploaded_by=user.id, uploaded_at=datetime.utcnow())
    db.add(photo)
    db.commit()
    notify("projects", project_id=project_id)
    return {"id": photo.id, "filename": final}


def _own_photo(db: Session, user, project: Project, photo_id: int) -> Photo:
    photo = db.query(Photo).filter(Photo.id == photo_id, Photo.project_id == project.id,
                                   Photo.target.isnot(None)).first()
    if not photo:
        raise HTTPException(404, "Фото не найдено")
    if not has_perm(user, "projects.edit"):
        if photo.uploaded_by != user.id:
            raise HTTPException(403, "Можно менять только свои фото")
        if project.status in CLOSED or project.status == ProjectStatus.review:
            raise HTTPException(400, "Отчёт сдан — менять фото нельзя")
    return photo


class CaptionIn(BaseModel):
    caption: str = Field(default="", max_length=500)


@router.patch("/{project_id}/report/photos/{photo_id}")
def update_report_photo(project_id: int, photo_id: int, body: CaptionIn, user: CurrentUser,
                        db: Session = Depends(get_db)):
    project = _project(db, user, project_id)
    photo = _own_photo(db, user, project, photo_id)
    photo.caption = body.caption.strip() or None
    db.commit()
    notify("projects", project_id=project_id)
    return {"ok": True}


@router.delete("/{project_id}/report/photos/{photo_id}", status_code=204)
def delete_report_photo(project_id: int, photo_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    project = _project(db, user, project_id)
    photo = _own_photo(db, user, project, photo_id)
    path = Path(settings.upload_dir) / "photos" / str(project_id) / Path(photo.filename).name
    path.unlink(missing_ok=True)
    db.delete(photo)
    db.commit()
    notify("projects", project_id=project_id)


class MarkIn(BaseModel):
    target: str = Field(min_length=1, max_length=80)
    status: Optional[Literal["ok", "rework"]] = None  # None — снять решение
    note: str = Field(default="", max_length=1000)


@router.put("/{project_id}/report/marks")
def set_mark(project_id: int, body: MarkIn, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    project = _project(db, user, project_id)
    if body.target not in {t["key"] for t in report_targets(db, project)}:
        raise HTTPException(400, "Точка не найдена на плане")
    note = body.note.strip()
    if body.status == "rework" and not note:
        raise HTTPException(400, "Напишите, что переделать — монтажник увидит это у точки")
    mark = db.query(ReportMark).filter(ReportMark.project_id == project_id, ReportMark.target == body.target).first()
    if body.status is None:
        if mark:
            db.delete(mark)
    else:
        if not mark:
            mark = ReportMark(project_id=project_id, target=body.target, status=body.status)
            db.add(mark)
        mark.status = body.status
        mark.note = note or None
        mark.updated_by = user.id
        mark.updated_at = datetime.utcnow()
    db.commit()
    notify("projects", project_id=project_id)
    return {"ok": True}


@router.post("/{project_id}/report/accept")
def accept_all(project_id: int, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    """Принять все точки, у которых есть фото и нет открытого замечания."""
    project = _project(db, user, project_id)
    rep = build_report(db, project)
    now = datetime.utcnow()
    n = 0
    for t in rep["targets"]:
        if t["state"] not in ("pending", "fixed"):
            continue
        mark = db.query(ReportMark).filter(ReportMark.project_id == project_id, ReportMark.target == t["key"]).first()
        if not mark:
            mark = ReportMark(project_id=project_id, target=t["key"], status="ok")
            db.add(mark)
        mark.status, mark.note, mark.updated_by, mark.updated_at = "ok", None, user.id, now
        n += 1
    db.commit()
    notify("projects", project_id=project_id)
    return {"accepted": n}


@router.post("/{project_id}/report/return")
def return_for_rework(project_id: int, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    """Вернуть монтаж на доработку: статус «В работе», монтажникам — список точек с замечаниями."""
    from app.routers.chats import notify_user_about_project
    from app.routers.tasks import ensure_sla_task

    project = _project(db, user, project_id)
    rep = build_report(db, project)
    rework = [t for t in rep["targets"] if t["state"] == "rework"]
    if not rework:
        raise HTTPException(400, "Сначала отметьте точки «На доработку» с замечанием")
    if project.status in CLOSED:
        raise HTTPException(400, "Объект закрыт")
    if project.status != ProjectStatus.in_progress:
        project.status = ProjectStatus.in_progress
        for t in db.query(CrmTask).filter(CrmTask.project_id == project.id, CrmTask.kind == "review",
                                           CrmTask.status == "open").all():
            t.status = "done"
        ensure_sla_task(db, project=project, user_id=user.id, status=ProjectStatus.in_progress)

    lines = []
    for t in rework[:15]:
        where = ", ".join(x for x in [t.get("room"), t.get("line")] if x)
        lines.append(f"• {t['label']}{f' ({where})' if where else ''}: {t['mark']['note']}")
    if len(rework) > 15:
        lines.append(f"…и ещё {len(rework) - 15}")
    body = (f"Монтаж «{project.name}» возвращён на доработку — {len(rework)} точ. "
            f"Переснимите после исправления и сдайте снова.\n" + "\n".join(lines))
    installers = {a.user_id for a in db.query(ProjectAccess).filter(ProjectAccess.project_id == project.id).all()}
    for uid in installers:
        notify_user_about_project(db, from_user=user, to_user_id=uid, body=body, project_id=project.id)
    db.commit()
    notify("projects", project_id=project.id)
    notify("tasks")
    notify("chats")
    return {"returned": len(rework), "notified": len(installers)}
