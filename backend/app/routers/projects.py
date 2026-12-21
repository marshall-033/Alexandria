from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, text
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.auth import Perm, CurrentUser, ensure_project_access, is_employee, visible_project_ids, EMPLOYEE_DOC_TYPES
from app.core.permissions import has_perm
from app.core.config import settings
from app.core.database import get_db
from app.models.models import (
    CableLine,
    Client,
    CompanySettings,
    Consumer,
    Document,
    DocumentType,
    EstimateItem,
    Material,
    PanelItem,
    Project,
    ProjectAccess,
    ProjectStatus,
    ProjectConsumable,
    Room,
    User,
    UserRole,
)
from app.schemas.schemas import (
    CableLineUpdate,
    ConsumableCreate,
    ConsumableUpdate,
    ConsumerCreate,
    ConsumerUpdate,
    DashboardStats,
    EstimateItemCreate,
    EstimateItemUpdate,
    PanelItemCreate,
    PanelItemUpdate,
    ProjectAccessOut,
    ProjectAccessUpdate,
    ProjectCreate,
    ProjectOut,
    ProjectSummary,
    ProjectUpdate,
    RoomCreate,
)
from app.services.electrical import DEFAULT_CABLE_LENGTH, DEFAULT_CONSUMERS, NETWORK_TEMPLATES, ROOM_TEMPLATES
from app.services.estimate import recalculate_project, rebuild_estimate
from app.services.pdf import DOC_GENERATORS, _apply_vat, _normalize_vat_rate
from app.routers.realtime import notify
from app.services.plan_sync import patch_plan_point, refresh_plan_lengths, remove_plan_point, remove_plan_room
import os

router = APIRouter(prefix="/projects", tags=["projects"])


def _company_vat_rate(db: Session) -> float:
    s = db.query(CompanySettings).first()
    return _normalize_vat_rate(getattr(s, "vat_rate", 0) if s else 0)


def _project_total(project: Project, vat_rate: float | None = None) -> float:
    subtotal = sum(i.quantity * i.unit_price for i in project.estimate_items)
    if vat_rate is None:
        return round(float(subtotal or 0), 2)
    _, _, with_vat = _apply_vat(subtotal, vat_rate)
    return with_vat


def _subtotal_with_vat(subtotal: float, vat_rate: float) -> float:
    _, _, with_vat = _apply_vat(subtotal, vat_rate)
    return with_vat


@router.get("/stats", response_model=DashboardStats)
def dashboard_stats(user: CurrentUser, db: Session = Depends(get_db)):
    q = db.query(Project)
    ids = visible_project_ids(db, user)
    if ids is not None:
        q = q.filter(Project.id.in_(ids)) if ids else q.filter(False)
    projects = q.all()
    active = [
        p
        for p in projects
        if p.status.value
        in ("in_progress", "review")
    ]
    vat_rate = _company_vat_rate(db)
    if is_employee(user) or not has_perm(user, "clients.view_all"):
        clients = len({p.client_id for p in projects if p.client_id})
        revenue = 0.0
    else:
        clients = db.query(Client).count()
        revenue = 0.0
        for p in projects:
            if p.status.value == "completed":
                revenue += _project_total(p, vat_rate)
    return DashboardStats(
        total_projects=len(projects),
        active_projects=len(active),
        total_clients=clients,
        total_revenue=revenue,
    )


@router.get("", response_model=list[ProjectSummary])
def list_projects(user: CurrentUser, db: Session = Depends(get_db)):
    q = (
        db.query(Project)
        .options(joinedload(Project.client))
        .order_by(Project.updated_at.desc())
    )
    ids = visible_project_ids(db, user)
    if ids is not None:
        q = q.filter(Project.id.in_(ids)) if ids else q.filter(False)
    projects = q.all()
    manager_ids = {p.manager_id for p in projects if p.manager_id}
    managers = {}
    if manager_ids:
        for u in db.query(User).filter(User.id.in_(manager_ids)).all():
            managers[u.id] = u.full_name or u.username

    totals: dict[int, float] = {}
    vat_rate = _company_vat_rate(db)
    if projects and not is_employee(user):
        project_ids = [p.id for p in projects]
        rows = (
            db.query(
                EstimateItem.project_id,
                func.coalesce(func.sum(EstimateItem.quantity * EstimateItem.unit_price), 0.0),
            )
            .filter(EstimateItem.project_id.in_(project_ids))
            .group_by(EstimateItem.project_id)
            .all()
        )
        totals = {pid: _subtotal_with_vat(float(total or 0), vat_rate) for pid, total in rows}

    result = []
    for p in projects:
        result.append(
            ProjectSummary(
                id=p.id,
                name=p.name,
                address=p.address,
                status=p.status,
                tier=p.tier,
                template=p.template,
                discipline=p.discipline or "power",
                include_amortization=bool(getattr(p, "include_amortization", False)),
                total_load_kw=p.total_load_kw,
                client_id=p.client_id,
                client_name=p.client.name if p.client else None,
                manager_id=p.manager_id,
                manager_name=managers.get(p.manager_id) if p.manager_id else None,
                estimate_total=0.0 if is_employee(user) else totals.get(p.id, 0.0),
                created_at=p.created_at,
            )
        )
    return result

@router.post("", response_model=ProjectOut, status_code=201)
def create_project(data: ProjectCreate, user: Perm("projects.create"), db: Session = Depends(get_db)):
    payload = data.model_dump(exclude={"new_client", "template"})
    # новый клиент при создании объекта
    if data.new_client and data.new_client.name.strip():
        client_payload = data.new_client.model_dump(
            exclude={"pdn_consent", "marketing_consent", "publish_consent"}
        )
        client = Client(**client_payload, pdn_consent=True)
        client.marketing_consent = bool(data.new_client.marketing_consent)
        client.publish_consent = bool(data.new_client.publish_consent)
        db.add(client)
        db.flush()
        payload["client_id"] = client.id
        if not payload.get("address") and client.address:
            payload["address"] = client.address
    elif payload.get("client_id"):
        existing = db.get(Client, payload["client_id"])
        if existing and not payload.get("address") and existing.address:
            payload["address"] = existing.address

    if not payload.get("manager_id"):
        payload["manager_id"] = user.id

    if data.template in NETWORK_TEMPLATES:
        payload["discipline"] = "network"
    elif payload.get("discipline") not in ("power", "network"):
        payload["discipline"] = "power"
    project = Project(**payload, template=data.template)
    db.add(project)
    db.flush()

    if data.template and data.template in NETWORK_TEMPLATES:
        for idx, (room_name, area, points) in enumerate(NETWORK_TEMPLATES[data.template]):
            room = Room(project_id=project.id, name=room_name, area_m2=area or None, sort_order=idx)
            db.add(room)
            db.flush()
            for ctype, cname, power, qty in points:
                db.add(
                    Consumer(
                        room_id=room.id,
                        type=ctype,
                        name=cname,
                        power_w=power,
                        quantity=qty,
                        cable_length_m=DEFAULT_CABLE_LENGTH.get(ctype, 25.0),
                    )
                )

    if data.template and data.template in ROOM_TEMPLATES:
        for idx, (room_name, area) in enumerate(ROOM_TEMPLATES[data.template]):
            room = Room(
                project_id=project.id,
                name=room_name,
                area_m2=area,
                sort_order=idx,
            )
            db.add(room)
            db.flush()
            defaults = DEFAULT_CONSUMERS.get(room_name, DEFAULT_CONSUMERS.get("Комната", []))
            for ctype, cname, power, qty in defaults:
                db.add(
                    Consumer(
                        room_id=room.id,
                        type=ctype,
                        name=cname,
                        power_w=power,
                        quantity=qty,
                        cable_length_m=DEFAULT_CABLE_LENGTH.get(ctype, 8.0),
                    )
                )

    db.commit()
    db.refresh(project)
    project = (
        db.query(Project)
        .options(
            selectinload(Project.rooms).selectinload(Room.consumers),
            selectinload(Project.cable_lines),
            selectinload(Project.panel_items),
            selectinload(Project.estimate_items),
        )
        .filter(Project.id == project.id)
        .first()
    )
    recalculate_project(db, project)
    from app.routers.tasks import ensure_sla_task
    ensure_sla_task(db, project=project, user_id=user.id, status=project.status)
    db.commit()
    notify("projects", project_id=project.id)
    notify("tasks")
    return get_project(project.id, user, db)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    project = (
        db.query(Project)
        .options(
            selectinload(Project.rooms).selectinload(Room.consumers).joinedload(Consumer.material),
            selectinload(Project.cable_lines),
            selectinload(Project.panel_items),
            selectinload(Project.consumables),
            selectinload(Project.estimate_items),
            joinedload(Project.client),
        )
        .filter(Project.id == project_id)
        .first()
    )
    if not project:
        raise HTTPException(404, "Объект не найден")
    out = ProjectOut.model_validate(project)
    if project.manager_id:
        mgr = db.get(User, project.manager_id)
        out.manager_name = (mgr.full_name or mgr.username) if mgr else None
    if is_employee(user):
        if out.client is not None:
            out.client.email = None
            out.client.notes = None
        # сотрудник не видит ценники
        for item in out.estimate_items:
            item.unit_price = 0
        for item in out.panel_items:
            item.unit_price = 0
        for item in out.consumables or []:
            item.unit_price = 0
    return out


@router.post("/{project_id}/submit-review", response_model=ProjectOut)
def submit_for_review(project_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    """Сотрудник сдаёт монтаж: статус «на проверке» + сообщение менеджеру + задача SLA."""
    from app.models.models import CrmTask, ProjectStatus
    from app.routers.chats import notify_user_about_project
    from app.routers.tasks import ensure_sla_task

    if has_perm(user, "projects.edit"):
        raise HTTPException(403, "Сдать на проверку может монтажник объекта")
    ensure_project_access(db, user, project_id)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Объект не найден")
    if project.status == ProjectStatus.review:
        raise HTTPException(400, "Объект уже на проверке")
    if project.status == ProjectStatus.completed:
        raise HTTPException(400, "Объект уже завершён")
    if project.status == ProjectStatus.archived:
        raise HTTPException(400, "Объект в архиве")
    from app.services.photo_report import submit_blocker

    blocker = submit_blocker(db, project)
    if blocker:
        raise HTTPException(400, blocker)

    project.status = ProjectStatus.review

    # закрыть открытые задачи монтажа
    open_install = (
        db.query(CrmTask)
        .filter(
            CrmTask.project_id == project.id,
            CrmTask.kind == "install",
            CrmTask.status == "open",
        )
        .all()
    )
    for t in open_install:
        t.status = "done"

    ensure_sla_task(db, project=project, user_id=user.id, status=ProjectStatus.review)

    manager_id = project.manager_id
    if not manager_id:
        admin = (
            db.query(User)
            .filter(User.role == UserRole.admin, User.is_active.is_(True))
            .order_by(User.id)
            .first()
        )
        manager_id = admin.id if admin else None

    who = user.full_name or user.username
    body = (
        f"Монтаж сдан на проверку: «{project.name}». "
        f"Сотрудник {who} завершил физические работы — проверьте объект."
    )
    if manager_id:
        notify_user_about_project(
            db,
            from_user=user,
            to_user_id=manager_id,
            body=body,
            project_id=project.id,
        )

    db.commit()
    notify("projects", project_id=project.id)
    notify("tasks")
    notify("chats")
    return get_project(project.id, user, db)


@router.put("/{project_id}", response_model=ProjectOut)
def update_project(project_id: int, data: ProjectUpdate, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Объект не найден")
    old_tier = project.tier
    old_status = project.status
    old_amort = getattr(project, "include_amortization", False)
    old_manager = project.manager_id
    panel_fields = {
        "panel_auto", "panel_modules", "main_breaker_a",
        "breaker_count", "rcd_count", "relay_count", "junction_box_count",
    }
    changed = data.model_dump(exclude_unset=True)
    if "status" in changed:
        from app.models.models import ProjectStatus as PS

        new_status = changed["status"]
        if not isinstance(new_status, PS):
            new_status = PS(new_status)
        if new_status != old_status:
            needs_signed = new_status in (PS.in_progress, PS.waiting)
            if needs_signed and not getattr(project, "docs_signed_at", None):
                raise HTTPException(
                    400,
                    "Нельзя перевести объект: документы ещё не подписаны. "
                    "Подпишите документы в мобильном приложении.",
                )
    for k, v in changed.items():
        setattr(project, k, v)
    if "junction_box_count" in changed:
        # число задано — держим его; пустое поле — снова считать по плану
        project.junction_box_manual = changed["junction_box_count"] is not None
    # ручная правка щита — выключаем авто
    if panel_fields & set(changed.keys()) and "panel_auto" not in changed:
        if any(k in changed for k in panel_fields - {"panel_auto", "junction_box_count"}):
            project.panel_auto = False
    if "status" in changed and project.status != old_status:
        from app.routers.tasks import ensure_sla_task
        ensure_sla_task(db, project=project, user_id=user.id, status=project.status)
    db.commit()
    if "status" in changed and project.status == ProjectStatus.completed and old_status != ProjectStatus.completed:
        _archive_photo_report(db, project)
    if "manager_id" in changed and project.manager_id and project.manager_id != old_manager:
        from app.routers.realtime import push_notification

        push_notification(
            project.manager_id,
            title="Вы старший по объекту",
            body=f"«{project.name}» — определите состав бригады",
            kind="crew",
            project_id=project.id,
        )
    need_recalc = (
        (data.tier and data.tier != old_tier)
        or (data.include_amortization is not None and data.include_amortization != old_amort)
        or bool(panel_fields & set(changed.keys()))
        or ("works_auto" in changed)
        or ("consumables_auto" in changed)
    )
    if need_recalc:
        project = (
            db.query(Project)
            .options(
                selectinload(Project.rooms).selectinload(Room.consumers).joinedload(Consumer.material),
                selectinload(Project.cable_lines),
                selectinload(Project.panel_items),
                selectinload(Project.consumables),
            )
            .filter(Project.id == project_id)
            .first()
        )
        # смена только амортизации — щит не пересобираем
        rebuild_panel = bool(panel_fields & set(changed.keys())) or ("works_auto" in changed) or ("consumables_auto" in changed) or (
            data.tier is not None and data.tier != old_tier
        )
        if data.include_amortization is not None and data.include_amortization != old_amort and not rebuild_panel:
            from app.services.estimate import rebuild_estimate
            rebuild_estimate(db, project)
        else:
            recalculate_project(db, project, rebuild_panel=True)
    notify("projects", project_id=project_id)
    if "status" in changed:
        notify("tasks")
    return get_project(project_id, user, db)


@router.post("/{project_id}/mark-docs-signed", response_model=ProjectOut)
def mark_docs_signed(project_id: int, user: Perm("projects.documents"), db: Session = Depends(get_db)):
    """Временно до мобильной подписи: отметить документы подписанными."""
    ensure_project_access(db, user, project_id)
    from datetime import datetime

    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Объект не найден")
    if not project.docs_signed_at:
        project.docs_signed_at = datetime.utcnow()
        db.commit()
        notify("projects", project_id=project_id)
    return get_project(project_id, user, db)


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: int, user: Perm("projects.delete"), db: Session = Depends(get_db)):
    """Жёсткое удаление без ORM-cascade: иначе FK cable_lines→rooms вешает транзакцию."""
    ensure_project_access(db, user, project_id)
    from sqlalchemy import text

    exists = db.execute(text("SELECT 1 FROM projects WHERE id = :pid"), {"pid": project_id}).first()
    if not exists:
        raise HTTPException(404, "Объект не найден")

    # порядок важен: сначала то, что ссылается на rooms / project
    stmts = [
        "UPDATE chat_messages SET project_id = NULL WHERE project_id = :pid",
        "DELETE FROM crm_tasks WHERE project_id = :pid",
        "DELETE FROM project_access WHERE project_id = :pid",
        "DELETE FROM photos WHERE project_id = :pid",
        "DELETE FROM documents WHERE project_id = :pid",
        "DELETE FROM estimate_items WHERE project_id = :pid",
        "DELETE FROM project_consumables WHERE project_id = :pid",
        "DELETE FROM panel_items WHERE project_id = :pid",
        "DELETE FROM cable_lines WHERE project_id = :pid",
        "DELETE FROM consumers WHERE room_id IN (SELECT id FROM rooms WHERE project_id = :pid)",
        "DELETE FROM rooms WHERE project_id = :pid",
        "DELETE FROM project_plans WHERE project_id = :pid",
        "DELETE FROM projects WHERE id = :pid",
    ]
    try:
        for sql in stmts:
            db.execute(text(sql), {"pid": project_id})
        db.commit()
    except Exception:
        db.rollback()
        raise
    notify("projects", project_id=project_id)


@router.post("/{project_id}/recalculate", response_model=ProjectOut)
def recalc(project_id: int, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    project = (
        db.query(Project)
        .options(selectinload(Project.rooms).selectinload(Room.consumers))
        .filter(Project.id == project_id)
        .first()
    )
    if not project:
        raise HTTPException(404, "Объект не найден")
    recalculate_project(db, project)
    notify("projects", project_id=project_id)
    return get_project(project_id, user, db)


@router.post("/{project_id}/rooms", response_model=ProjectOut, status_code=201)
def add_room(project_id: int, data: RoomCreate, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Объект не найден")
    max_order = max((r.sort_order for r in project.rooms), default=-1)
    room = Room(
        project_id=project_id,
        name=data.name,
        area_m2=data.area_m2,
        sort_order=data.sort_order if data.sort_order else max_order + 1,
    )
    db.add(room)
    db.flush()
    for c in data.consumers:
        payload = c.model_dump()
        if not payload.get("cable_length_m"):
            payload["cable_length_m"] = DEFAULT_CABLE_LENGTH.get(c.type, 8.0)
        db.add(Consumer(room_id=room.id, **payload))
    db.commit()
    project = db.get(Project, project_id)
    recalculate_project(db, project)
    return get_project(project_id, user, db)


@router.patch("/{project_id}/rooms/{room_id}", response_model=ProjectOut)
def update_room(project_id: int, room_id: int, body: dict, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    """Переименование помещения и площадь. Для помещения с плана имя меняется и на плане."""
    ensure_project_access(db, user, project_id)
    room = db.get(Room, room_id)
    if not room or room.project_id != project_id:
        raise HTTPException(404, "Комната не найдена")
    if "name" in body:
        name = str(body.get("name") or "").strip()[:255]
        if not name:
            raise HTTPException(400, "Укажите название помещения")
        room.name = name
        if room.plan_id:
            from app.services.plan_sync import rename_plan_room

            rename_plan_room(db, project_id, room.plan_id, name, user.id)
    if "area_m2" in body:
        try:
            area = float(body["area_m2"]) if body["area_m2"] not in (None, "") else None
        except (TypeError, ValueError):
            raise HTTPException(400, "Неверная площадь")
        room.area_m2 = area if area is None or area >= 0 else None
    db.commit()
    return get_project(project_id, user, db)


@router.delete("/{project_id}/rooms/{room_id}", response_model=ProjectOut)
def delete_room(project_id: int, room_id: int, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    room = db.get(Room, room_id)
    if not room or room.project_id != project_id:
        raise HTTPException(404, "Комната не найдена")
    if room.plan_id:
        remove_plan_room(db, project_id, room.plan_id, user.id)
    db.execute(text("UPDATE cable_lines SET room_id = NULL WHERE room_id = :rid"), {"rid": room.id})
    db.delete(room)
    db.commit()
    project = db.get(Project, project_id)
    recalculate_project(db, project)
    return get_project(project_id, user, db)


@router.post("/{project_id}/rooms/{room_id}/consumers", response_model=ProjectOut)
def add_consumer(
    project_id: int, room_id: int, data: ConsumerCreate, user: Perm("projects.edit"), db: Session = Depends(get_db)
):
    ensure_project_access(db, user, project_id)
    room = db.get(Room, room_id)
    if not room or room.project_id != project_id:
        raise HTTPException(404, "Комната не найдена")
    payload = data.model_dump()
    if not payload.get("cable_length_m"):
        payload["cable_length_m"] = DEFAULT_CABLE_LENGTH.get(data.type, 8.0)
    if payload.get("material_id"):
        mat = db.get(Material, payload["material_id"])
        if mat and (not payload.get("name") or payload["name"] in ("Розетка", "Выключатель", "Освещение", "Техника")):
            payload["name"] = mat.name
    db.add(Consumer(room_id=room_id, **payload))
    db.commit()
    project = (
        db.query(Project)
        .options(selectinload(Project.rooms).selectinload(Room.consumers))
        .filter(Project.id == project_id)
        .first()
    )
    recalculate_project(db, project)
    return get_project(project_id, user, db)


@router.put("/{project_id}/consumers/{consumer_id}", response_model=ProjectOut)
def update_consumer(
    project_id: int, consumer_id: int, data: ConsumerUpdate, user: Perm("projects.edit"), db: Session = Depends(get_db)
):
    ensure_project_access(db, user, project_id)
    consumer = db.get(Consumer, consumer_id)
    if not consumer:
        raise HTTPException(404, "Точка не найдена")
    room = db.get(Room, consumer.room_id)
    if not room or room.project_id != project_id:
        raise HTTPException(404, "Точка не найдена")
    changes = data.model_dump(exclude_unset=True)
    if consumer.plan_id:
        # тип точки на плане задаётся символом — из таблицы его не меняем
        changes.pop("type", None)
        if "cable_length_m" in changes and changes.get("cable_length_auto") is not True:
            changes["cable_length_auto"] = False  # длину поправили руками — трасса её больше не трогает
        patch_plan_point(db, project_id, consumer.plan_id, changes, user.id)
    for k, v in changes.items():
        setattr(consumer, k, v)
    if consumer.plan_id:
        db.flush()
        refresh_plan_lengths(db, project_id)  # количество/«авто» влияют на длину по трассе
    db.commit()
    project = (
        db.query(Project)
        .options(selectinload(Project.rooms).selectinload(Room.consumers))
        .filter(Project.id == project_id)
        .first()
    )
    recalculate_project(db, project)
    return get_project(project_id, user, db)


@router.delete("/{project_id}/consumers/{consumer_id}", response_model=ProjectOut)
def delete_consumer(project_id: int, consumer_id: int, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    consumer = db.get(Consumer, consumer_id)
    if not consumer:
        raise HTTPException(404, "Точка не найдена")
    room = db.get(Room, consumer.room_id)
    if not room or room.project_id != project_id:
        raise HTTPException(404, "Точка не найдена")
    if consumer.plan_id:
        remove_plan_point(db, project_id, consumer.plan_id, user.id)
    db.delete(consumer)
    db.commit()
    project = (
        db.query(Project)
        .options(selectinload(Project.rooms).selectinload(Room.consumers))
        .filter(Project.id == project_id)
        .first()
    )
    recalculate_project(db, project)
    return get_project(project_id, user, db)


@router.put("/{project_id}/cable-lines/{line_id}", response_model=ProjectOut)
def update_cable_line(
    project_id: int, line_id: int, data: CableLineUpdate, user: Perm("projects.edit"), db: Session = Depends(get_db)
):
    ensure_project_access(db, user, project_id)
    line = db.get(CableLine, line_id)
    if not line or line.project_id != project_id:
        raise HTTPException(404, "Линия не найдена")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(line, k, v)
    if data.cable_type is not None:
        from app.services.electrical import terminal_from_cable
        line.terminal = terminal_from_cable(line.cable_type)
    db.commit()
    project = (
        db.query(Project)
        .options(
            selectinload(Project.rooms).selectinload(Room.consumers),
            selectinload(Project.cable_lines),
            selectinload(Project.panel_items),
            selectinload(Project.estimate_items),
        )
        .filter(Project.id == project_id)
        .first()
    )
    rebuild_estimate(db, project)
    return get_project(project_id, user, db)


@router.put("/{project_id}/panel-items/{item_id}", response_model=ProjectOut)
def update_panel_item(
    project_id: int, item_id: int, data: PanelItemUpdate, user: Perm("projects.edit"), db: Session = Depends(get_db)
):
    ensure_project_access(db, user, project_id)
    item = db.get(PanelItem, item_id)
    if not item or item.project_id != project_id:
        raise HTTPException(404, "Позиция щита не найдена")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(item, k, v)
    project = db.get(Project, project_id)
    project.panel_auto = False
    db.commit()
    project = (
        db.query(Project)
        .options(
            selectinload(Project.rooms).selectinload(Room.consumers),
            selectinload(Project.cable_lines),
            selectinload(Project.panel_items),
            selectinload(Project.estimate_items),
        )
        .filter(Project.id == project_id)
        .first()
    )
    rebuild_estimate(db, project)
    return get_project(project_id, user, db)


@router.post("/{project_id}/estimate-items", response_model=ProjectOut)
def add_estimate_item(
    project_id: int, data: EstimateItemCreate, user: Perm("projects.edit"), db: Session = Depends(get_db)
):
    ensure_project_access(db, user, project_id)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Объект не найден")
    if data.room_id is not None:
        room = db.get(Room, data.room_id)
        if not room or room.project_id != project_id:
            raise HTTPException(404, "Комната не найдена")
    if data.category == "work":
        _lock_works_manual(db, project)
    db.add(EstimateItem(project_id=project_id, is_auto=False, **data.model_dump()))
    db.commit()
    return _reload_and_rebuild_estimate(project_id, user, db)


@router.put("/{project_id}/estimate-items/{item_id}", response_model=ProjectOut)
def update_estimate_item(
    project_id: int, item_id: int, data: EstimateItemUpdate, user: Perm("projects.edit"), db: Session = Depends(get_db)
):
    ensure_project_access(db, user, project_id)
    item = db.get(EstimateItem, item_id)
    if not item or item.project_id != project_id:
        raise HTTPException(404, "Позиция не найдена")
    project = db.get(Project, project_id)
    if data.room_id is not None:
        room = db.get(Room, data.room_id)
        if not room or room.project_id != project_id:
            raise HTTPException(404, "Комната не найдена")
    if item.category == "work" or data.category == "work":
        _lock_works_manual(db, project)
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(item, k, v)
    item.is_auto = False
    db.commit()
    return _reload_and_rebuild_estimate(project_id, user, db)


@router.delete("/{project_id}/estimate-items/{item_id}", response_model=ProjectOut)
def delete_estimate_item(project_id: int, item_id: int, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    item = db.get(EstimateItem, item_id)
    if not item or item.project_id != project_id:
        raise HTTPException(404, "Позиция не найдена")
    project = db.get(Project, project_id)
    if item.category == "work":
        _lock_works_manual(db, project)
    db.delete(item)
    db.commit()
    return _reload_and_rebuild_estimate(project_id, user, db)


def _lock_works_manual(db: Session, project: Project) -> None:
    """Ручное редактирование работ: сохраняем текущие строки при пересчёте."""
    project.works_auto = False
    for w in (
        db.query(EstimateItem)
        .filter(EstimateItem.project_id == project.id, EstimateItem.category == "work")
        .all()
    ):
        if "Амортизация" in (w.name or ""):
            continue
        w.is_auto = False


def _reload_and_rebuild_estimate(project_id: int, user, db: Session):
    project = (
        db.query(Project)
        .options(
            selectinload(Project.rooms).selectinload(Room.consumers).joinedload(Consumer.material),
            selectinload(Project.cable_lines),
            selectinload(Project.panel_items),
            selectinload(Project.consumables),
            selectinload(Project.estimate_items),
        )
        .filter(Project.id == project_id)
        .first()
    )
    rebuild_estimate(db, project)
    return get_project(project_id, user, db)


@router.post("/{project_id}/panel-items", response_model=ProjectOut, status_code=201)
def add_panel_item(project_id: int, data: PanelItemCreate, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Объект не найден")
    payload = data.model_dump()
    if data.material_id:
        mat = db.get(Material, data.material_id)
        if mat:
            payload["name"] = mat.name
            payload["brand"] = mat.brand
            price = mat.price_standard
            if project.tier.value == "budget":
                price = mat.price_budget
            elif project.tier.value == "premium":
                price = mat.price_premium
            payload["unit_price"] = price
            type_cat = {
                "breaker": "Автомат",
                "rcd": "УЗО",
                "panel": "Корпус",
                "relay": "Защита",
                "terminal": "Шина",
            }
            payload["category"] = type_cat.get(mat.product_type, payload.get("category") or "Прочее")
    if not payload.get("name"):
        raise HTTPException(400, "Укажите изделие из каталога или название")
    db.add(PanelItem(project_id=project_id, **payload))
    project.panel_auto = False
    db.commit()
    project = (
        db.query(Project)
        .options(
            selectinload(Project.rooms).selectinload(Room.consumers).joinedload(Consumer.material),
            selectinload(Project.cable_lines),
            selectinload(Project.panel_items),
            selectinload(Project.consumables),
        )
        .filter(Project.id == project_id)
        .first()
    )
    rebuild_estimate(db, project)
    return get_project(project_id, user, db)


@router.delete("/{project_id}/panel-items/{item_id}", response_model=ProjectOut)
def delete_panel_item(project_id: int, item_id: int, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    item = db.get(PanelItem, item_id)
    if not item or item.project_id != project_id:
        raise HTTPException(404, "Позиция не найдена")
    db.delete(item)
    project = db.get(Project, project_id)
    project.panel_auto = False
    db.commit()
    project = (
        db.query(Project)
        .options(
            selectinload(Project.rooms).selectinload(Room.consumers).joinedload(Consumer.material),
            selectinload(Project.cable_lines),
            selectinload(Project.panel_items),
            selectinload(Project.consumables),
        )
        .filter(Project.id == project_id)
        .first()
    )
    rebuild_estimate(db, project)
    return get_project(project_id, user, db)


@router.post("/{project_id}/consumables", response_model=ProjectOut, status_code=201)
def add_consumable(project_id: int, data: ConsumableCreate, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Объект не найден")
    payload = data.model_dump()
    if data.material_id:
        mat = db.get(Material, data.material_id)
        if mat:
            payload["name"] = mat.name
            payload["unit"] = mat.unit
            price = mat.price_standard
            if project.tier.value == "budget":
                price = mat.price_budget
            elif project.tier.value == "premium":
                price = mat.price_premium
            payload["unit_price"] = price
            if mat.product_type in ("terminal", "ferrule"):
                payload["item_group"] = "terminal"
    if not payload.get("name"):
        raise HTTPException(400, "Укажите изделие из каталога или название")
    item_group = payload.get("item_group") or "consumable"
    db.add(ProjectConsumable(project_id=project_id, **payload))
    if item_group != "terminal":
        project.consumables_auto = False
    db.commit()
    project = (
        db.query(Project)
        .options(
            selectinload(Project.rooms).selectinload(Room.consumers).joinedload(Consumer.material),
            selectinload(Project.cable_lines),
            selectinload(Project.panel_items),
            selectinload(Project.consumables),
        )
        .filter(Project.id == project_id)
        .first()
    )
    rebuild_estimate(db, project)
    return get_project(project_id, user, db)


@router.put("/{project_id}/consumables/{item_id}", response_model=ProjectOut)
def update_consumable(
    project_id: int, item_id: int, data: ConsumableUpdate, user: Perm("projects.edit"), db: Session = Depends(get_db)
):
    ensure_project_access(db, user, project_id)
    item = db.get(ProjectConsumable, item_id)
    if not item or item.project_id != project_id:
        raise HTTPException(404, "Позиция не найдена")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(item, k, v)
    project = db.get(Project, project_id)
    project.consumables_auto = False
    db.commit()
    project = (
        db.query(Project)
        .options(
            selectinload(Project.rooms).selectinload(Room.consumers).joinedload(Consumer.material),
            selectinload(Project.cable_lines),
            selectinload(Project.panel_items),
            selectinload(Project.consumables),
        )
        .filter(Project.id == project_id)
        .first()
    )
    rebuild_estimate(db, project)
    return get_project(project_id, user, db)


@router.delete("/{project_id}/consumables/{item_id}", response_model=ProjectOut)
def delete_consumable(project_id: int, item_id: int, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    item = db.get(ProjectConsumable, item_id)
    if not item or item.project_id != project_id:
        raise HTTPException(404, "Позиция не найдена")
    db.delete(item)
    project = db.get(Project, project_id)
    project.consumables_auto = False
    db.commit()
    project = (
        db.query(Project)
        .options(
            selectinload(Project.rooms).selectinload(Room.consumers).joinedload(Consumer.material),
            selectinload(Project.cable_lines),
            selectinload(Project.panel_items),
            selectinload(Project.consumables),
        )
        .filter(Project.id == project_id)
        .first()
    )
    rebuild_estimate(db, project)
    return get_project(project_id, user, db)


@router.get("/{project_id}/access", response_model=list[ProjectAccessOut])
def list_project_access(project_id: int, user: Perm("projects.assign"), db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    if not db.get(Project, project_id):
        raise HTTPException(404, "Объект не найден")
    rows = (
        db.query(ProjectAccess, User)
        .join(User, User.id == ProjectAccess.user_id)
        .filter(ProjectAccess.project_id == project_id)
        .all()
    )
    return [
        ProjectAccessOut(
            id=a.id,
            project_id=a.project_id,
            user_id=a.user_id,
            username=u.username,
            full_name=u.full_name,
            granted_by=a.granted_by,
            created_at=a.created_at,
        )
        for a, u in rows
    ]


@router.put("/{project_id}/access", response_model=list[ProjectAccessOut])
def set_project_access(
    project_id: int, data: ProjectAccessUpdate, granter: Perm("projects.assign"), db: Session = Depends(get_db)
):
    ensure_project_access(db, granter, project_id)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Объект не найден")
    # состав бригады задаёт старший менеджер объекта или директор
    if not has_perm(granter, "projects.view_all") and project.manager_id not in (None, granter.id):
        raise HTTPException(403, "Состав бригады задаёт менеджер объекта")
    wanted = set(data.user_ids)
    employees = {
        u.id
        for u in db.query(User).filter(User.id.in_(wanted), User.role == UserRole.employee).all()
    } if wanted else set()
    existing = db.query(ProjectAccess).filter(ProjectAccess.project_id == project_id).all()
    existing_ids = {a.user_id for a in existing}
    added = employees - existing_ids
    for a in existing:
        if a.user_id not in employees:
            db.delete(a)
    for uid in added:
        db.add(ProjectAccess(project_id=project_id, user_id=uid, granted_by=granter.id))
    db.commit()
    from app.routers.realtime import notify, push_notification

    notify("projects", project_id=project_id)
    for uid in added:
        push_notification(
            uid,
            title="Вас добавили в бригаду",
            body=f"Объект «{project.name}» теперь в вашем кабинете",
            kind="crew",
            project_id=project_id,
        )
    return list_project_access(project_id, granter, db)


@router.post("/{project_id}/documents/{doc_type}", response_model=dict)
def generate_document(
    project_id: int, doc_type: DocumentType, user: CurrentUser, db: Session = Depends(get_db)
):
    ensure_project_access(db, user, project_id)
    if not has_perm(user, "projects.documents") and doc_type.value not in EMPLOYEE_DOC_TYPES:
        raise HTTPException(403, "Вашей роли доступны только схемы и кабельный журнал")

    project = (
        db.query(Project)
        .options(
            selectinload(Project.estimate_items),
            joinedload(Project.client),
            selectinload(Project.rooms).selectinload(Room.consumers).joinedload(Consumer.material),
            selectinload(Project.cable_lines),
            selectinload(Project.panel_items),
            selectinload(Project.consumables),
        )
        .filter(Project.id == project_id)
        .first()
    )
    if not project:
        raise HTTPException(404, "Объект не найден")

    commercial = (DocumentType.estimate, DocumentType.proposal, DocumentType.contract, DocumentType.act, DocumentType.invoice)
    if doc_type in commercial and not project.estimate_items:
        raise HTTPException(400, "Смета пустая — добавьте точки на план или в комнаты и пересчитайте объект")

    from app.models.models import CompanySettings

    company = db.query(CompanySettings).first()
    gen = DOC_GENERATORS.get(doc_type)
    if not gen and doc_type not in (DocumentType.gost_set, DocumentType.gost_set_ss, DocumentType.photo_report):
        raise HTTPException(400, "Неизвестный тип документа")
    titles = {
        DocumentType.estimate: f"Смета — {project.name}",
        DocumentType.proposal: f"Предварительное КП — {project.name}",
        DocumentType.contract: f"Договор — {project.name}",
        DocumentType.act: f"Акт — {project.name}",
        DocumentType.invoice: f"Счёт — {project.name}",
        DocumentType.panel_scheme: f"Схема щита — {project.name}",
        DocumentType.panel_scheme_weak: f"Схема слаботочного щита — {project.name}",
        DocumentType.junction_scheme: f"Расключение коробок — {project.name}",
        DocumentType.cable_journal: f"Кабельный журнал — {project.name}",
        DocumentType.gost_set: f"Рабочая документация (ГОСТ) — {project.name}",
        DocumentType.gost_set_ss: f"Рабочая документация сетей связи (ГОСТ) — {project.name}",
        DocumentType.photo_report: f"Фотоотчёт о монтаже — {project.name}",
    }
    filename = f"{doc_type.value}_{project_id}_{project.name[:20]}.pdf".replace(" ", "_")
    path = os.path.join(settings.upload_dir, "documents", filename)
    extra: dict = {}
    if doc_type in (DocumentType.gost_set, DocumentType.gost_set_ss):
        extra = _build_gost_set(db, project, ss=doc_type == DocumentType.gost_set_ss)
        path, filename = extra.pop("pdf_path"), extra.pop("pdf_name")
    elif doc_type == DocumentType.photo_report:
        from app.services.photo_report import render_pdf

        render_pdf(db, project, company, path)
    else:
        gen(project, company, path)

    doc = Document(
        project_id=project_id,
        type=doc_type,
        title=titles.get(doc_type, f"Документ — {project.name}"),
        file_path=path,
    )
    db.add(doc)
    db.commit()
    return {"id": doc.id, "title": doc.title, "url": f"/api/files/documents/{filename}", **extra}


def _archive_photo_report(db: Session, project: Project) -> None:
    """Объект завершён — фотоотчёт по точкам сохраняется PDF-документом в архиве объекта."""
    import logging

    from app.models.models import CompanySettings, Photo
    from app.services.photo_report import render_pdf

    if not db.query(Photo).filter(Photo.project_id == project.id, Photo.target.isnot(None)).first():
        return
    from datetime import datetime

    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"photo_report_{project.id}_{stamp}.pdf"
    path = os.path.join(settings.upload_dir, "documents", filename)
    try:
        render_pdf(db, project, db.query(CompanySettings).first(), path)
        db.add(Document(project_id=project.id, type=DocumentType.photo_report,
                        title=f"Фотоотчёт о монтаже — {project.name}", file_path=path))
        db.commit()
    except Exception:  # noqa: BLE001 — архивная копия не должна мешать закрыть объект
        db.rollback()
        logging.getLogger(__name__).exception("photo report archive failed for project %s", project.id)


def _build_gost_set(db: Session, project: Project, ss: bool = False) -> dict:
    """Комплект РД по ГОСТ: PDF + DXF (каждый лист — своя вкладка) в /uploads/documents.

    ss=False — ЭОМ (силовые сети), ss=True — сети связи (шкафы, кроссировка, структурная схема)."""
    import re as _re
    import tempfile

    from app.services.gost_docs import collect, collect_ss

    with tempfile.TemporaryDirectory() as tmp:
        data = collect_ss(db, project, tmp) if ss else collect(db, project, tmp)
        safe = _re.sub(r"[^\w.\-]+", "_", data["code"])
        name = f"{safe}_Комплект_{project.id}"
        base = os.path.join(settings.upload_dir, "documents", name)
        os.makedirs(os.path.dirname(base), exist_ok=True)
        try:
            if ss:
                from app.gost.ss import build_ss

                problems = build_ss(data, base)
            else:
                from app.gost.eom import build_eom

                problems = build_eom(data, base)
        except Exception as e:  # noqa: BLE001
            import logging

            logging.getLogger(__name__).exception("gost set failed for project %s", project.id)
            raise HTTPException(500, f"Не удалось собрать комплект: {e}")
    draft = not data.get("font")
    return {
        "pdf_path": base + ".pdf",
        "pdf_name": name + ".pdf",
        "dxf_url": f"/api/files/documents/{name}.dxf",
        "font_missing": draft,
        "problems": [p for p in problems if not p.startswith("ШРИФТ")][:30],
    }


# ---------------------------------------------------------------- шкафы слаботочки
def _rack_json(plan, project: Project, db: Session) -> dict:
    from app.models.models import Material
    from app.services.racks import CATALOG_TYPES, RACK_MODELS, material_spec

    overrides = (project.racks_doc or {}).get("racks", {}) if isinstance(project.racks_doc, dict) else {}
    catalog = []
    for m in (db.query(Material).filter(Material.product_type.in_(list(CATALOG_TYPES)))
              .order_by(Material.product_type, Material.name).all()):
        if m.sku and m.sku.startswith(("ШРН", "ШТК")):
            continue  # сам шкаф выбирается типоразмером
        sp = material_spec(m)
        catalog.append({"id": m.id, "name": m.name, "brand": m.brand, "sku": m.sku, **sp})

    def eq(e):
        return {"des": e.des, "kind": e.kind, "sku": e.sku, "name": e.name, "units": e.units, "u_from": e.u_from,
                "ports": e.ports, "poe_ports": e.poe_ports, "sfp": e.sfp, "power_w": e.power_w, "note": e.note,
                "hosts": [h.des or h.name for h in e.hosts], "key": e.key, "auto": e.auto,
                "customer": e.customer, "material_id": e.material_id}

    return {
        "small": plan.small,
        "models": [{"sku": m[0], "units": m[1], "name": m[2], "mount": m[3]} for m in RACK_MODELS],
        "racks": [
            {
                "id": r.id, "name": r.name, "place": r.place, "main": r.main, "kind": r.kind, "sku": r.sku,
                "model": r.model, "size_u": r.size_u, "mount": r.mount, "used_u": r.used_u, "trunk": r.trunk,
                "equipment": [eq(e) for e in r.equipment],
                "ports": [{"line": p.line, "kind": p.kind, "room": p.room, "name": p.name, "length": p.length,
                           "panel": p.panel, "panel_port": p.panel_port, "switch": p.switch,
                           "switch_port": p.switch_port} for p in r.ports],
                "links": [{"a": lk.a, "a_port": lk.a_port, "b": lk.b, "b_port": lk.b_port, "medium": lk.medium,
                           "note": lk.note} for lk in r.links],
                "outlets": [{"des": d, "name": n, "w": w} for d, n, w in r.outlets],
                "removed": r.removed,
                "override": {k: overrides.get(r.id, {}).get(k) for k in ("items", "extra", "order")
                             if overrides.get(r.id, {}).get(k)},
                "edited": bool(overrides.get(r.id, {}).get("items") or overrides.get(r.id, {}).get("extra")
                               or overrides.get(r.id, {}).get("order")),
            }
            for r in plan.racks
        ],
        "catalog": catalog,
    }


@router.get("/{project_id}/racks")
def get_racks(project_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    """Шкафы слаботочки: состав по юнитам, кроссировка, соединения, питание (тот же расчёт, что смета и РД)."""
    from app.services.racks import build_racks

    ensure_project_access(db, user, project_id)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Объект не найден")
    return _rack_json(build_racks(db, project), project, db)


@router.put("/{project_id}/racks/{rack_id}")
def update_rack(project_id: int, rack_id: str, body: dict, user: Perm("projects.edit"),
                db: Session = Depends(get_db)):
    """Правка шкафа поверх автосостава.

    name, sku — обозначение и типоразмер; items — {ключ позиции: {"remove": true, "name"} | замена:
    {"material_id" | "name", "units", "ports", "poe_ports", "sfp", "power_w"}}; extra — добавленное
    оборудование (позиция каталога или своё с customer=true); order — ключи сверху вниз; reset — к автосоставу."""
    from sqlalchemy.orm.attributes import flag_modified

    from app.services.racks import RACK_MODELS

    ensure_project_access(db, user, project_id)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Объект не найден")
    doc = dict(project.racks_doc or {})
    racks = dict(doc.get("racks") or {})
    cur = dict(racks.get(rack_id) or {})
    if "name" in body:
        name = str(body.get("name") or "").strip()[:20]
        if name:
            cur["name"] = name
        else:
            cur.pop("name", None)
    if "sku" in body:
        sku = body.get("sku") or None
        if sku and sku not in {m[0] for m in RACK_MODELS}:
            raise HTTPException(400, "Неизвестный типоразмер шкафа")
        if sku:
            cur["sku"] = sku
        else:
            cur.pop("sku", None)
    def clean_spec(v: dict) -> dict:
        out = {}
        for k in ("units", "ports", "poe_ports", "sfp"):
            if v.get(k) is not None:
                try:
                    out[k] = max(0, min(int(v[k]), 96))
                except (TypeError, ValueError):
                    raise HTTPException(400, f"Неверное значение «{k}»")
        if v.get("power_w") is not None:
            try:
                out["power_w"] = max(0.0, min(float(v["power_w"]), 5000.0))
            except (TypeError, ValueError):
                raise HTTPException(400, "Неверная мощность")
        if v.get("material_id") is not None:
            out["material_id"] = int(v["material_id"])
        name = str(v.get("name") or "").strip()[:120]
        if name:
            out["name"] = name
        return out

    if "items" in body:
        items = {}
        for k, v in (body.get("items") or {}).items():
            if not isinstance(v, dict) or len(items) >= 60:
                continue
            k = str(k)[:60]
            if v.get("remove"):
                items[k] = {"remove": True, "name": str(v.get("name") or k)[:120]}
            else:
                spec = clean_spec(v)
                if spec.get("material_id") or spec.get("name"):
                    items[k] = spec
        cur["items"] = items
    if "extra" in body:
        extra = []
        from app.services.racks import EDITABLE_KINDS

        for v in (body.get("extra") or [])[:30]:
            if not isinstance(v, dict):
                continue
            spec = clean_spec(v)
            if not (spec.get("material_id") or spec.get("name")):
                raise HTTPException(400, "Выберите позицию каталога или впишите название")
            spec["id"] = (str(v.get("id") or "") or os.urandom(4).hex())[:16]
            spec["kind"] = v.get("kind") if v.get("kind") in EDITABLE_KINDS else "other"
            spec["customer"] = bool(v.get("customer")) and not spec.get("material_id")
            extra.append(spec)
        cur["extra"] = extra
    if "order" in body:
        cur["order"] = [str(k)[:60] for k in (body.get("order") or [])][:80]
    if body.get("reset"):
        for k in ("items", "extra", "order"):
            cur.pop(k, None)
    racks[rack_id] = cur
    doc["racks"] = racks
    project.racks_doc = doc
    flag_modified(project, "racks_doc")
    recalculate_project(db, project)
    db.commit()
    return get_racks(project_id, user, db)
