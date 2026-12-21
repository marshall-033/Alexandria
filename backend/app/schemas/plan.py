"""Формат плана объекта (версия 1).

Единицы — метры, ось X вправо, ось Y вниз (как на экране). Помещение — замкнутый контур
(список вершин), его рёбра — стены. Проёмы и настенные точки привязаны к ребру помещения:
edge — номер ребра (от вершины edge к вершине edge+1), offset — расстояние вдоль ребра от его
начала. Потолочные точки — координаты x/y внутри помещения.

Формат совместим со сканом RoomPlan (1.1): стены скана превращаются в контуры помещений,
двери/окна — в проёмы на рёбрах.
"""
from __future__ import annotations

import math
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

def PlanId():
    return Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")


def Coord():
    return Field(default=None, ge=-1000, le=1000)

PlanPointType = Literal[
    "outlet", "outlet_double", "switch", "light", "appliance",
    "lan", "camera", "wifi", "access",
    "panel", "panel_weak",
]
# точки, которые не превращаются в строки «Комнаты» (щиты — источник трасс, не потребитель)
PANEL_POINT_TYPES = {"panel", "panel_weak"}

EPS = 1e-3


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlanFloor(_Strict):
    id: str = PlanId()
    name: str = Field(default="Этаж 1", max_length=60)
    elevation: float = Field(default=0, ge=-50, le=300)


class PlanRoom(_Strict):
    id: str = PlanId()
    floor: str = PlanId()
    name: str = Field(min_length=1, max_length=255)
    height: float = Field(default=2.7, ge=1.5, le=12)
    wall: float = Field(default=0.12, ge=0.03, le=1.0)
    poly: list[tuple[float, float]] = Field(min_length=3, max_length=64)

    @model_validator(mode="after")
    def _check_poly(self):
        for x, y in self.poly:
            if not (-1000 <= x <= 1000 and -1000 <= y <= 1000):
                raise ValueError(f"«{self.name}»: координата вне допустимого диапазона")
        n = len(self.poly)
        for i in range(n):
            if edge_length(self.poly, i) < 0.05:
                raise ValueError(f"«{self.name}»: стена {i + 1} короче 5 см")
        if polygon_area(self.poly) < 0.25:
            raise ValueError(f"«{self.name}»: площадь меньше 0,25 м²")
        if _self_intersects(self.poly):
            raise ValueError(f"«{self.name}»: контур пересекает сам себя")
        return self


class PlanOpening(_Strict):
    id: str = PlanId()
    room: str = PlanId()
    kind: Literal["door", "window", "opening"] = "door"
    edge: int = Field(ge=0, lt=64)
    offset: float = Field(ge=0, le=1000)
    width: float = Field(ge=0.2, le=6)
    height: float = Field(default=2.1, ge=0.2, le=5)
    sill: float = Field(default=0, ge=0, le=4)
    # сторона открывания двери: петли у начала ребра (False) или у конца (True); внутрь помещения
    hinge_end: bool = False


class PlanPoint(_Strict):
    id: str = PlanId()
    room: str = PlanId()
    type: PlanPointType
    name: Optional[str] = Field(default=None, max_length=255)
    power_w: int = Field(default=0, ge=0, le=200_000)
    qty: int = Field(default=1, ge=1, le=100)
    mount: Literal["wall", "ceiling"] = "wall"
    edge: Optional[int] = Field(default=None, ge=0, lt=64)
    offset: Optional[float] = Field(default=None, ge=0, le=1000)
    z: float = Field(default=0.3, ge=0, le=12)  # высота от чистого пола до центра изделия
    x: Optional[float] = Coord()
    y: Optional[float] = Coord()
    note: Optional[str] = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _check_mount(self):
        if self.mount == "wall" and (self.edge is None or self.offset is None):
            raise ValueError("настенной точке нужны стена и отступ")
        if self.mount == "ceiling" and (self.x is None or self.y is None):
            raise ValueError("потолочной точке нужны координаты")
        return self


class PlanRiser(_Strict):
    """Стояк (вертикальный канал) — одна точка в плане, есть на всех этажах."""
    id: str = PlanId()
    name: str = Field(default="Стояк", max_length=60)
    x: float = Field(ge=-1000, le=1000)
    y: float = Field(ge=-1000, le=1000)


class WallPos(_Strict):
    """Место на стене помещения: ребро и отступ от его начала."""
    room: str = PlanId()
    edge: int = Field(ge=0, lt=64)
    offset: float = Field(ge=0, le=1000)


class RouteOverride(_Strict):
    """Ручная правка трассы линии: обязательные точки прохода и места коробок."""
    line: str = Field(min_length=1, max_length=80)
    via: list[WallPos] = Field(default_factory=list, max_length=30)
    boxes: list[Optional[WallPos]] = Field(default_factory=list, max_length=30)


class PlanDoc(_Strict):
    version: Literal[1] = 1
    floors: list[PlanFloor] = Field(min_length=1, max_length=30)
    rooms: list[PlanRoom] = Field(default_factory=list, max_length=500)
    openings: list[PlanOpening] = Field(default_factory=list, max_length=3000)
    points: list[PlanPoint] = Field(default_factory=list, max_length=6000)
    risers: list[PlanRiser] = Field(default_factory=list, max_length=50)
    route_overrides: list[RouteOverride] = Field(default_factory=list, max_length=2000)

    @model_validator(mode="after")
    def _check_refs(self):
        ids: set[str] = set()
        for item in [*self.floors, *self.rooms, *self.openings, *self.points, *self.risers]:
            if item.id in ids:
                raise ValueError(f"повтор идентификатора {item.id}")
            ids.add(item.id)
        floors = {f.id for f in self.floors}
        rooms = {r.id: r for r in self.rooms}
        for r in self.rooms:
            if r.floor not in floors:
                raise ValueError(f"«{r.name}»: этаж не найден")
        for o in self.openings:
            room = rooms.get(o.room)
            if room is None or o.edge >= len(room.poly):
                raise ValueError("проём привязан к несуществующей стене")
            if o.offset + o.width > edge_length(room.poly, o.edge) + EPS:
                raise ValueError(f"«{room.name}»: проём выходит за стену {o.edge + 1}")
            if o.sill + o.height > room.height + EPS:
                raise ValueError(f"«{room.name}»: проём выше потолка")
        for p in self.points:
            room = rooms.get(p.room)
            if room is None:
                raise ValueError("точка привязана к несуществующему помещению")
            if p.z > room.height + EPS:
                raise ValueError(f"«{room.name}»: точка выше потолка")
            if p.mount == "wall":
                if p.edge >= len(room.poly) or p.offset > edge_length(room.poly, p.edge) + EPS:
                    raise ValueError(f"«{room.name}»: точка за пределами стены")
            elif not point_in_polygon((p.x, p.y), room.poly):
                raise ValueError(f"«{room.name}»: потолочная точка вне помещения")
        # ручные правки трасс: места на стенах должны существовать (иначе правка устарела — тихо убираем)
        def _wall_ok(w) -> bool:
            room = rooms.get(w.room) if w is not None else None
            return room is not None and w.edge < len(room.poly)
        for ov in self.route_overrides:
            ov.via = [w for w in ov.via if _wall_ok(w)]
            ov.boxes = [w if _wall_ok(w) else None for w in ov.boxes]
        self.route_overrides = [ov for ov in self.route_overrides if ov.via or any(ov.boxes)]
        return self


class PlanOut(BaseModel):
    project_id: int
    rev: int
    data: PlanDoc
    # связь элементов плана со строками «Комнат»: plan_id → id
    rooms_map: dict[str, int] = {}
    points_map: dict[str, int] = {}
    updated_at: Optional[str] = None


class PlanSave(BaseModel):
    rev: int = Field(ge=0)  # ревизия, на которой основаны правки (0 — плана ещё нет)
    data: PlanDoc


# ── геометрия ─────────────────────────────────────────────────────────────────

def edge_length(poly: list[tuple[float, float]], i: int) -> float:
    (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % len(poly)]
    return math.hypot(x2 - x1, y2 - y1)


def polygon_area(poly: list[tuple[float, float]]) -> float:
    s = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def point_in_polygon(pt: tuple[float, float], poly: list[tuple[float, float]]) -> bool:
    x, y = pt
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xi:
                inside = not inside
    return inside


def _segments_cross(a, b, c, d) -> bool:
    def orient(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if abs(v) < 1e-9 else (1 if v > 0 else -1)

    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    return o1 != o2 and o3 != o4 and 0 not in (o1, o2, o3, o4)


def _self_intersects(poly: list[tuple[float, float]]) -> bool:
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue  # соседние через замыкание
            c, d = poly[j], poly[(j + 1) % n]
            if _segments_cross(a, b, c, d):
                return True
    return False
