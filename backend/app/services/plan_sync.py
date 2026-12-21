"""Синхронизация плана объекта с таблицами «Комнаты» (rooms / consumers).

План — источник правды для помещений и точек, нарисованных на нём. Строки, созданные
из плана, помечены колонкой plan_id; помещения и точки, добавленные вручную в таблицу,
(plan_id IS NULL) синхронизация не трогает.

Обратное направление (правка/удаление строки, созданной планом, из таблицы) — через
patch_plan_*: изменение сразу вносится в документ плана, ревизия растёт.
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.models import Consumer, ConsumerType, Project, Room
from app.models.plan import ProjectPlan
from app.schemas.plan import PANEL_POINT_TYPES, PlanDoc, polygon_area
from app.services.electrical import DEFAULT_CABLE_LENGTH
from app.services.plan_routing import route_plan

POINT_TO_CONSUMER: dict[str, ConsumerType] = {
    "outlet": ConsumerType.outlet,
    "outlet_double": ConsumerType.outlet,
    "switch": ConsumerType.switch,
    "light": ConsumerType.light,
    "appliance": ConsumerType.appliance,
    "lan": ConsumerType.lan,
    "camera": ConsumerType.camera,
    "wifi": ConsumerType.wifi,
    "access": ConsumerType.access,
}

POINT_LABELS: dict[str, str] = {
    "outlet": "Розетка",
    "outlet_double": "Розетка двойная",
    "switch": "Выключатель",
    "light": "Светильник",
    "appliance": "Техника",
    "lan": "Розетка RJ-45",
    "camera": "IP-камера",
    "wifi": "Точка доступа Wi-Fi",
    "access": "Точка СКУД",
    "panel": "Щит",
    "panel_weak": "Слаботочный шкаф",
}


def point_name(p) -> str:
    return (p.name or "").strip() or POINT_LABELS.get(p.type, "Точка")


def _null_cable_room_refs(db: Session, room_ids: list[int]) -> None:
    """cable_lines.room_id без ON DELETE — отвязываем, иначе удаление комнаты упадёт на FK."""
    if room_ids:
        db.execute(
            text("UPDATE cable_lines SET room_id = NULL WHERE room_id = ANY(:ids)"),
            {"ids": room_ids},
        )


def sync_plan_to_rooms(db: Session, project: Project, doc: PlanDoc) -> tuple[dict[str, int], dict[str, int]]:
    """Приводит rooms/consumers объекта в соответствие с планом. Без commit.

    Возвращает (rooms_map, points_map): plan_id → id строки.
    """
    linked_rooms: dict[str, Room] = {
        r.plan_id: r
        for r in db.query(Room).filter(Room.project_id == project.id, Room.plan_id.isnot(None))
    }
    manual_max = max(
        (r.sort_order for r in db.query(Room).filter(Room.project_id == project.id, Room.plan_id.is_(None))),
        default=-1,
    )

    rooms_map: dict[str, int] = {}
    for idx, pr in enumerate(doc.rooms):
        room = linked_rooms.pop(pr.id, None)
        area = round(polygon_area(pr.poly), 1)
        if room is None:
            room = Room(project_id=project.id, plan_id=pr.id, name=pr.name)
            db.add(room)
        room.name = pr.name
        room.area_m2 = area
        room.sort_order = manual_max + 1 + idx
        db.flush()
        rooms_map[pr.id] = room.id

    # помещения, удалённые с плана
    stale_rooms = list(linked_rooms.values())
    _null_cable_room_refs(db, [r.id for r in stale_rooms])
    for r in stale_rooms:
        db.delete(r)  # точки уходят каскадом (delete-orphan)
    db.flush()

    linked_points: dict[str, Consumer] = {
        c.plan_id: c
        for c in db.query(Consumer)
        .join(Room, Consumer.room_id == Room.id)
        .filter(Room.project_id == project.id, Consumer.plan_id.isnot(None))
    }
    points_map: dict[str, int] = {}
    for p in doc.points:
        if p.type in PANEL_POINT_TYPES:
            continue
        ctype = POINT_TO_CONSUMER[p.type]
        c = linked_points.pop(p.id, None)
        if c is None:
            c = Consumer(
                plan_id=p.id,
                room_id=rooms_map[p.room],
                type=ctype,
                name=point_name(p),
                cable_length_m=DEFAULT_CABLE_LENGTH.get(ctype, 8.0),
            )
            db.add(c)
        elif c.type != ctype:
            c.material_id = None  # изделие другого вида — подбор по каталогу заново
        c.room_id = rooms_map[p.room]
        c.type = ctype
        c.name = point_name(p)
        c.power_w = p.power_w
        c.quantity = p.qty
        db.flush()
        points_map[p.id] = c.id
    for c in linked_points.values():
        db.delete(c)
    db.flush()
    apply_routes(db, project.id, doc)
    return rooms_map, points_map


def apply_routes(db: Session, project_id: int, doc: PlanDoc) -> None:
    """Длины кабеля точек плана — по трассам от щита. Без commit.

    Ручные длины (cable_length_auto=False) не трогаем. Точка без пути (нет щита, другой этаж)
    получает типовую длину по виду точки — как до появления трасс.
    """
    routes = route_plan(doc.model_dump(mode="json"))
    consumers = (
        db.query(Consumer)
        .join(Room, Consumer.room_id == Room.id)
        .filter(Room.project_id == project_id, Consumer.plan_id.isnot(None))
        .all()
    )
    for c in consumers:
        r = routes.get(c.plan_id)
        c.junction_box = r.box if r is not None and r.reachable else None
        c.plan_line = r.group if r is not None and r.reachable else None
        if c.cable_length_auto is False:
            continue
        if r is not None and r.reachable and r.length is not None:
            # в журнале длина строки = cable_length_m × quantity, а трасса уже посчитана на все qty
            c.cable_length_m = round(r.length / max(c.quantity or 1, 1), 2)
        else:
            c.cable_length_m = DEFAULT_CABLE_LENGTH.get(c.type, 8.0)
    db.flush()


def refresh_plan_lengths(db: Session, project_id: int) -> None:
    plan = db.get(ProjectPlan, project_id)
    if plan is not None:
        apply_routes(db, project_id, PlanDoc.model_validate(plan.data))


def current_maps(db: Session, project_id: int) -> tuple[dict[str, int], dict[str, int]]:
    rooms = {
        r.plan_id: r.id
        for r in db.query(Room).filter(Room.project_id == project_id, Room.plan_id.isnot(None))
    }
    points = {
        c.plan_id: c.id
        for c in db.query(Consumer)
        .join(Room, Consumer.room_id == Room.id)
        .filter(Room.project_id == project_id, Consumer.plan_id.isnot(None))
    }
    return rooms, points


def _load_plan_for_update(db: Session, project_id: int) -> ProjectPlan | None:
    return (
        db.query(ProjectPlan)
        .filter(ProjectPlan.project_id == project_id)
        .with_for_update()
        .first()
    )


def _store(plan: ProjectPlan, doc: dict, user_id: int | None) -> None:
    # пересобираем через схему: правка из таблицы не должна сломать документ
    plan.data = PlanDoc.model_validate(doc).model_dump(mode="json")
    plan.rev = (plan.rev or 0) + 1
    plan.updated_by = user_id


def patch_plan_point(db: Session, project_id: int, plan_id: str, fields: dict, user_id: int | None) -> None:
    """Правка точки из таблицы «Комнаты» → в документ плана (name, power_w, qty)."""
    plan = _load_plan_for_update(db, project_id)
    if plan is None:
        return
    doc = dict(plan.data)
    points = [dict(p) for p in doc.get("points", [])]
    for p in points:
        if p.get("id") == plan_id:
            if "name" in fields:
                p["name"] = fields["name"]
            if "power_w" in fields and fields["power_w"] is not None:
                p["power_w"] = fields["power_w"]
            if "quantity" in fields and fields["quantity"] is not None:
                p["qty"] = fields["quantity"]
            break
    else:
        return
    doc["points"] = points
    _store(plan, doc, user_id)


def remove_plan_point(db: Session, project_id: int, plan_id: str, user_id: int | None) -> None:
    plan = _load_plan_for_update(db, project_id)
    if plan is None:
        return
    doc = dict(plan.data)
    pts = doc.get("points", [])
    keep = [p for p in pts if p.get("id") != plan_id]
    if len(keep) == len(pts):
        return
    doc["points"] = keep
    _store(plan, doc, user_id)


def remove_plan_room(db: Session, project_id: int, plan_id: str, user_id: int | None) -> None:
    plan = _load_plan_for_update(db, project_id)
    if plan is None:
        return
    doc = dict(plan.data)
    if not any(r.get("id") == plan_id for r in doc.get("rooms", [])):
        return
    doc["rooms"] = [r for r in doc["rooms"] if r.get("id") != plan_id]
    doc["openings"] = [o for o in doc.get("openings", []) if o.get("room") != plan_id]
    doc["points"] = [p for p in doc.get("points", []) if p.get("room") != plan_id]
    _store(plan, doc, user_id)


def rename_plan_room(db: Session, project_id: int, plan_id: str, name: str, user_id: int | None) -> None:
    """Переименование помещения на плане (из вкладки «Комнаты»), чтобы синхронизация не вернула старое имя."""
    plan = _load_plan_for_update(db, project_id)
    if not plan:
        return
    doc = dict(plan.data or {})
    rooms = [dict(r) for r in doc.get("rooms", [])]
    changed = False
    for r in rooms:
        if r.get("id") == plan_id and r.get("name") != name:
            r["name"] = name
            changed = True
    if changed:
        doc["rooms"] = rooms
        _store(plan, doc, user_id)
