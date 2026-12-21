"""Комплект рабочей документации ЭОМ (+ сети связи) по ГОСТ из данных объекта.

Вход — простые данные (без ORM, см. app/services/gost_docs.py), выход — PDF и DXF
(каждый лист на своей вкладке-Layout), оформление — gostlib/gostkit:
  титульный лист; общие данные (ведомости, общие указания);
  планы расположения электрооборудования и прокладки сетей — по этажам (А3);
  планы сетей связи — по этажам, если есть слаботочные точки (А3);
  схема электрическая однолинейная щита (А3, при необходимости — несколько листов);
  распаечные коробки, кабельный журнал (А4, таблица — лист);
  спецификация <ШИФР>.СО (ГОСТ 21.110).
Условные графические обозначения на планах — по ГОСТ 21.614 (упрощённо).
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Any

from .gostkit import REF_SPDS, Kit, abzac, notes
from .gostlib import LW_MAIN

Vec = tuple[float, float]

POWER_TYPES = {"outlet", "outlet_double", "switch", "light", "appliance", "panel"}
NET_TYPES = {"lan", "camera", "wifi", "access", "panel_weak"}
LW_WIRE = 0.35

POINT_NAMES = {
    "outlet": "Розетка штепсельная с заземляющим контактом, скрытой установки",
    "outlet_double": "Розетка штепсельная двухместная с заземляющим контактом, скрытой установки",
    "switch": "Выключатель скрытой установки",
    "light": "Светильник",
    "appliance": "Электроприёмник (подключение техники)",
    "panel": "Щит распределительный",
    "lan": "Розетка информационная RJ-45",
    "camera": "Камера видеонаблюдения",
    "wifi": "Точка доступа Wi-Fi",
    "access": "Точка контроля доступа (СКУД)",
    "panel_weak": "Шкаф слаботочный (кросс)",
}


# ── геометрия плана ───────────────────────────────────────────────────────────

def _signed_area(poly: list[Vec]) -> float:
    s = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        s += x1 * y2 - x2 * y1
    return s / 2


def _edge(poly: list[Vec], i: int):
    """Начало, единичное направление, длина и нормаль ВНУТРЬ помещения (как в редакторе плана)."""
    a = poly[i]
    b = poly[(i + 1) % len(poly)]
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy) or 1e-9
    d = (dx / ln, dy / ln)
    sg = 1 if _signed_area(poly) >= 0 else -1
    return a, d, ln, (-d[1] * sg, d[0] * sg)


def _offset_poly(poly: list[Vec], dist: float) -> list[Vec]:
    """Контур, сдвинутый внутрь на dist (наружу при dist < 0), со скосом в углах."""
    n = len(poly)
    lines = []
    for i in range(n):
        a, d, _, nrm = _edge(poly, i)
        lines.append(((a[0] + nrm[0] * dist, a[1] + nrm[1] * dist), d))
    out = []
    for i in range(n):
        (p1, d1), (p2, d2) = lines[i - 1], lines[i]
        den = d1[0] * d2[1] - d1[1] * d2[0]
        if abs(den) < 1e-9:
            out.append(p2)
            continue
        t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
        out.append((p1[0] + d1[0] * t, p1[1] + d1[1] * t))
    return out


def _centroid(poly: list[Vec]) -> Vec:
    a = _signed_area(poly)
    if abs(a) < 1e-9:
        return (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly))
    cx = cy = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        f = x1 * y2 - x2 * y1
        cx += (x1 + x2) * f
        cy += (y1 + y2) * f
    return (cx / (6 * a), cy / (6 * a))


def _point_pose(p: dict, room: dict) -> tuple[Vec, float, Vec]:
    """Положение символа точки (на внутренней грани стены), угол и нормаль внутрь (как в редакторе)."""
    poly = [tuple(v) for v in room["poly"]]
    if p.get("mount") == "ceiling":
        return (float(p.get("x") or 0), float(p.get("y") or 0)), 0.0, (0.0, 1.0)
    e = min(int(p.get("edge") or 0), len(poly) - 1)
    a, d, ln, nrm = _edge(poly, e)
    off = max(0.0, min(float(p.get("offset") or 0), ln))
    half = float(room.get("wall") or 0.12) / 2
    pos = (a[0] + d[0] * off + nrm[0] * half, a[1] + d[1] * off + nrm[1] * half)
    return pos, math.atan2(-nrm[0], nrm[1]), nrm


# ── размещение надписей без наложений ─────────────────────────────────────────

class _Labels:
    """Ищет для подписи место рядом с якорем, где она не пересекает линии и другие надписи."""

    def __init__(self, s, area):
        self.s = s
        self.area = area  # (x0, y0, x1, y1) — куда можно ставить
        self.segs = None
        self.rects: list[tuple[float, float, float, float]] = []

    def freeze(self):
        self.segs = list(self.s.segments())
        self.rects = [t.bbox for t in self.s.texts if t.s.strip()]

    def _free(self, r) -> bool:
        from .gostlib import _seg_hits_rect
        x0, y0, x1, y1 = r
        a = self.area
        if x0 < a[0] or y0 < a[1] or x1 > a[2] or y1 > a[3]:
            return False
        for q in self.rects:
            if x0 < q[2] and q[0] < x1 and y0 < q[3] and q[1] < y1:
                return False
        inner = (x0 + 0.1, y0 + 0.1, x1 - 0.1, y1 - 0.1)
        return not any(_seg_hits_rect(sg, inner) for sg in self.segs)

    def put(self, ax, ay, txt, h=2.5, gap=1.2, rings=6, layer="TEXT") -> bool:
        w = self.s.font.width(txt, h) + 1.0
        hh = h * 1.45
        for k in range(rings):
            g = gap + k * 2.2
            cands = [
                (ax + g, ay + g * 0.4), (ax + g, ay - hh - g * 0.4), (ax - g - w, ay + g * 0.4),
                (ax - g - w, ay - hh - g * 0.4), (ax - w / 2, ay + g + 0.5), (ax - w / 2, ay - g - hh - 0.5),
            ]
            for x0, y0 in cands:
                r = (x0, y0, x0 + w, y0 + hh)
                if self._free(r):
                    t = self.s.text(x0 + 0.5, y0 + 0.35 * h, txt, h, layer=layer, cell=r)
                    self.rects.append(t.bbox)
                    self.rects.append(r)
                    return True
        return False


# ── лист плана ────────────────────────────────────────────────────────────────

SCALES = (50, 75, 100, 125, 150, 200, 250, 300, 400, 500, 750, 1000, 1500, 2000)
PLAN_AREA = (25.0, 66.0, 290.0, 286.0)       # поле чертежа на А3 альбомном
SIDE_X0, SIDE_X1 = 296.0, 412.0              # колонка справа: обозначения, экспликация


def pick_scale(boxes: list[tuple[float, float, float, float]]) -> int:
    aw, ah = PLAN_AREA[2] - PLAN_AREA[0] - 8, PLAN_AREA[3] - PLAN_AREA[1] - 8
    for den in SCALES:
        k = 1000 / den
        if all((b[2] - b[0]) * k <= aw and (b[3] - b[1]) * k <= ah for b in boxes):
            return den
    return SCALES[-1]


def floor_bbox(doc: dict, floor_id: str):
    pts = [tuple(v) for r in doc["rooms"] if r["floor"] == floor_id for v in r["poly"]]
    if not pts:
        return None
    m = 0.6
    return (min(p[0] for p in pts) - m, min(p[1] for p in pts) - m, max(p[0] for p in pts) + m,
            max(p[1] for p in pts) + m)


class _PlanView:
    def __init__(self, bbox, den):
        self.k = 1000 / den
        bw, bh = (bbox[2] - bbox[0]) * self.k, (bbox[3] - bbox[1]) * self.k
        ax0, ay0, ax1, ay1 = PLAN_AREA
        self.ox = (ax0 + ax1) / 2 - bw / 2
        self.oy = (ay0 + ay1) / 2 + bh / 2
        self.bx, self.by = bbox[0], bbox[1]

    def __call__(self, p: Vec) -> Vec:  # метры плана (Y вниз) → мм листа (Y вверх)
        return (self.ox + (p[0] - self.bx) * self.k, self.oy - (p[1] - self.by) * self.k)


def _symbol(s, v: _PlanView, typ: str, pos: Vec, ang: float, layer: str):
    """Условное обозначение точки (размер на листе постоянный ~5 мм). Локальная +Y — внутрь помещения."""
    S = 5.0
    cx, cy = v(pos)
    ca, sa = math.cos(ang), math.sin(ang)

    def P(lx, ly):  # локальные доли S (Y вниз, как в редакторе) → лист
        x, y = lx * S, ly * S
        return (cx + x * ca - y * sa, cy - (x * sa + y * ca))

    def arc(r, a0, a1, oy=0.0, n=14):
        return [P(r * math.cos(a0 + (a1 - a0) * i / n), oy + r * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]

    w = LW_WIRE
    if typ in ("outlet", "outlet_double"):
        s.poly(arc(0.45, 0, math.pi), layer, w)
        s.poly([P(-0.45, 0), P(0.45, 0)], layer, w)
        if typ == "outlet_double":
            s.poly(arc(0.3, 0, math.pi), layer, w)
        s.poly([P(0, 0.45), P(0, 0.7)], layer, w)
        s.poly([P(-0.2, 0.7), P(0.2, 0.7)], layer, w)
    elif typ == "switch":
        c = P(0, 0.55)
        s.circle(c[0], c[1], 0.18 * S, layer)
        s.poly([P(0, 0.55), P(0.35, 0.15)], layer, w)
        s.poly([P(0.4064, 0.1994), P(0.2936, 0.1006)], layer, w)
    elif typ == "light":
        s.circle(cx, cy, 0.45 * S, layer)
        s.poly([P(-0.318, -0.318), P(0.318, 0.318)], layer, w)
        s.poly([P(-0.318, 0.318), P(0.318, -0.318)], layer, w)
    elif typ == "appliance":
        s.poly([P(-0.35, 0), P(0.35, 0), P(0.35, 0.5), P(-0.35, 0.5)], layer, w, closed=True)
        c = P(0, 0.25)
        s.circle(c[0], c[1], 0.07 * S, layer)
    elif typ == "lan":
        s.poly([P(-0.35, 0), P(0.35, 0), P(0, 0.55)], layer, w, closed=True)
    elif typ == "camera":
        s.poly([P(-0.2, 0.05), P(0.2, 0.05), P(0.2, 0.45), P(-0.2, 0.45)], layer, w, closed=True)
        s.poly([P(-0.12, 0.45), P(0.12, 0.45), P(0.22, 0.7), P(-0.22, 0.7)], layer, w, closed=True)
    elif typ == "wifi":
        c = P(0, 0.25)
        s.circle(c[0], c[1], 0.06 * S, layer)
        for r in (0.15, 0.3, 0.45):
            s.poly(arc(r, -3 * math.pi / 4, -math.pi / 4, oy=0.25, n=8), layer, w)
    elif typ == "access":
        s.poly([P(-0.15, 0), P(0.15, 0), P(0.15, 0.35), P(-0.15, 0.35)], layer, w, closed=True)
        c = P(0, 0.18)
        s.circle(c[0], c[1], 0.08 * S, layer)
    elif typ == "panel":
        s.poly([P(-0.5, 0), P(0.5, 0), P(0.5, 0.35), P(-0.5, 0.35)], layer, LW_MAIN, closed=True)
        s.poly([P(-0.5, 0), P(-0.5, 0.35), P(0.5, 0)], layer, 0, closed=True, fill="#000000")
    elif typ == "panel_weak":
        s.poly([P(-0.5, 0), P(0.5, 0), P(0.5, 0.35), P(-0.5, 0.35)], layer, LW_MAIN, closed=True)
        s.poly([P(-0.5, 0.12), P(0.5, 0.12)], layer, w)
        s.poly([P(-0.5, 0.23), P(0.5, 0.23)], layer, w)


def _draw_walls(s, v: _PlanView, doc: dict, rooms: list[dict]):
    for r in rooms:
        poly = [tuple(p) for p in r["poly"]]
        half = float(r.get("wall") or 0.12) / 2
        ops = [o for o in doc.get("openings", []) if o["room"] == r["id"]]
        for side in (half, -half):
            off = _offset_poly(poly, side)
            n = len(poly)
            for i in range(n):
                a, d, ln, nrm = _edge(poly, i)
                p0, p1 = off[i], off[(i + 1) % n]
                t0 = (p0[0] - a[0]) * d[0] + (p0[1] - a[1]) * d[1]
                t1 = (p1[0] - a[0]) * d[0] + (p1[1] - a[1]) * d[1]
                cuts = sorted((o["offset"], o["offset"] + o["width"]) for o in ops if o["edge"] == i)
                cur = t0
                pieces = []
                for c0, c1 in cuts:
                    if c0 > cur:
                        pieces.append((cur, c0))
                    cur = max(cur, c1)
                if t1 > cur:
                    pieces.append((cur, t1))

                def at(t):
                    k = (t - t0) / (t1 - t0) if abs(t1 - t0) > 1e-9 else 0
                    return (p0[0] + (p1[0] - p0[0]) * k, p0[1] + (p1[1] - p0[1]) * k)
                for u0, u1 in pieces:
                    if u1 - u0 > 1e-4:
                        (x0, y0), (x1, y1) = v(at(u0)), v(at(u1))
                        s.line(x0, y0, x1, y1, "WALL", LW_MAIN)
        for o in ops:
            a, d, ln, nrm = _edge(poly, int(o["edge"]))
            o0, o1 = float(o["offset"]), float(o["offset"]) + float(o["width"])

            def W(t, k):  # точка на ребре t, поперёк стены k (−1 снаружи … +1 внутри)
                return v((a[0] + d[0] * t + nrm[0] * half * k, a[1] + d[1] * t + nrm[1] * half * k))
            for t in (o0, o1):  # откосы
                (x0, y0), (x1, y1) = W(t, -1), W(t, 1)
                s.line(x0, y0, x1, y1, "WALL", LW_MAIN)
            if o["kind"] == "window":
                for k in (-0.3, 0.3):
                    (x0, y0), (x1, y1) = W(o0, k), W(o1, k)
                    s.line(x0, y0, x1, y1, "WALL", 0)
            elif o["kind"] == "door":
                hinge_t, free_t = (o1, o0) if o.get("hinge_end") else (o0, o1)
                wid = o1 - o0
                hx = a[0] + d[0] * hinge_t + nrm[0] * half
                hy = a[1] + d[1] * hinge_t + nrm[1] * half
                leaf = (hx + nrm[0] * wid, hy + nrm[1] * wid)
                (x0, y0), (x1, y1) = v((hx, hy)), v(leaf)
                s.line(x0, y0, x1, y1, "WALL", LW_WIRE)
                sgn = 1 if free_t > hinge_t else -1
                pts = []
                for j in range(13):
                    th = (math.pi / 2) * j / 12
                    ux = d[0] * sgn * math.sin(th) + nrm[0] * math.cos(th)
                    uy = d[1] * sgn * math.sin(th) + nrm[1] * math.cos(th)
                    pts.append(v((hx + ux * wid, hy + uy * wid)))
                s.poly(pts, "WALL", 0)


def plan_sheet(kit: Kit, data: dict, floor: dict, kind: str, den: int, room_no: dict[str, int],
               line_of_point: dict[str, str]):
    doc, routes, boxes = data["plan"], data["routes"], data["boxes"]
    net = kind == "net"
    title = ("План расположения оборудования и прокладки сетей связи" if net
             else "План расположения электрооборудования и прокладки электрических сетей")
    s = kit.sheet("A3", f"{title}. {floor['name']}")
    s.hops = False  # на планах трассы идут пучками по стенам — без мостиков
    rooms = [r for r in doc["rooms"] if r["floor"] == floor["id"]]
    room_by_id = {r["id"]: r for r in doc["rooms"]}
    v = _PlanView(floor_bbox(doc, floor["id"]), den)
    _draw_walls(s, v, doc, rooms)

    types = NET_TYPES if net else POWER_TYPES
    layer_route = "NET" if net else "PWR"
    pts = [p for p in doc["points"] if p["room"] in {r["id"] for r in rooms} and p["type"] in types]

    # трассы (без повторов общих участков)
    seen: set = set()
    for p in doc["points"]:
        r = routes.get(p["id"])
        if not r or not r.reachable or (p["type"] in NET_TYPES) != net:
            continue
        for fl, leg in (r.legs or [(room_by_id[p["room"]]["floor"], r.path)]):
            if fl != floor["id"]:
                continue
            for a, b in zip(leg, leg[1:]):
                key = tuple(sorted(((round(a[0], 3), round(a[1], 3)), (round(b[0], 3), round(b[1], 3)))))
                if key in seen or key[0] == key[1]:
                    continue
                seen.add(key)
                (x0, y0), (x1, y1) = v(a), v(b)
                s.line(x0, y0, x1, y1, layer_route, LW_WIRE)

    # стояки
    riser_boxes: list[tuple[float, float, float, float]] = []
    for rs in doc.get("risers") or []:
        x, y = v((rs["x"], rs["y"]))
        s.circle(x, y, 2.0, "EQ")
        s.line(x - 1.4, y - 1.4, x + 1.4, y + 1.4, "EQ", LW_WIRE)
        riser_boxes.append((x - 2.6, y - 2.6, x + 2.6, y + 2.6))

    # точки (габариты значков — препятствия для подписей: кружки и мелкие детали не попадают в segments())
    sym_boxes: list[tuple[float, float, float, float]] = []
    for p in pts:
        pos, ang, _ = _point_pose(p, room_by_id[p["room"]])
        n_poly, n_circ = len(s.polys), len(s.circles)
        _symbol(s, v, p["type"], pos, ang, "EQ")
        xs, ys = [], []
        for q in s.polys[n_poly:]:
            xs += [pt[0] for pt in q.pts]
            ys += [pt[1] for pt in q.pts]
        for c in s.circles[n_circ:]:
            xs += [c.x - c.r, c.x + c.r]
            ys += [c.y - c.r, c.y + c.r]
        if xs:
            sym_boxes.append((min(xs) - 0.6, min(ys) - 0.6, max(xs) + 0.6, max(ys) + 0.6))

    # распаечные коробки
    if not net:
        for b in boxes:
            if room_by_id.get(b.room, {}).get("floor") != floor["id"]:
                continue
            room = room_by_id[b.room]
            _, _, _, nrm = _edge([tuple(q) for q in room["poly"]], b.edge)
            half = float(room.get("wall") or 0.12) / 2
            x, y = v((b.pos[0] + nrm[0] * half, b.pos[1] + nrm[1] * half))
            s.rect(x - 1.3, y - 1.3, x + 1.3, y + 1.3, "EQ", LW_WIRE)

    # подписи: номера помещений, коробки, обозначения линий
    lab = _Labels(s, (PLAN_AREA[0] - 3, PLAN_AREA[1] - 3, PLAN_AREA[2] + 3, PLAN_AREA[3] + 1))
    lab.freeze()
    lab.rects += sym_boxes + riser_boxes
    for r in rooms:
        cx, cy = v(_centroid([tuple(q) for q in r["poly"]]))
        lab.put(cx, cy, str(room_no[r["id"]]), 3.5, gap=0.2, rings=8)
    if not net:
        for b in boxes:
            if room_by_id.get(b.room, {}).get("floor") == floor["id"]:
                room = room_by_id[b.room]
                _, _, _, nrm = _edge([tuple(q) for q in room["poly"]], b.edge)
                half = float(room.get("wall") or 0.12) / 2
                x, y = v((b.pos[0] + nrm[0] * half, b.pos[1] + nrm[1] * half))
                lab.put(x, y, b.id, 2.5, gap=1.8)
    # обозначение линии — у точки, ближайшей к щиту в линии (вход линии в помещение)
    done: set = set()
    for p in pts:
        des = line_of_point.get(p["id"])
        r = routes.get(p["id"])
        if not des or des in done or not r or not r.reachable:
            continue
        done.add(des)
        pos, _, _ = _point_pose(p, room_by_id[p["room"]])
        x, y = v(pos)
        lab.put(x, y, des, 2.5, gap=3.2)
    for p in pts:
        if p["type"] in ("panel", "panel_weak"):
            pos, _, _ = _point_pose(p, room_by_id[p["room"]])
            x, y = v(pos)
            name = data["panel_name"] if p["type"] == "panel" else (data.get("rack_names") or {}).get(p["id"], "ШС1")
            lab.put(x, y, name, 2.5, gap=3.5)
    for rs in doc.get("risers") or []:
        x, y = v((rs["x"], rs["y"]))
        lab.put(x, y, rs.get("name") or "Стояк", 2.5, gap=2.6)

    # колонка справа: масштаб, обозначения, экспликация
    x0 = SIDE_X0
    s.text(x0, 280, f"М 1:{den}", 3.5, cell=(x0 - 1, 277, SIDE_X1, 286))
    used = []
    for t in ("panel", "panel_weak", "outlet", "outlet_double", "switch", "light", "appliance",
              "lan", "camera", "wifi", "access"):
        if any(p["type"] == t for p in pts):
            used.append(t)
    y = 270
    s.text(x0, y, "Условные обозначения", 3.5, cell=(x0 - 1, y - 2, SIDE_X1, y + 6))
    y -= 9
    for t in used:
        _symbol(s, _IdentityView(), t, (x0 + 5, y + 1.5 if t in ("light", "wifi") else y + 3.2),
                0.0 if t not in ("light", "wifi") else 0.0, "EQ")
        abzac(s, x0 + 14, y + 1, SIDE_X1 - x0 - 15, POINT_NAMES[t], 2.5)
        y -= 8 if s.font.width(POINT_NAMES[t], 2.5) < SIDE_X1 - x0 - 16 else 11
    s.line(x0, y + 3, x0 + 10, y + 3, layer_route, LW_WIRE)
    abzac(s, x0 + 14, y + 2, SIDE_X1 - x0 - 15,
          "Трасса кабеля (скрыто, под потолком; опуски к точкам вертикально)" if not net
          else "Трасса кабеля связи (скрыто, под потолком)", 2.5)
    y -= 11
    if not net and any(room_by_id.get(b.room, {}).get("floor") == floor["id"] for b in boxes):
        s.rect(x0 + 3.7, y + 1.7, x0 + 6.3, y + 4.3, "EQ", LW_WIRE)
        abzac(s, x0 + 14, y + 2, SIDE_X1 - x0 - 15, "Коробка распаечная РК-n (под потолком)", 2.5)
        y -= 9
    if doc.get("risers"):
        s.circle(x0 + 5, y + 3, 2.0, "EQ")
        s.line(x0 + 3.6, y + 1.6, x0 + 6.4, y + 4.4, "EQ", LW_WIRE)
        abzac(s, x0 + 14, y + 2, SIDE_X1 - x0 - 15, "Стояк (вертикальный канал между этажами)", 2.5)
        y -= 9

    y -= 4
    s.text(x0, y, "Экспликация помещений", 3.5, cell=(x0 - 1, y - 2, SIDE_X1, y + 6))
    rows = [["№", "Наименование", "Площадь, м²"]]
    for r in rooms:
        rows.append([str(room_no[r["id"]]), r["name"], f"{abs(_signed_area([tuple(q) for q in r['poly']])):.1f}".replace(".", ",")])
    avail = y - 4 - 64
    n = s.split_rows([10, 76, 30], rows[1:], avail, 2.5, 6, 8)
    shown = rows[: n + 1]
    if n < len(rows) - 1:
        shown = rows[: max(n, 1)] + [["…", f"ещё {len(rows) - max(n, 1)} — см. другие листы", ""]]
    s.table(x0, y - 3, [10, 76, 30], shown, h=2.5, row_h=6, halign=["center", "left", "center"])

    # примечания под планом (слева от штампа)
    if net:
        items = [
            "Кабели связи прокладываются от слаботочного шкафа к каждой точке отдельным кабелем («звездой»).",
            "Обозначения линий ЛВС-n, ВН-n, СКУД-n — по кабельному журналу.",
        ]
    else:
        items = [
            "Обозначения линий QF/QD — по однолинейной схеме щита и кабельному журналу.",
            "Высоты установки — см. общие указания; длины кабелей — по трассам с запасом, уточнить по месту.",
        ]
    notes(s, 26, 57, 196, items, h=2.5)
    return s


class _IdentityView:
    k = 1.0

    def __call__(self, p):
        return p


# ── однолинейная схема щита ───────────────────────────────────────────────────

ROWS_SL = [  # (подпись строки, высота, повёрнутый текст)
    ("Обозначение", 8, False),
    ("Аппарат защиты", 8, False),
    ("Марка и сечение кабеля", 28, True),
    ("Длина, м", 8, False),
    ("Pуст, кВт", 8, False),
    ("Iр, А", 8, False),
    ("Наименование линии", 36, True),
]


def _breaker(s, x, ytop, des, label, layer="PWR"):
    """Автоматический выключатель (ГОСТ 2.755, упрощённо): контакт с отклонённым ножом и крестиком."""
    y1, y2 = ytop - 6, ytop - 14
    s.line(x, ytop, x, y1, layer, LW_WIRE)
    s.line(x, y1, x - 3.2, y2 + 1.2, layer, LW_WIRE)  # нож
    s.line(x - 1.0, y2 - 1.0, x + 1.0, y2 + 1.0, layer, LW_WIRE)  # крестик неподвижного контакта
    s.line(x - 1.0, y2 + 1.0, x + 1.0, y2 - 1.0, layer, LW_WIRE)
    s.line(x, y2, x, y2 - 6, layer, LW_WIRE)
    return y2 - 6


def single_line_sheets(kit: Kit, data: dict):
    lines = [l for l in data["lines"] if l["group"] != "weak"]
    if not lines:
        return
    per = 20
    chunks = [lines[i:i + per] for i in range(0, len(lines), per)] or [[]]
    for ci, chunk in enumerate(chunks):
        title = f"Схема электрическая принципиальная однолинейная щита {data['panel_name']}"
        if len(chunks) > 1:
            title += f" (лист {ci + 1})"
        s = kit.sheet("A3", title)
        s.hops = False
        lab_x0, lab_x1 = 24.0, 62.0
        n = len(chunk)
        colw = min(18.0, (410 - lab_x1) / max(n, 1))
        tbl_top = 68 + sum(h for _, h, _ in ROWS_SL)  # таблица над штампом (штамп до y=60)
        bus_y = tbl_top + 28
        # ввод — слева над графой подписей таблицы, сверху вниз до шины
        xin = 40.0
        s.text(xin + 3, 281, data["input_text"], 2.5, cell=(xin + 2, 279, 240, 286))
        s.line(xin, 280, xin, 274, "PWR", LW_WIRE)
        ycur = 274
        for des, lbl in data["input_chain"]:
            if des.startswith("KV"):  # реле напряжения — прямоугольник на линии
                s.line(xin, ycur, xin, ycur - 4, "PWR", LW_WIRE)
                s.rect(xin - 3, ycur - 12, xin + 3, ycur - 4, "EQ", LW_WIRE)
                s.line(xin, ycur - 12, xin, ycur - 20, "PWR", LW_WIRE)
                yb = ycur - 20
            else:
                yb = _breaker(s, xin, ycur, des, lbl)
            s.text(xin + 5, ycur - 11, des, 2.5, cell=(xin + 4, ycur - 13, xin + 18, ycur - 7))
            s.text(xin + 19, ycur - 11, lbl, 2.5, cell=(xin + 18, ycur - 13, xin + 110, ycur - 7))
            ycur = yb
        s.line(xin, ycur, xin, bus_y, "PWR", LW_WIRE)
        # шина
        xs = [lab_x1 + colw * (i + 0.5) for i in range(n)]
        xb1 = max(xs[-1] if xs else xin, xin) + 4
        s.line(xin, bus_y, xb1, bus_y, "PWR", LW_MAIN * 2)
        bus_lbl = f"{data['panel_name']}  ~230 В, 50 Гц"
        if xb1 + 3 + s.font.width(bus_lbl, 2.5) + 2 <= s.fx1:  # справа от шины, если влезает в рамку
            s.text(xb1 + 3, bus_y - 1.2, bus_lbl, 2.5, cell=(xb1 + 2, bus_y - 2.5, s.fx1 - 1, bus_y + 3))
        else:  # иначе — над шиной, у ввода
            s.text(xin + 3, bus_y + 1.5, bus_lbl, 2.5, cell=(xin + 2, bus_y + 1, xin + 70, bus_y + 6))
        # отходящие линии
        for x, l in zip(xs, chunk):
            yb = _breaker(s, x, bus_y, l["designation"], "")
            if yb > tbl_top:
                s.line(x, yb, x, tbl_top, "PWR", LW_WIRE)
        # таблица
        y = tbl_top
        for (name, h, rot) in ROWS_SL:
            y2 = y - h
            s.cell_text((lab_x0, y2, lab_x1, y), name, 2.5, halign="left")
            for x, l in zip(xs, chunk):
                cell = (x - colw / 2, y2, x + colw / 2, y)
                val = {
                    "Обозначение": l["designation"],
                    "Аппарат защиты": f"C{l['breaker']}" + ("/30 мА" if l["designation"].startswith("QD") else ""),
                    "Марка и сечение кабеля": l["cable"].replace("ВВГнг", "ВВГнг(А)-LS").replace("3×", " 3×").replace(".", ","),
                    "Длина, м": _num(l["length"]),
                    "Pуст, кВт": _num(round((l.get("power_w") or 0) / 1000, 2)),
                    "Iр, А": _num(l["current"]),
                    "Наименование линии": l["name"],
                }[name]
                if rot:
                    lines_ = kit.font.wrap(val, 2.5, (y - y2) - 2)[:2]
                    step = 3.6
                    x_first = x - (len(lines_) - 1) * step / 2
                    for j, ln in enumerate(lines_):
                        s.text(x_first + j * step, (y + y2) / 2, ln, 2.5, halign="center", valign="middle", rot=90,
                               cell=cell)
                else:
                    s.cell_text(cell, val, 2.5)
            y = y2
        xs_lines = [lab_x0, lab_x1] + [lab_x1 + colw * (i + 1) for i in range(n)]
        yy = tbl_top
        s.line(lab_x0, yy, xs_lines[-1], yy, "TABLE", LW_MAIN)
        for _, h, _ in ROWS_SL:
            yy -= h
            s.line(lab_x0, yy, xs_lines[-1], yy, "TABLE", LW_MAIN if yy == tbl_top - sum(r[1] for r in ROWS_SL) else 0)
        for xx in xs_lines:
            s.line(xx, tbl_top, xx, yy, "TABLE", LW_MAIN)
        # примечания справа от ввода
        nx = 250
        items = [
            f"Расчётная мощность объекта — {_num(data['total_kw'])} кВт.",
            "Pуст — установленная мощность линии; Iр — расчётный ток с коэффициентом одновременности.",
            "Номиналы автоматов и сечения кабелей проверить по фактической нагрузке при монтаже.",
        ]
        if data.get("grounding_note"):
            items.append(data["grounding_note"])
        notes(s, nx, 282, 160, items, h=2.5)


def _num(v) -> str:
    if v is None or v == "":
        return "—"
    if isinstance(v, (int, float)):
        if abs(v - round(v)) < 1e-9:
            return str(int(round(v)))
        return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return str(v)


# ── комплект ──────────────────────────────────────────────────────────────────

def _mode(vals, default):
    vals = [round(v, 2) for v in vals if v is not None]
    return Counter(vals).most_common(1)[0][0] if vals else default


def general_items(data: dict) -> list[tuple[str, str]]:
    doc = data.get("plan") or {}
    pts = doc.get("points") or []
    z = {t: _mode([p.get("z") for p in pts if p["type"] == t and p.get("mount") != "ceiling"], None)
         for t in ("outlet", "outlet_double", "switch", "lan", "panel")}
    cables = sorted({l["cable"] for l in data["lines"] if l["group"] != "weak"})
    weak_cables = sorted({l["cable"] for l in data["lines"] if l["group"] == "weak"})
    out: list[tuple[str, str]] = [
        ("h", "1. Общая часть"),
        ("p", "Рабочая документация разработана на основании задания заказчика и плана помещений объекта "
              f"«{data['obj_short']}»."),
        ("p", "Документация выполнена в соответствии с требованиями ПУЭ (7-е изд.), СП 256.1325800.2016, "
              "СП 76.13330.2016 и стандартов СПДС."),
        ("h", "2. Электроснабжение"),
        ("p", f"Напряжение сети ~230 В, 50 Гц. Расчётная мощность — {_num(data['total_kw'])} кВт. "
              f"Ввод — через вводной автомат {data['main_breaker']} А в щите {data['panel_name']}."),
        ("p", data.get("grounding_note") or "Система заземления — TN-C-S; уточнить по техническим условиям "
                                            "энергоснабжающей организации."),
        ("p", "Розеточные группы влажных помещений защищаются дифференциальными автоматами (QD) с током "
              "утечки 30 мА."),
        ("h", "3. Электропроводка"),
        ("p", "Групповые сети выполняются кабелем " + ", ".join(c.replace("ВВГнг", "ВВГнг(А)-LS") for c in cables)
              + " скрыто, в зоне под потолком (150 мм от потолка), с вертикальными опусками к точкам."
              if cables else "Силовые групповые сети в объём документации не входят."),
        ("p", f"Ответвления к точкам выполняются в распаечных коробках (РК), всего {len(data['boxes'])} шт.; "
              "соединения — на клеммах." if data["boxes"] else
              "Ответвления выполняются в распаечных коробках по месту."),
        ("p", "Длины кабелей определены по трассам плана с запасом 0,5 м у щита и 0,3 м у точки; "
              "уточнить по месту."),
    ]
    hs = []
    names = {"outlet": "розеток", "outlet_double": "двухместных розеток", "switch": "выключателей",
             "lan": "информационных розеток", "panel": "щита (низ)"}
    for t, val in z.items():
        if val is not None:
            hs.append(f"{names[t]} — {_num(val)} м")
    if hs:
        out.append(("p", "Высоты установки от чистого пола (если на плане не указано иное): " + "; ".join(hs) + "."))
    if weak_cables:
        out += [
            ("h", "4. Сети связи"),
            ("p", "Сети связи выполняются кабелем " + ", ".join(weak_cables)
                  + " от слаботочного шкафа к каждой точке отдельным кабелем, скрыто, под потолком."),
            ("p", "Расстояние между параллельно проложенными силовыми и слаботочными кабелями — не менее "
                  "100 мм; пересечения — под прямым углом."),
        ]
    out += [
        ("h", f"{5 if weak_cables else 4}. Указания по монтажу"),
        ("p", "После монтажа выполнить измерения сопротивления изоляции и проверку срабатывания УЗО с "
              "оформлением протоколов."),
    ]
    return out


def build_eom(data: dict, base: str) -> list[str]:
    """Собирает комплект; пишет base.pdf и base.dxf. Возвращает проблемы проверки оформления."""
    kit = Kit(data["code"], data["obj"], data["building"], org=data["org"], logo=data.get("logo"),
              city=data.get("city", ""), year=data.get("year", ""), people=data.get("people"),
              font=data.get("font"))
    kit.title()
    refs = REF_SPDS + [
        ["ГОСТ 21.608-2014", "СПДС. Правила выполнения рабочей документации внутреннего электрического освещения", ""],
        ["ГОСТ 21.613-2014", "СПДС. Правила выполнения рабочей документации силового электрооборудования", ""],
        ["ГОСТ 21.614-88", "СПДС. Изображения условные графические электрооборудования и проводок на планах", ""],
        ["СП 256.1325800.2016", "Электроустановки жилых и общественных зданий. Правила проектирования и монтажа", ""],
    ]
    kit.general(general_items(data), refs)

    doc = data.get("plan")
    line_of_point = data.get("line_of_point", {})
    if doc and doc.get("rooms"):
        floors = [f for f in sorted(doc["floors"], key=lambda f: f.get("elevation", 0))
                  if any(r["floor"] == f["id"] for r in doc["rooms"])]
        den = pick_scale([floor_bbox(doc, f["id"]) for f in floors])
        room_no = {r["id"]: i for i, r in enumerate(doc["rooms"], 1)}
        has = lambda f, types: any(  # noqa: E731
            p["type"] in types and next((r for r in doc["rooms"] if r["id"] == p["room"]), {}).get("floor") == f["id"]
            for p in doc["points"])
        for f in floors:
            if has(f, POWER_TYPES) or not has(f, NET_TYPES):
                plan_sheet(kit, data, f, "power", den, room_no, line_of_point)
        # планы сетей связи — в отдельном комплекте СС (app.gost.ss)

    single_line_sheets(kit, data)

    blocks = []
    if data["boxes"]:
        rows = []
        for b in data["boxes"]:
            cnt = Counter(data["point_labels"].get(pid, pid) for pid in b.points)
            pts = ", ".join(f"{k} × {n}" if n > 1 else k for k, n in cnt.items())
            rows.append([b.id, data["room_names"].get(b.room, ""), data["box_line"].get(b.id, "—"),
                         str(len(b.points)), pts])
        blocks.append(("Таблица 1. Распаечные коробки", [16, 38, 20, 14, 97],
                       ["Коробка", "Помещение", "Линия", "Точек", "Точки (по плану)"], rows,
                       ["center", "left", "center", "center", "left"]))
    jr = []
    for l in data["lines"]:
        jr.append([str(l["mark"] or "—"), l["designation"], l["name"], l["cable"].replace(".", ","),
                   _num(l["length"]), l["refs"] or "—", str(l["points"])])
    blocks.append((f"Таблица {len(blocks) + 1}. Кабельный журнал", [12, 18, 57, 40, 16, 26, 16],
                   ["Бирка", "Обозн.", "Наименование линии", "Марка кабеля", "Длина, м", "Коробки", "Точек"], jr,
                   ["center", "center", "left", "left", "center", "center", "center"]))
    kit.tables("Таблицы", blocks)
    kit.spec(data["spec"], "Длины кабелей — по трассам плана с запасом; марки изделий уточнить при закупке.")
    return kit.build(base)
