"""План объекта: чтение и сохранение (с синхронизацией в «Комнаты» и пересчётом)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, Perm, ensure_project_access
from app.core.database import get_db
from app.models.models import Project
from app.models.plan import ProjectPlan
from app.routers.realtime import notify
from app.schemas.plan import PlanDoc, PlanOut, PlanSave
from app.services.estimate import recalculate_project
from app.services.plan_routing import route_plan_full
from app.services.plan_sync import current_maps, sync_plan_to_rooms

router = APIRouter(prefix="/projects", tags=["plan"])


def _empty_doc() -> PlanDoc:
    return PlanDoc(floors=[{"id": "f1", "name": "Этаж 1", "elevation": 0}])


def _out(db: Session, project_id: int, plan: ProjectPlan | None) -> PlanOut:
    rooms_map, points_map = current_maps(db, project_id)
    if plan is None:
        return PlanOut(project_id=project_id, rev=0, data=_empty_doc(), rooms_map=rooms_map, points_map=points_map)
    return PlanOut(
        project_id=project_id,
        rev=plan.rev,
        data=PlanDoc.model_validate(plan.data),
        rooms_map=rooms_map,
        points_map=points_map,
        updated_at=plan.updated_at.isoformat() if plan.updated_at else None,
    )


@router.get("/{project_id}/plan", response_model=PlanOut)
def get_plan(project_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    if not db.get(Project, project_id):
        raise HTTPException(404, "Объект не найден")
    return _out(db, project_id, db.get(ProjectPlan, project_id))


@router.put("/{project_id}/plan", response_model=PlanOut)
def save_plan(project_id: int, body: PlanSave, user: Perm("projects.edit"), db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    project = db.query(Project).filter(Project.id == project_id).with_for_update().first()
    if not project:
        raise HTTPException(404, "Объект не найден")
    plan = db.query(ProjectPlan).filter(ProjectPlan.project_id == project_id).with_for_update().first()
    current_rev = plan.rev if plan else 0
    if body.rev != current_rev:
        raise HTTPException(409, "План изменён в другом окне — загрузите свежую версию")
    try:
        sync_plan_to_rooms(db, project, body.data)
        data = body.data.model_dump(mode="json")
        if plan is None:
            plan = ProjectPlan(project_id=project_id, data=data, rev=1, updated_by=user.id)
            db.add(plan)
        else:
            plan.data = data
            plan.rev = current_rev + 1
            plan.updated_by = user.id
        db.commit()
    except Exception:
        db.rollback()
        raise
    recalculate_project(db, project)
    notify("projects", project_id=project_id)
    db.refresh(plan)
    return _out(db, project_id, plan)


@router.get("/{project_id}/plan/routes")
def get_plan_routes(project_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    """Трассы кабеля для отображения на плане: длина, группа (линия) и ломаная от щита."""
    ensure_project_access(db, user, project_id)
    if not db.get(Project, project_id):
        raise HTTPException(404, "Объект не найден")
    plan = db.get(ProjectPlan, project_id)
    if plan is None:
        return {"rev": 0, "points": {}, "boxes": []}
    routes, boxes = route_plan_full(PlanDoc.model_validate(plan.data).model_dump(mode="json"))
    return {
        "rev": plan.rev,
        "boxes": [
            {
                "id": b.id, "room": b.room, "group": b.group, "z": round(b.z, 3),
                "pos": [round(b.pos[0], 3), round(b.pos[1], 3)], "points": b.points, "manual": bool(getattr(b, "manual", False)),
            }
            for b in boxes
        ],
        "points": {
            pid: {
                "reachable": r.reachable,
                "length": r.length,
                "group": r.group,
                "path": [[round(x, 3), round(y, 3)] for x, y in r.path],
                "reason": r.reason,
                "box": r.box,
                "floors": list(getattr(r, "floors", []) or []),
                "manual": bool(getattr(r, "manual", False)),
                "legs": [
                    {"floor": f, "path": [[round(x, 3), round(y, 3)] for x, y in pts]}
                    for f, pts in (getattr(r, "legs", []) or [])
                ],
            }
            for pid, r in routes.items()
        },
    }
