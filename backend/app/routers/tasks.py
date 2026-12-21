"""CRM-задачи и SLA-дедлайны."""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.auth import Perm, CurrentUser, WritableUser
from app.core.database import get_db
from app.models.models import CompanySettings, CrmTask, Project, ProjectStatus, User, UserRole
from app.schemas.schemas import CrmTaskCreate, CrmTaskOut, CrmTaskUpdate
from app.routers.realtime import notify, push_notification

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _assignee_name(db: Session, assignee_id: int | None) -> str | None:
    if not assignee_id:
        return None
    u = db.get(User, assignee_id)
    if not u:
        return None
    return u.full_name or u.username


def _task_out(t: CrmTask, project_name: str | None = None, assignee_name: str | None = None) -> CrmTaskOut:
    return CrmTaskOut(
        id=t.id,
        project_id=t.project_id,
        project_name=project_name,
        assignee_id=t.assignee_id,
        assignee_name=assignee_name,
        created_by=t.created_by,
        title=t.title,
        kind=t.kind,
        status=t.status,
        due_at=t.due_at,
        created_at=t.created_at,
    )


def _notify_task_assigned(t: CrmTask, project_name: str | None = None) -> None:
    if not t.assignee_id:
        return
    pname = project_name or (f"объект #{t.project_id}" if t.project_id else "без объекта")
    push_notification(
        t.assignee_id,
        title="Новая задача",
        body=f"{t.title} · {pname}",
        kind="task",
        project_id=t.project_id,
        task_id=t.id,
    )


def ensure_sla_task(
    db: Session,
    *,
    project: Project,
    user_id: int,
    status: ProjectStatus | str,
) -> CrmTask | None:
    """Создаёт задачу по SLA при смене/создании статуса (если ещё нет open того же kind)."""
    settings = db.query(CompanySettings).first()
    if not settings:
        return None
    st = status.value if hasattr(status, "value") else str(status)
    mapping = {
        ProjectStatus.draft.value: ("estimate", settings.sla_estimate_days, "Подготовить смету"),
        ProjectStatus.estimate.value: ("estimate", settings.sla_estimate_days, "Согласовать смету"),
        ProjectStatus.docs_prep.value: ("docs", settings.sla_docs_days, "Подготовка / подписание документов"),
        ProjectStatus.waiting.value: (
            "waiting",
            getattr(settings, "sla_waiting_days", None) or 30,
            "Ожидание старта работ",
        ),
        ProjectStatus.in_progress.value: ("install", settings.sla_install_days, "Монтаж / объект"),
        ProjectStatus.review.value: (
            "review",
            getattr(settings, "sla_review_days", 3) or 3,
            "Проверить объект после монтажа",
        ),
    }
    if st not in mapping:
        return None
    kind, days, title_prefix = mapping[st]
    exists = (
        db.query(CrmTask)
        .filter(
            CrmTask.project_id == project.id,
            CrmTask.kind == kind,
            CrmTask.status == "open",
        )
        .first()
    )
    if exists:
        return None
    due = datetime.utcnow() + timedelta(days=int(days or 1))
    task = CrmTask(
        project_id=project.id,
        assignee_id=project.manager_id or user_id,
        created_by=user_id,
        title=f"{title_prefix}: {project.name}",
        kind=kind,
        status="open",
        due_at=due,
    )
    db.add(task)
    db.flush()
    _notify_task_assigned(task, project.name)
    return task


@router.get("", response_model=list[CrmTaskOut])
def list_tasks(user: CurrentUser, db: Session = Depends(get_db), status: str | None = "open"):
    q = db.query(CrmTask)
    if user.role == UserRole.employee:
        q = q.filter(CrmTask.assignee_id == user.id)
    elif user.role == UserRole.manager:
        managed_ids = [row[0] for row in db.query(Project.id).filter(Project.manager_id == user.id).all()]
        q = q.filter(or_(CrmTask.assignee_id == user.id, CrmTask.project_id.in_(managed_ids or [-1])))
    if status:
        q = q.filter(CrmTask.status == status)
    rows = q.order_by(CrmTask.due_at.asc().nullslast(), CrmTask.created_at.desc()).limit(200).all()
    names: dict[int, str] = {}
    pids = {t.project_id for t in rows if t.project_id}
    if pids:
        for p in db.query(Project).filter(Project.id.in_(pids)).all():
            names[p.id] = p.name
    assignee_ids = {t.assignee_id for t in rows if t.assignee_id}
    anames: dict[int, str] = {}
    if assignee_ids:
        for u in db.query(User).filter(User.id.in_(assignee_ids)).all():
            anames[u.id] = u.full_name or u.username
    return [
        _task_out(t, names.get(t.project_id), anames.get(t.assignee_id) if t.assignee_id else None)
        for t in rows
    ]


@router.post("", response_model=CrmTaskOut, status_code=201)
def create_task(data: CrmTaskCreate, user: Perm("tasks.manage"), db: Session = Depends(get_db)):
    title = (data.title or "").strip()
    if len(title) < 2:
        raise HTTPException(400, "Укажите название задачи")
    assignee = db.get(User, data.assignee_id)
    if not assignee or not assignee.is_active:
        raise HTTPException(400, "Исполнитель не найден")
    project_name = None
    if data.project_id:
        project = db.get(Project, data.project_id)
        if not project:
            raise HTTPException(404, "Объект не найден")
        if user.role == UserRole.manager and project.manager_id not in (None, user.id):
            raise HTTPException(403, "Можно назначать задачи только по своим объектам")
        project_name = project.name
    task = CrmTask(
        project_id=data.project_id,
        assignee_id=data.assignee_id,
        created_by=user.id,
        title=title,
        kind=(data.kind or "custom").strip() or "custom",
        status="open",
        due_at=data.due_at,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    _notify_task_assigned(task, project_name)
    notify("tasks")
    return _task_out(task, project_name, assignee.full_name or assignee.username)


@router.patch("/{task_id}", response_model=CrmTaskOut)
def update_task(task_id: int, data: CrmTaskUpdate, user: CurrentUser, db: Session = Depends(get_db)):
    t = db.get(CrmTask, task_id)
    if not t:
        raise HTTPException(404, "Задача не найдена")
    payload = data.model_dump(exclude_unset=True)
    if user.role == UserRole.employee:
        if t.assignee_id != user.id:
            raise HTTPException(403, "Чужая задача")
        # сотрудник может только отметить выполнение или сдвинуть свой срок
        allowed_keys = {"status", "due_at"}
        if set(payload.keys()) - allowed_keys:
            raise HTTPException(403, "Сотрудник может только закрыть задачу")
        if "status" in payload and payload["status"] not in ("done", "open"):
            raise HTTPException(400, "Некорректный статус")
    elif user.role == UserRole.manager:
        allowed = t.assignee_id in (None, user.id)
        if not allowed and t.project_id:
            proj = db.get(Project, t.project_id)
            allowed = bool(proj and proj.manager_id == user.id)
        if not allowed:
            raise HTTPException(403, "Чужая задача")
    prev_assignee = t.assignee_id
    for k, v in payload.items():
        setattr(t, k, v)
    db.commit()
    db.refresh(t)
    name = db.get(Project, t.project_id).name if t.project_id else None
    if t.assignee_id and t.assignee_id != prev_assignee and t.status == "open":
        _notify_task_assigned(t, name)
    notify("tasks")
    return _task_out(t, name, _assignee_name(db, t.assignee_id))
