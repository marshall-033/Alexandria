"""Автотрассы скрытой проводки по плану объекта (упрощённые правила, стандартная библиотека).

Метры, X вправо, Y вниз. Горизонтальные участки — по стенам в зоне под потолком,
опуски — строго над точкой, переходы между помещениями — через двери/проёмы или общую стену.
Розетки и свет помещения — линии с одной точкой входа; слаботочка — «звездой» от шкафа.
Используется в plan_sync.apply_routes (длины в смету) и GET /projects/{id}/plan/routes.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from typing import Any

POWER_TYPES = {"outlet", "outlet_double", "switch", "light", "appliance"}
LIGHT_LINE_MAX_W = 1500.0  # нагрузка одной линии освещения (C10, ВВГнг 3×1,5) с запасом
NET_TYPES = {"lan", "camera", "wifi", "access"}
SOURCE_TYPES = {"panel", "panel_weak"}

_EPS = 1e-9


@dataclass
class RoutingParams:
    ceiling_offset: float = 0.15
    panel_reserve: float = 0.5
    point_reserve: float = 0.3
    box_max_points: int = 6


@dataclass
class PointRoute:
    point_id: str
    reachable: bool
    length: float | None
    group: str | None
    path: list[tuple[float, float]]
    reason: str | None
    box: str | None = None
    floors: list[str] = field(default_factory=list)  # этажи трассы по порядку (через стояки)
    manual: bool = False  # к линии применена ручная правка трассы
    legs: list[tuple[str, list[tuple[float, float]]]] = field(default_factory=list)  # ломаная по этажам
    src: str | None = None  # id щита / шкафа, к которому идёт трасса (слаботочка: ближайший шкаф)


@dataclass
class JunctionBox:
    id: str
    room: str
    group: str
    edge: int
    offset: float
    z: float
    pos: tuple[float, float]
    points: list[str]
    manual: bool = False  # место коробки задано вручную


# ---------------------------------------------------------------------------
# Basic geometry helpers
# ---------------------------------------------------------------------------

def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _clamp(value: float, lo: float, hi: float) -> float:
    if value < lo:
        return lo
    if value > hi:
        return hi
    return value


def _poly(poly: Any) -> list[tuple[float, float]]:
    return [(float(p[0]), float(p[1])) for p in poly]


def _edge_len(poly: list[tuple[float, float]], edge: int) -> float:
    n = len(poly)
    if n < 2:
        return 0.0
    a = poly[edge % n]
    b = poly[(edge + 1) % n]
    return _dist(a, b)


def perimeter(poly: Any) -> float:
    pts = _poly(poly)
    n = len(pts)
    if n < 2:
        return 0.0
    total = 0.0
    for i in range(n):
        total += _dist(pts[i], pts[(i + 1) % n])
    return total


def edge_pos(poly: Any, edge: int, offset: float) -> tuple[float, float]:
    pts = _poly(poly)
    n = len(pts)
    if n == 0:
        return (0.0, 0.0)
    edge = int(edge) % n
    a = pts[edge]
    b = pts[(edge + 1) % n]
    length = _dist(a, b)
    if length <= _EPS:
        return a
    off = _clamp(float(offset), 0.0, length)
    t = off / length
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def perimeter_coord(poly: Any, edge: int, offset: float) -> float:
    pts = _poly(poly)
    n = len(pts)
    if n == 0:
        return 0.0
    edge = int(edge) % n
    s = 0.0
    for i in range(edge):
        s += _edge_len(pts, i)
    length = _edge_len(pts, edge)
    return s + _clamp(float(offset), 0.0, length)


def perimeter_distance(poly: Any, s1: float, s2: float) -> float:
    total = perimeter(poly)
    if total <= _EPS:
        return 0.0
    d = abs(float(s1) - float(s2)) % total
    return min(d, total - d)


def project_to_perimeter(poly: Any, point: tuple[float, float]) -> tuple[int, float]:
    pts = _poly(poly)
    n = len(pts)
    if n == 0:
        return (0, 0.0)
    px, py = float(point[0]), float(point[1])
    best_edge = 0
    best_offset = 0.0
    best_dist = float("inf")
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        l2 = dx * dx + dy * dy
        length = math.sqrt(l2)
        if l2 <= _EPS * _EPS:
            proj = a
            t = 0.0
        else:
            t = ((px - a[0]) * dx + (py - a[1]) * dy) / l2
            t = _clamp(t, 0.0, 1.0)
            proj = (a[0] + dx * t, a[1] + dy * t)
        d = _dist((px, py), proj)
        if d < best_dist - _EPS:
            best_dist = d
            best_edge = i
            best_offset = t * length
    return (best_edge, best_offset)


def _prefix(poly: list[tuple[float, float]]) -> list[float]:
    n = len(poly)
    pref = [0.0]
    for i in range(n):
        pref.append(pref[-1] + _edge_len(poly, i))
    return pref


def _point_at_s(poly: list[tuple[float, float]], s: float) -> tuple[float, float]:
    n = len(poly)
    if n == 0:
        return (0.0, 0.0)
    pref = _prefix(poly)
    total = pref[-1]
    if total <= _EPS:
        return poly[0]
    s = _clamp(float(s), 0.0, total)
    if s >= total - _EPS:
        return poly[0]
    for i in range(n):
        if s <= pref[i + 1] + _EPS:
            return edge_pos(poly, i, s - pref[i])
    return poly[0]


def _perimeter_walk(poly: Any, s1: float, s2: float) -> list[tuple[float, float]]:
    """Polyline along the perimeter from s1 to s2 taking the shorter way."""
    pts = _poly(poly)
    n = len(pts)
    if n == 0:
        return []
    pref = _prefix(pts)
    total = pref[-1]
    if total <= _EPS:
        return [pts[0]]
    s1 = _clamp(float(s1), 0.0, total)
    s2 = _clamp(float(s2), 0.0, total)
    if abs(s1 - s2) <= _EPS:
        return [_point_at_s(pts, s1)]

    forward_arc = (s2 - s1) % total
    result: list[tuple[float, float]] = [_point_at_s(pts, s1)]

    if forward_arc <= total / 2.0 + _EPS:
        end = s2 if s2 >= s1 - _EPS else s2 + total
        vertices: list[tuple[float, tuple[float, float]]] = []
        for i in range(n):
            c = pref[i]
            if c <= s1 + _EPS:
                c += total
            if s1 + _EPS < c < end - _EPS:
                vertices.append((c, pts[i]))
        vertices.sort(key=lambda item: item[0])
        result.extend(p for _, p in vertices)
    else:
        end = s2 if s2 <= s1 + _EPS else s2 - total
        vertices = []
        for i in range(n):
            c = pref[i]
            if c >= s1 - _EPS:
                c -= total
            if end + _EPS < c < s1 - _EPS:
                vertices.append((c, pts[i]))
        vertices.sort(key=lambda item: item[0], reverse=True)
        result.extend(p for _, p in vertices)

    result.append(_point_at_s(pts, s2))
    return result


def _dist_point_segment(p: tuple[float, float], a: tuple[float, float],
                        b: tuple[float, float]) -> float:
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= _EPS * _EPS:
        return _dist(p, a)
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2
    t = _clamp(t, 0.0, 1.0)
    proj = (a[0] + dx * t, a[1] + dy * t)
    return _dist(p, proj)


# ---------------------------------------------------------------------------
# Transitions between rooms
# ---------------------------------------------------------------------------

def _nearest_edge(poly: list[tuple[float, float]],
                  point: tuple[float, float]) -> tuple[float, int]:
    n = len(poly)
    best_d = float("inf")
    best_e = 0
    for i in range(n):
        d = _dist_point_segment(point, poly[i], poly[(i + 1) % n])
        if d < best_d - _EPS:
            best_d = d
            best_e = i
    return best_d, best_e


def _shared_overlap(a_poly: list[tuple[float, float]], ea: int,
                    b_poly: list[tuple[float, float]], eb: int,
                    threshold: float) -> tuple[float, float, tuple[float, float]] | None:
    a1 = a_poly[ea]
    a2 = a_poly[(ea + 1) % len(a_poly)]
    b1 = b_poly[eb]
    b2 = b_poly[(eb + 1) % len(b_poly)]
    dax = a2[0] - a1[0]
    day = a2[1] - a1[1]
    dbx = b2[0] - b1[0]
    dby = b2[1] - b1[1]
    la = math.hypot(dax, day)
    lb = math.hypot(dbx, dby)
    if la <= _EPS or lb <= _EPS:
        return None
    cross = abs(dax * dby - day * dbx) / (la * lb)
    if cross > math.sin(math.radians(1.0)):
        return None
    perp = abs(dax * (b1[1] - a1[1]) - day * (b1[0] - a1[0])) / la
    if perp > threshold + _EPS:
        return None

    def param(p: tuple[float, float]) -> float:
        return ((p[0] - a1[0]) * dax + (p[1] - a1[1]) * day) / (la * la)

    t1 = param(b1)
    t2 = param(b2)
    lo = max(0.0, min(t1, t2))
    hi = min(1.0, max(t1, t2))
    overlap = (hi - lo) * la
    if overlap < 0.2 - _EPS:
        return None
    tm = (lo + hi) / 2.0
    mid = (a1[0] + dax * tm, a1[1] + day * tm)
    return (overlap, tm, mid)


def _bbox_gap(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    """Зазор между габаритными прямоугольниками контуров (0 — пересекаются/касаются)."""
    if not a or not b:
        return float("inf")
    ax0, ax1 = min(p[0] for p in a), max(p[0] for p in a)
    ay0, ay1 = min(p[1] for p in a), max(p[1] for p in a)
    bx0, bx1 = min(p[0] for p in b), max(p[0] for p in b)
    by0, by1 = min(p[1] for p in b), max(p[1] for p in b)
    dx = max(0.0, bx0 - ax1, ax0 - bx1)
    dy = max(0.0, by0 - ay1, ay0 - by1)
    return math.hypot(dx, dy)


def _compute_transitions(rooms: list[dict[str, Any]],
                         openings: list[dict[str, Any]],
                         poly_by_id: dict[str, list[tuple[float, float]]]) -> list[
        tuple[str, int, float, str, int, float, float]]:
    room_by_id = {r["id"]: r for r in rooms}
    transitions: list[tuple[str, int, float, str, int, float, float]] = []
    door_pairs: set[frozenset[str]] = set()

    # 4a: doors / openings
    for a in rooms:
        a_id = a["id"]
        a_poly = poly_by_id[a_id]
        a_wall = float(a.get("wall", 0.12))
        for op in openings:
            if op.get("room") != a_id:
                continue
            if op.get("kind") not in ("door", "opening"):
                continue
            if op.get("edge") is None:
                continue
            a_edge = int(op["edge"])
            if a_edge < 0 or a_edge >= len(a_poly):
                continue
            offset = float(op.get("offset") or 0.0)
            width = float(op.get("width") or 0.0)
            centre_off = offset + width / 2.0
            centre = edge_pos(a_poly, a_edge, centre_off)
            for b in rooms:
                if b is a or b.get("floor") != a.get("floor"):
                    continue
                b_id = b["id"]
                b_poly = poly_by_id[b_id]
                b_wall = float(b.get("wall", 0.12))
                threshold = max(a_wall, b_wall) + 0.05
                d, _ = _nearest_edge(b_poly, centre)
                if d > threshold + _EPS:
                    continue
                b_edge, b_off = project_to_perimeter(b_poly, centre)
                b_pos = edge_pos(b_poly, b_edge, b_off)
                cost = _dist(centre, b_pos)
                transitions.append((a_id, a_edge, centre_off, b_id, b_edge, b_off, cost))
                door_pairs.add(frozenset((a_id, b_id)))

    # 4b: shared wall (drilling), only when no door connects the pair
    for i in range(len(rooms)):
        a = rooms[i]
        a_id = a["id"]
        a_poly = poly_by_id[a_id]
        a_wall = float(a.get("wall", 0.12))
        for j in range(i + 1, len(rooms)):
            b = rooms[j]
            if b.get("floor") != a.get("floor"):
                continue
            b_id = b["id"]
            if frozenset((a_id, b_id)) in door_pairs:
                continue
            b_poly = poly_by_id[b_id]
            b_wall = float(b.get("wall", 0.12))
            threshold = max(a_wall, b_wall) + 0.05
            if _bbox_gap(a_poly, b_poly) > threshold:
                continue  # помещения далеко друг от друга — пары стен не перебираем
            best: tuple[float, int, int, float, tuple[float, float]] | None = None
            for ea in range(len(a_poly)):
                for eb in range(len(b_poly)):
                    res = _shared_overlap(a_poly, ea, b_poly, eb, threshold)
                    if res is None:
                        continue
                    overlap, tm, mid = res
                    if best is None or overlap > best[0] + _EPS:
                        best = (overlap, ea, eb, tm, mid)
            if best is None:
                continue
            _, ea, _, tm, mid = best
            b_edge, b_off = project_to_perimeter(b_poly, mid)
            b_pos = edge_pos(b_poly, b_edge, b_off)
            cost = _dist(mid, b_pos)
            a_off = tm * _edge_len(a_poly, ea)
            transitions.append((a_id, ea, a_off, b_id, b_edge, b_off, cost))

    return transitions


# ---------------------------------------------------------------------------
# Graph
# ---------------------------------------------------------------------------

def _point_in_polygon(pt: tuple[float, float], poly: list[tuple[float, float]]) -> bool:
    x, y = pt
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


# ---------------------------------------------------------------------------
# Graph: одна сеть на все этажи, этажи связаны стояками
# ---------------------------------------------------------------------------

# точка трассы с этажом: (x, y, floor_id)
_P3 = tuple[float, float, str]


class _Node:
    __slots__ = ("room", "edge", "offset", "s", "pos", "floor")

    def __init__(self, room: str, edge: int, offset: float, s: float,
                 pos: tuple[float, float], floor: str) -> None:
        self.room = room
        self.edge = edge
        self.offset = offset
        self.s = s
        self.pos = pos
        self.floor = floor


class _Run:
    """Кратчайшие пути от одного узла до всех."""

    def __init__(self, dist: list[float], paths: list[list[_P3] | None]) -> None:
        self.dist = dist
        self.paths = paths


class _Graph:
    def __init__(self, rooms: list[dict[str, Any]], openings: list[dict[str, Any]],
                 poly_by_id: dict[str, list[tuple[float, float]]],
                 floors: list[dict[str, Any]], risers: list[dict[str, Any]]) -> None:
        self.poly_by_id = poly_by_id
        self.floor_of = {r["id"]: str(r.get("floor")) for r in rooms}
        self.nodes: list[_Node] = []
        self._index: dict[tuple[str, int, float], int] = {}
        self.by_room: dict[str, list[int]] = {}
        self._runs: dict[int, _Run] = {}
        self._extra: list[tuple[int, int, float, list[_P3]]] = []

        for a_id, a_edge, a_off, b_id, b_edge, b_off, cost in _compute_transitions(rooms, openings, poly_by_id):
            u = self.node(a_id, a_edge, a_off)
            v = self.node(b_id, b_edge, b_off)
            pu, pv = self.nodes[u], self.nodes[v]
            self._extra.append((u, v, cost, [(*pu.pos, pu.floor), (*pv.pos, pv.floor)]))

        # стояки: на каждом этаже — узел на стене помещения, где стоит стояк, + подход к стояку
        elev = {str(f.get("id")): float(f.get("elevation") or 0.0) for f in floors}
        for riser in risers:
            try:
                rx, ry = float(riser["x"]), float(riser["y"])
            except (KeyError, TypeError, ValueError):
                continue
            stops: list[tuple[int, float, str]] = []  # (узел, подход от стены, этаж)
            for f_id in elev:
                room_id = self._riser_room(rooms, f_id, (rx, ry))
                if room_id is None:
                    continue
                poly = poly_by_id[room_id]
                edge, off = project_to_perimeter(poly, (rx, ry))
                idx = self.node(room_id, edge, off)
                stops.append((idx, _dist((rx, ry), self.nodes[idx].pos), f_id))
            for i in range(len(stops)):
                for j in range(i + 1, len(stops)):
                    (u, ru, fu), (v, rv, fv) = stops[i], stops[j]
                    cost = ru + abs(elev[fu] - elev[fv]) + rv
                    pu, pv = self.nodes[u].pos, self.nodes[v].pos
                    self._extra.append((u, v, cost, [(*pu, fu), (rx, ry, fu), (rx, ry, fv), (*pv, fv)]))

    def _riser_room(self, rooms: list[dict[str, Any]], floor_id: str,
                    pt: tuple[float, float]) -> str | None:
        on_floor = [r for r in rooms if str(r.get("floor")) == floor_id and len(self.poly_by_id[r["id"]]) >= 3]
        for r in on_floor:
            if _point_in_polygon(pt, self.poly_by_id[r["id"]]):
                return r["id"]
        best, best_d = None, 1.0 + _EPS
        for r in on_floor:
            poly = self.poly_by_id[r["id"]]
            e, off = project_to_perimeter(poly, pt)
            d = _dist(pt, edge_pos(poly, e, off))
            if d <= best_d:
                best, best_d = r["id"], d
        return best

    def node(self, room: str, edge: int, offset: float) -> int:
        """Узел на стене помещения (создаётся при первом обращении; до первого расчёта путей)."""
        poly = self.poly_by_id[room]
        edge = int(edge) % len(poly)
        off = _clamp(float(offset), 0.0, _edge_len(poly, edge))
        key = (room, edge, round(off, 9))
        if key in self._index:
            return self._index[key]
        idx = len(self.nodes)
        self.nodes.append(_Node(room, edge, off, perimeter_coord(poly, edge, off),
                                edge_pos(poly, edge, off), self.floor_of.get(room, "")))
        self._index[key] = idx
        self.by_room.setdefault(room, []).append(idx)
        self._adj = None
        return idx

    def _adjacency(self) -> list[list[tuple[int, float, list[_P3]]]]:
        if getattr(self, "_adj", None) is not None:
            return self._adj
        adj: list[list[tuple[int, float, list[_P3]]]] = [[] for _ in self.nodes]
        for room, idxs in self.by_room.items():
            poly = self.poly_by_id[room]
            f = self.floor_of.get(room, "")
            for ii in range(len(idxs)):
                for jj in range(ii + 1, len(idxs)):
                    u, v = idxs[ii], idxs[jj]
                    w = perimeter_distance(poly, self.nodes[u].s, self.nodes[v].s)
                    walk = [(x, y, f) for x, y in _perimeter_walk(poly, self.nodes[u].s, self.nodes[v].s)]
                    adj[u].append((v, w, walk))
                    adj[v].append((u, w, list(reversed(walk))))
        for u, v, cost, pts in self._extra:
            adj[u].append((v, cost, pts))
            adj[v].append((u, cost, list(reversed(pts))))
        self._adj = adj
        self._runs = {}
        return adj

    def run(self, src: int) -> _Run:
        adj = self._adjacency()
        if src in self._runs:
            return self._runs[src]
        n = len(self.nodes)
        dist = [float("inf")] * n
        paths: list[list[_P3] | None] = [None] * n
        dist[src] = 0.0
        sn = self.nodes[src]
        paths[src] = [(*sn.pos, sn.floor)]
        heap: list[tuple[float, int]] = [(0.0, src)]
        while heap:
            d, u = heapq.heappop(heap)
            if d > dist[u] + _EPS:
                continue
            base = paths[u]
            for v, w, suffix in adj[u]:
                nd = d + w
                if nd < dist[v] - _EPS:
                    dist[v] = nd
                    paths[v] = base + suffix[1:]
                    heapq.heappush(heap, (nd, v))
        out = _Run(dist, paths)
        self._runs[src] = out
        return out

    def to_spot(self, run: _Run, room: str, s: float) -> tuple[float, list[_P3] | None]:
        """Кратчайший путь от начала run до места s на периметре помещения."""
        poly = self.poly_by_id.get(room)
        best_d, best_i = float("inf"), None
        for idx in self.by_room.get(room, []):
            if run.dist[idx] == float("inf"):
                continue
            d = run.dist[idx] + perimeter_distance(poly, self.nodes[idx].s, s)
            if d < best_d - _EPS:
                best_d, best_i = d, idx
        if best_i is None:
            return float("inf"), None
        f = self.floor_of.get(room, "")
        walk = [(x, y, f) for x, y in _perimeter_walk(poly, self.nodes[best_i].s, s)]
        return best_d, list(run.paths[best_i]) + walk[1:]


class _Chain:
    """Путь от источника через обязательные точки трассы (ручная правка) — до последней из них."""

    def __init__(self, graph: _Graph, src: int, via: list[int]) -> None:
        self.graph = graph
        self.length = 0.0
        node = src
        first = graph.nodes[src]
        self.path: list[_P3] = [(*first.pos, first.floor)]
        for w in via:
            run = graph.run(node)
            d = run.dist[w]
            if d == float("inf"):
                continue  # недостижимая точка трассы — пропускаем, линию не ломаем
            self.length += d
            self.path += run.paths[w][1:]
            node = w
        self.run = graph.run(node)

    def to_spot(self, room: str, s: float) -> tuple[float, list[_P3] | None]:
        d, path = self.graph.to_spot(self.run, room, s)
        if path is None:
            return float("inf"), None
        return self.length + d, self.path + path[1:]


def _walk3(poly: list[tuple[float, float]], s1: float, s2: float, floor: str) -> list[_P3]:
    return [(x, y, floor) for x, y in _perimeter_walk(poly, s1, s2)]


def _finish_path(path3: list[_P3], info: dict[str, Any]) -> tuple[list[tuple[float, float]], list[str], list[tuple[str, list[tuple[float, float]]]]]:
    pts = list(path3)
    if info["is_ceiling"] and pts:
        xy = (float(info["x"]), float(info["y"]), pts[-1][2])
        if pts[-1] != xy:
            pts.append(xy)
    flat = [(float(x), float(y)) for x, y, _ in pts]
    floors: list[str] = []
    legs: list[tuple[str, list[tuple[float, float]]]] = []
    for x, y, f in pts:
        if not legs or legs[-1][0] != f:
            legs.append((f, []))
            if f not in floors:
                floors.append(f)
        legs[-1][1].append((float(x), float(y)))
    return flat, floors, legs


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def _room_height(room: dict[str, Any]) -> float:
    value = room.get("height")
    return 2.7 if value is None else float(value)


def _source_valid(src: dict[str, Any] | None,
                  room_by_id: dict[str, dict[str, Any]],
                  poly_by_id: dict[str, list[tuple[float, float]]]) -> bool:
    if src is None:
        return False
    room_id = src.get("room")
    if room_id not in room_by_id:
        return False
    if src.get("edge") is None or src.get("offset") is None:
        return False
    poly = poly_by_id.get(room_id, [])
    if len(poly) < 2:
        return False
    edge = int(src["edge"])
    return 0 <= edge < len(poly)


def _first(points: list[dict[str, Any]], type_name: str) -> dict[str, Any] | None:
    for p in points:
        if p.get("type") == type_name:
            return p
    return None


def _make_info(point: dict[str, Any], room: dict[str, Any] | None,
               poly_by_id: dict[str, list[tuple[float, float]]],
               params: RoutingParams, doc_index: int) -> dict[str, Any]:
    """Геометрия точки: место примыкания на стене (s) и участок от зоны под потолком до точки."""
    room_id = point.get("room")
    info: dict[str, Any] = {
        "point": point, "id": str(point.get("id")), "type": point.get("type"), "room": room_id,
        "qty": int(point.get("qty") or 1), "doc_index": doc_index,
        "is_ceiling": point.get("mount", "wall") == "ceiling",
        "attach_edge": None, "attach_offset": None, "s": None, "point_part": None,
        "x": None, "y": None, "ok": False,
    }
    poly = poly_by_id.get(room_id)
    if room is None or poly is None or len(poly) < 2:
        return info
    if info["is_ceiling"]:
        if point.get("x") is None or point.get("y") is None:
            return info
        x, y = float(point["x"]), float(point["y"])
        edge, offset = project_to_perimeter(poly, (x, y))
        info.update(x=x, y=y, point_part=params.ceiling_offset + _dist((x, y), edge_pos(poly, edge, offset)))
    else:
        if point.get("edge") is None or point.get("offset") is None:
            return info
        edge = int(point["edge"])
        if edge < 0 or edge >= len(poly):
            return info
        offset = _clamp(float(point["offset"]), 0.0, _edge_len(poly, edge))
        under = _room_height(room) - params.ceiling_offset
        info["point_part"] = abs(under - float(point.get("z") or 0.0))
    info.update(attach_edge=edge, attach_offset=offset, s=perimeter_coord(poly, edge, offset), ok=True)
    return info


def _group_name(info: dict[str, Any]) -> str:
    room_id = info["room"]
    t = info["type"]
    if t in ("light", "switch"):
        group = "light"
    elif t in ("outlet", "outlet_double"):
        group = "socket"
    elif t == "appliance":
        group = "appl:" + str(info["id"])
    else:
        group = "other"
    return f"{room_id}:{group}"


def _wall_spot(w: Any, poly_by_id: dict[str, list[tuple[float, float]]]) -> tuple[str, int, float] | None:
    """Место на стене из ручной правки {room, edge, offset} или None, если оно устарело."""
    if not isinstance(w, dict):
        return None
    room = w.get("room")
    poly = poly_by_id.get(room)
    try:
        edge = int(w.get("edge"))
        offset = float(w.get("offset") or 0.0)
    except (TypeError, ValueError):
        return None
    if poly is None or len(poly) < 2 or edge < 0 or edge >= len(poly):
        return None
    return room, edge, _clamp(offset, 0.0, _edge_len(poly, edge))


def route_plan_full(doc: dict, params: RoutingParams | None = None
                    ) -> tuple[dict[str, PointRoute], list[JunctionBox]]:
    """Трассы всех точек (кроме щитов) и распаечные коробки (по порядку номеров)."""
    if params is None:
        params = RoutingParams()

    rooms = list(doc.get("rooms") or [])
    points = list(doc.get("points") or [])
    openings = list(doc.get("openings") or [])
    room_by_id = {r["id"]: r for r in rooms}
    poly_by_id = {r["id"]: _poly(r.get("poly") or []) for r in rooms}

    # ручные правки: линия → точки трассы и места коробок
    overrides: dict[str, dict[str, Any]] = {}
    for ov in doc.get("route_overrides") or []:
        if not isinstance(ov, dict) or not ov.get("line"):
            continue
        via = [w for w in (_wall_spot(v, poly_by_id) for v in ov.get("via") or []) if w]
        boxes = [_wall_spot(b, poly_by_id) for b in ov.get("boxes") or []]
        if via or any(boxes):
            overrides[str(ov["line"])] = {"via": via, "boxes": boxes}

    graph = _Graph(rooms, openings, poly_by_id, list(doc.get("floors") or []), list(doc.get("risers") or []))

    panel = _first(points, "panel")
    power_src = panel if _source_valid(panel, room_by_id, poly_by_id) else None
    # слаботочных шкафов может быть несколько (серверная + кроссовые этажей): точка идёт к ближайшему
    net_srcs = [p for p in points if p.get("type") == "panel_weak" and _source_valid(p, room_by_id, poly_by_id)]
    if not net_srcs and power_src is not None:
        net_srcs = [power_src]
    net_src = net_srcs[0] if net_srcs else None

    # все узлы создаём до первого расчёта путей
    src_node: dict[int, int] = {}
    for src in [power_src, *net_srcs]:
        if src is not None and id(src) not in src_node:
            src_node[id(src)] = graph.node(src["room"], int(src["edge"]), float(src["offset"]))
    via_nodes = {line: [graph.node(*w) for w in ov["via"]] for line, ov in overrides.items()}

    chains: dict[tuple[int, str], _Chain] = {}

    def chain(src: dict[str, Any], line: str) -> _Chain:
        via = via_nodes.get(line, [])
        key = (id(src), line if via else "")
        if key not in chains:
            chains[key] = _Chain(graph, src_node[id(src)], via)
        return chains[key]

    def source_drop(src: dict[str, Any]) -> float:
        room = room_by_id[src["room"]]
        return abs(_room_height(room) - params.ceiling_offset - float(src.get("z") or 0.0))

    def make_route(m: dict[str, Any], length: float, group: str, path3: list[_P3],
                   box: str | None = None, src: dict[str, Any] | None = None) -> PointRoute:
        flat, floors, legs = _finish_path(path3, m)
        return PointRoute(m["id"], True, round(length, 1), group, flat, None, box,
                          floors=floors, manual=group in overrides, legs=legs,
                          src=str(src["id"]) if src is not None and src.get("id") is not None else None)

    results: dict[str, PointRoute] = {}
    power_infos: list[dict[str, Any]] = []
    net_infos: list[dict[str, Any]] = []
    for doc_index, point in enumerate(points):
        t = point.get("type")
        if t in SOURCE_TYPES:
            continue
        point_id = str(point.get("id"))
        is_net = t in NET_TYPES
        if (net_src if is_net else power_src) is None:
            results[point_id] = PointRoute(point_id, False, None, None, [], "no_panel")
            continue
        info = _make_info(point, room_by_id.get(point.get("room")), poly_by_id, params, doc_index)
        (net_infos if is_net else power_infos).append(info)

    # слаботочка: «звезда», у каждой точки свой кабель до шкафа
    if net_srcs:
        for info in net_infos:
            group = f"net:{info['id']}"
            best: tuple[float, Any, dict[str, Any]] | None = None
            if info["ok"]:
                for src in net_srcs:
                    d, path3 = chain(src, group).to_spot(info["room"], info["s"])
                    if path3 is not None and (best is None or d + source_drop(src) < best[0]):
                        best = (d + source_drop(src), path3, src)
            if best is None:
                results[info["id"]] = PointRoute(info["id"], False, None, group, [], "unreachable")
                continue
            d_total, path3, src = best
            length = (d_total + info["point_part"] + params.panel_reserve + params.point_reserve) * info["qty"]
            results[info["id"]] = make_route(info, length, group, path3, src=src)

    # электрика: линии помещений
    boxes: list[JunctionBox] = []
    box_counter = 0
    if power_src is not None:
        drop = source_drop(power_src)
        groups: dict[str, list[dict[str, Any]]] = {}
        for info in power_infos:
            groups.setdefault(_group_name(info), []).append(info)
        room_order = {r["id"]: i for i, r in enumerate(rooms)}

        def group_sort_key(item: tuple[str, list[dict[str, Any]]]) -> tuple:
            gname, members = item
            room_id = members[0]["room"] if members else None
            prio = 0 if gname.endswith(":socket") else 1 if gname.endswith(":light") else 2
            return (room_order.get(room_id, len(rooms)), prio, gname)

        # Свет — одна группа (один автомат) на этаж: светильники всех помещений этажа на одной линии.
        # Внутри помещения коробки и трассы считаются как раньше; линия делится, если нагрузка > LIGHT_LINE_MAX_W.
        line_of: dict[str, str] = {}
        light_load: dict[str, float] = {}
        light_part: dict[str, int] = {}
        for group_name, members in sorted(groups.items(), key=group_sort_key):
            if not group_name.endswith(":light"):
                continue
            fl = graph.floor_of.get(members[0]["room"], "") or "0"
            w = sum(float(m["point"].get("power_w") or 0) * m["qty"] for m in members)
            part = light_part.get(fl, 1)
            if light_load.get(fl, 0.0) > 0 and light_load[fl] + w > LIGHT_LINE_MAX_W:
                part += 1
                light_load[fl] = 0.0
            light_part[fl] = part
            light_load[fl] = light_load.get(fl, 0.0) + w
            line_of[group_name] = f"floor-{fl}{'' if part == 1 else f'~{part}'}:light"
        box_base: dict[str, int] = {}  # ручные места коробок линии нумеруются сквозь все её помещения

        for room_group, members in sorted(groups.items(), key=group_sort_key):
            group_name = line_of.get(room_group, room_group)
            ch = chain(power_src, group_name)
            valid = []
            for m in members:
                d, path3 = ch.to_spot(m["room"], m["s"]) if m["ok"] else (float("inf"), None)
                if path3 is None:
                    results[m["id"]] = PointRoute(m["id"], False, None, group_name, [], "unreachable")
                    continue
                m["trunk"], m["trunk_path"] = d, path3
                valid.append(m)
            if not valid:
                continue

            entry = min(valid, key=lambda m: (m["trunk"], m["doc_index"]))
            room_id = entry["room"]
            poly = poly_by_id[room_id]
            fl = graph.floor_of.get(room_id, "")
            qty_sum = sum(m["qty"] for m in valid) or len(valid)
            ov_boxes = (overrides.get(group_name) or {}).get("boxes") or []

            if group_name.endswith(":socket") or group_name.endswith(":light"):
                ordered = sorted(valid, key=lambda m: (perimeter_distance(poly, entry["s"], m["s"]), m["doc_index"]))
                size = max(1, int(params.box_max_points))
                chunks = [ordered[i:i + size] for i in range(0, len(ordered), size)]
                box_z = _room_height(room_by_id[room_id]) - params.ceiling_offset
                box_s: list[float] = []
                box_ids: list[str] = []
                chunk_of: dict[str, int] = {}
                k0 = box_base.get(group_name, 0)
                box_base[group_name] = k0 + len(chunks)
                for k, chunk in enumerate(chunks):
                    spot = ov_boxes[k0 + k] if k0 + k < len(ov_boxes) else None
                    manual = spot is not None and spot[0] == room_id
                    edge, offset = (spot[1], spot[2]) if manual else (int(chunk[0]["attach_edge"]), float(chunk[0]["attach_offset"]))
                    box_counter += 1
                    box_id = f"РК-{box_counter}"
                    boxes.append(JunctionBox(id=box_id, room=room_id, group=group_name, edge=edge, offset=offset,
                                             z=box_z, pos=edge_pos(poly, edge, offset),
                                             points=[m["id"] for m in chunk], manual=manual))
                    box_s.append(perimeter_coord(poly, edge, offset))
                    box_ids.append(box_id)
                    for m in chunk:
                        chunk_of[m["id"]] = k

                # магистраль: от щита до первой коробки (по умолчанию она у точки входа линии)
                if boxes[-len(chunks)].manual:
                    t_len, t_path = ch.to_spot(room_id, box_s[0])
                    if t_path is None:  # не должно случиться: помещение достижимо
                        t_len, t_path = entry["trunk"], entry["trunk_path"]
                else:
                    t_len, t_path = entry["trunk"], entry["trunk_path"]
                shared = drop + t_len + params.panel_reserve
                shared += sum(perimeter_distance(poly, box_s[k - 1], box_s[k]) for k in range(1, len(box_s)))
                for m in valid:
                    k = chunk_of[m["id"]]
                    branch = (perimeter_distance(poly, box_s[k], m["s"]) + m["point_part"] + params.point_reserve) * m["qty"]
                    path3 = list(t_path)
                    prev = box_s[0] if boxes[-len(chunks)].manual else entry["s"]
                    for s_next in box_s[1:k + 1] + [m["s"]]:
                        path3 += _walk3(poly, prev, s_next, fl)[1:]
                        prev = s_next
                    results[m["id"]] = make_route(m, shared * m["qty"] / qty_sum + branch, group_name, path3, box_ids[k], src=power_src)
            else:
                shared = drop + entry["trunk"] + params.panel_reserve
                for m in valid:
                    branch = (perimeter_distance(poly, entry["s"], m["s"]) + m["point_part"] + params.point_reserve) * m["qty"]
                    path3 = list(entry["trunk_path"]) + _walk3(poly, entry["s"], m["s"], fl)[1:]
                    results[m["id"]] = make_route(m, shared * m["qty"] / qty_sum + branch, group_name, path3, src=power_src)

    return results, boxes


def route_plan(doc: dict, params: RoutingParams | None = None) -> dict[str, PointRoute]:
    """Routes for every non-source point of the doc, keyed by point id."""
    return route_plan_full(doc, params)[0]


def source_distance(doc: dict, a_id: str, b_id: str, params: RoutingParams | None = None) -> float | None:
    """Длина магистрали между двумя щитами / шкафами по тем же правилам, что и линии (с запасами), м.

    None — если точки нет на плане или между ними нет пути (нет проёмов / стояков)."""
    if params is None:
        params = RoutingParams()
    rooms = list(doc.get("rooms") or [])
    points = list(doc.get("points") or [])
    room_by_id = {r["id"]: r for r in rooms}
    poly_by_id = {r["id"]: _poly(r.get("poly") or []) for r in rooms}
    by_id = {str(p.get("id")): p for p in points}
    a, b = by_id.get(str(a_id)), by_id.get(str(b_id))
    if not (_source_valid(a, room_by_id, poly_by_id) and _source_valid(b, room_by_id, poly_by_id)):
        return None
    graph = _Graph(rooms, list(doc.get("openings") or []), poly_by_id, list(doc.get("floors") or []),
                   list(doc.get("risers") or []))
    node = graph.node(a["room"], int(a["edge"]), float(a["offset"]))
    info = _make_info(b, room_by_id.get(b["room"]), poly_by_id, params, 0)
    if not info["ok"]:
        return None
    d, path3 = _Chain(graph, node, []).to_spot(info["room"], info["s"])
    if path3 is None:
        return None
    drop_a = abs(_room_height(room_by_id[a["room"]]) - params.ceiling_offset - float(a.get("z") or 0.0))
    return round(drop_a + d + info["point_part"] + 2 * params.panel_reserve, 1)
