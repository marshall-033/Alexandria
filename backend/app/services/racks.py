"""Слаботочные шкафы объекта: состав, раскладка по юнитам, кроссировка, магистрали, питание.

Один расчёт на всё: смета сетевого направления, вкладка «Шкафы» и альбом сетей связи (ГОСТ)
берут количества и порты отсюда — поэтому в смете ровно то, что нарисовано в шкафу.

Шкафы — точки «Слаботочный шкаф» на плане (ШТ1, ШТ2… в порядке плана; главный — в серверной,
иначе тот, где больше линий). Каждая линия СКС идёт к ближайшему шкафу (см. plan_routing).
Без плана — один шкаф на все линии. Квартира / дом — слаботочный щит без 19" стойки.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.models.models import Material, Project

# --- оборудование: артикул → (наименование, высота U, медных портов, из них PoE, SFP, мощность Вт) ---
EQUIP = {
    "TL-SG108": ("Коммутатор неуправляемый 8×1G", 0, 8, 0, 0, 5),
    "TL-SG3428": ("Коммутатор управляемый 24×1G + 4×SFP", 1, 24, 0, 4, 20),
    "TL-SG3452X": ("Коммутатор управляемый 48×1G + 4×SFP+", 1, 48, 0, 4, 40),
    "TL-SG1210P": ("Коммутатор PoE+ 8×1G PoE + 1×1G + 1×SFP", 0, 9, 8, 1, 10),
    "TL-SG2218P": ("Коммутатор PoE+ 16×1G PoE + 2×SFP", 1, 16, 16, 2, 15),
    "TL-SG3428MP": ("Коммутатор PoE+ 24×1G PoE + 4×SFP", 1, 24, 24, 4, 25),
    "KN-1812": ("Роутер Wi-Fi", 0, 4, 0, 0, 10),
    "RB5009": ("Маршрутизатор 7×1G + 1×2,5G + 1×SFP+", 1, 8, 0, 1, 15),
    "OC200": ("Контроллер точек доступа", 0, 2, 0, 0, 5),
    "DS-7608NI": ("Видеорегистратор IP 8 каналов", 0, 1, 0, 0, 25),
    "DS-7616NI": ("Видеорегистратор IP 16 каналов", 0, 1, 0, 0, 30),
    "DS-7732NI": ("Видеорегистратор IP 32 канала", 0, 1, 0, 0, 45),
    "PP24-5E": ("Патч-панель 19\" 24×RJ-45 кат. 5e", 1, 24, 0, 0, 0),
    "CM-1U": ("Кабельный организатор 19\" 1U", 1, 0, 0, 0, 0),
    "ODF-8": ("Кросс оптический 19\" 1U на 8 портов SC", 1, 0, 0, 0, 0),
    "ПФ-1U": ("Полка 19\" 1U", 2, 0, 0, 0, 0),
    "БР-8": ("Блок розеток 19\" 8×Schuko", 1, 0, 0, 0, 0),
    "SMART-1000R": ("ИБП 1000 ВА для шкафа", 2, 0, 0, 0, 0),
    "SMART-2000R": ("ИБП 2000 ВА для шкафа", 2, 0, 0, 0, 0),
    "BACK-650": ("ИБП 650 ВА", 0, 0, 0, 0, 0),
}
RACK_MODELS = [  # артикул, высота U, наименование, крепление
    ("ШРН-6", 6, "Шкаф телекоммуникационный настенный 19\" 6U", "wall"),
    ("ШРН-9", 9, "Шкаф телекоммуникационный настенный 19\" 9U", "wall"),
    ("ШРН-12", 12, "Шкаф телекоммуникационный настенный 19\" 12U", "wall"),
    ("ШРН-15", 15, "Шкаф телекоммуникационный настенный 19\" 15U", "wall"),
    ("ШТК-22", 22, "Шкаф телекоммуникационный напольный 19\" 22U", "floor"),
    ("ШТК-42", 42, "Шкаф телекоммуникационный напольный 19\" 42U", "floor"),
]
POE_MODELS = ["TL-SG1210P", "TL-SG2218P", "TL-SG3428MP"]
LAN_MODELS = ["TL-SG108", "TL-SG3428", "TL-SG3452X"]
POE_W = {"camera": 7.0, "wifi": 12.0}
KIND_ORDER = {"lan": 0, "access": 1, "wifi": 2, "camera": 3}
KIND_RU = {"lan": "Розетка RJ-45", "access": "Контроллер СКУД", "wifi": "Точка доступа Wi-Fi", "camera": "IP-камера"}
UTP_MAX_M = 90.0  # дальше — оптика (ограничение канала 100 м по ГОСТ Р 53246 с учётом шнуров)


@dataclass(eq=False)
class Equip:
    des: str            # обозначение по ГОСТ 2.710: A1, X1, XS1
    kind: str           # patch | organizer | switch | router | nvr | wlc | ups | pdu | shelf | odf
    sku: str
    name: str
    units: int          # высота в шкафу, U (0 — ставится на полку)
    ports: int = 0
    poe_ports: int = 0
    sfp: int = 0
    power_w: float = 0.0
    u_from: int = 0     # нижний юнит (с 1); 0 — не в стойке
    reserved: int = 0   # медных портов под связи с другим оборудованием
    note: str = ""
    hosts: list["Equip"] = field(default_factory=list)  # полка: что на ней стоит
    key: str = ""       # стабильный ключ позиции для ручных правок («switch:poe:0», «extra:ab12»)
    material_id: int | None = None  # позиция каталога (после замены / добавления вручную)
    auto: bool = True   # подобрано автоматически (False — заменено или добавлено вручную)
    customer: bool = False  # оборудование заказчика: на схемах есть, в смете нет


@dataclass(eq=False)
class Port:
    """Одна линия СКС: от порта патч-панели до точки в помещении."""
    line: str
    mark: int
    kind: str
    name: str
    room: str
    length: float
    cable: str
    panel: str = ""
    panel_port: int = 0
    switch: str = ""
    switch_port: str = ""


@dataclass
class Link:
    """Соединение оборудования: патч-корд внутри шкафа или магистраль между шкафами."""
    a: str
    a_port: str
    b: str
    b_port: str
    medium: str
    note: str = ""


@dataclass(eq=False)
class Rack:
    id: str
    name: str
    place: str
    main: bool
    kind: str = "rack"          # rack — шкаф 19"; box — слаботочный щит (квартира, дом)
    sku: str = ""
    model: str = ""
    size_u: int = 0
    mount: str = "wall"
    equipment: list[Equip] = field(default_factory=list)
    ports: list[Port] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    trunk: dict[str, Any] | None = None   # магистраль до главного шкафа
    outlets: list[tuple[str, str, float]] = field(default_factory=list)  # потребители блока розеток
    removed: list[dict] = field(default_factory=list)  # позиции автосостава, убранные вручную

    @property
    def used_u(self) -> int:
        return sum(e.units for e in self.equipment if e.u_from)

    def by_kind(self, *kinds: str) -> list[Equip]:
        return [e for e in self.equipment if e.kind in kinds]


@dataclass
class RackPlan:
    racks: list[Rack]
    small: bool
    cams: int = 0
    nvr_sku: str = ""
    disks: int = 0
    trunks_utp_m: float = 0.0
    trunks_fiber_m: float = 0.0

    @property
    def main(self) -> Rack | None:
        return next((r for r in self.racks if r.main), None)

    def count(self, sku: str) -> int:
        return sum(1 for r in self.racks for e in r.equipment if e.sku == sku) + sum(
            1 for r in self.racks if r.sku == sku)


CATALOG_TYPES = {"net_switch": "switch", "router": "router", "nvr": "nvr", "ups": "ups", "patch_panel": "patch",
                 "rack": "other", "fiber": "odf", "wifi_ap": "other", "power_supply": "other", "other": "other"}
EDITABLE_KINDS = ("switch", "router", "nvr", "wlc", "ups", "pdu", "patch", "organizer", "shelf", "odf", "other")


def material_spec(m: Material) -> dict:
    """Характеристики позиции каталога для шкафа: из встроенного справочника по артикулу или из названия."""
    from app.services.catalog_seed_net import net_spec

    known = net_spec(m.sku or "")
    if known:
        return known
    if m.sku and m.sku in EQUIP:
        _n, units, ports, poe, sfp, w = EQUIP[m.sku]
        kind = {"PP24-5E": "patch", "CM-1U": "organizer", "ODF-8": "odf", "ПФ-1U": "shelf", "БР-8": "pdu"}.get(m.sku)
    else:
        units = ports = poe = sfp = 0
        w = 0.0
        kind = None
    name = (m.name or "").lower()
    pt = str(m.product_type or "other")
    if kind is None:
        kind = CATALOG_TYPES.get(pt, "other")
        if pt == "patch_panel" and "органайзер" in name:
            kind = "organizer"
        elif pt == "rack":
            kind = "shelf" if "полк" in name else "pdu" if "розет" in name else "other"
        elif pt == "fiber" and "кросс" not in name:
            kind = "other"
    if not (m.sku and m.sku in EQUIP):
        mp = re.search(r"(\d+)\s*(?:порт|×\s*(?:1|2[,.]5|10)\s*G|x\s*1\s*G|×\s*RJ)", name)
        ports = int(mp.group(1)) if mp else (24 if kind == "patch" else 0)
        if "poe" in name and kind == "switch":
            mpoe = re.search(r"(\d+)\s*[×x]\s*(?:1\s*G\s*)?poe", name)
            poe = int(mpoe.group(1)) if mpoe else ports
        ms = re.search(r"(\d+)\s*[×x]\s*sfp", name)
        sfp = int(ms.group(1)) if ms else (1 if "sfp" in name else 0)
        mu = re.search(r"(\d+)\s*u\b", name)
        units = int(mu.group(1)) if mu else (1 if kind in ("patch", "organizer", "odf", "pdu", "shelf")
                                              or (kind == "switch" and ports >= 16) else 0)
        w = {"switch": 10 + ports, "router": 15, "nvr": 25}.get(kind, 0)
    return {"kind": kind, "units": units, "ports": ports, "poe_ports": poe, "sfp": sfp, "power_w": w}


def _names(db: Session | None) -> dict[str, str]:
    if db is None:
        return {}
    skus = list(EQUIP) + [m[0] for m in RACK_MODELS]
    return {m.sku: m.name for m in db.query(Material).filter(Material.sku.in_(skus)).all()}


def _cap(sku: str, reserved: int = 1) -> int:
    """Сколько линий примет коммутатор: PoE-порты у PoE-модели, остальные медные — минус порты под связи."""
    _n, _u, ports, poe, _sfp, _w = EQUIP[sku]
    return max(0, min(poe or ports, ports - reserved))


def _pick(models: list[str], need: int) -> list[str]:
    """Коммутаторы на need линий с запасом 10 %: наименьший подходящий, иначе несколько старших."""
    if need <= 0:
        return []
    want = need if need <= 4 else math.ceil(need * 1.1)
    for sku in models:
        if _cap(sku) >= want:
            return [sku]
    big = models[-1]
    return [big] * math.ceil(want / _cap(big))


def _rack_model(units: int) -> tuple[str, int, str, str]:
    need = math.ceil(units * 1.25)  # запас 25 % на развитие
    for m in RACK_MODELS:
        if m[1] >= need:
            return m
    return RACK_MODELS[-1]


def build_racks(db: Session | None, project: Project, plan_doc: dict | None = None,
                routes: dict | None = None) -> RackPlan:
    """Шкафы объекта из кабельного журнала, плана и трасс. plan_doc / routes можно передать готовые."""
    from app.services.plan_routing import route_plan_full, source_distance

    if plan_doc is None and db is not None:
        from app.models.plan import ProjectPlan
        from app.schemas.plan import PlanDoc

        row = db.query(ProjectPlan).filter(ProjectPlan.project_id == project.id).first()
        if row:
            plan_doc = PlanDoc.model_validate(row.data).model_dump(mode="json")
    if plan_doc is not None and routes is None:
        routes, _ = route_plan_full(plan_doc)
    routes = routes or {}
    names = _names(db)
    over = (project.racks_doc or {}).get("racks", {}) if isinstance(project.racks_doc, dict) else {}

    def title(sku: str) -> str:
        return names.get(sku) or EQUIP.get(sku, (sku,))[0]

    weak = sorted([l for l in project.cable_lines or [] if (l.line_group or "") == "weak"],
                  key=lambda l: (l.mark_no or 0, l.id or 0))
    small = (project.template or "") in ("net_apartment", "net_house") or len(weak) < 10

    # --- шкафы с плана ---
    room_name = {r["id"]: r.get("name", "") for r in (plan_doc or {}).get("rooms", [])}
    sources = [p for p in (plan_doc or {}).get("points", []) if p.get("type") == "panel_weak"]
    racks: list[Rack] = []
    for i, p in enumerate(sources, 1):
        place = room_name.get(p.get("room"), "")
        nm = (p.get("name") or "").strip()
        racks.append(Rack(id=str(p["id"]), name=f"ШТ{i}",
                          place=place + (f" ({nm})" if nm and nm.lower() not in place.lower() else ""), main=False))
    if not racks:
        racks.append(Rack(id="main", name="ШТ1", place="по месту", main=False))
    by_id = {r.id: r for r in racks}

    # --- линии → шкафы ---
    line_rack: dict[int, Rack] = {}
    for l in weak:
        rid = None
        if l.plan_line and l.plan_line.startswith("net:"):
            r = routes.get(l.plan_line[4:])
            rid = getattr(r, "src", None)
        line_rack[l.id] = by_id.get(rid or "", racks[0])
    counts = {r.id: sum(1 for x in line_rack.values() if x is r) for r in racks}
    main = next((r for r in racks if "сервер" in r.place.lower()), None) or max(racks, key=lambda r: counts[r.id])
    main.main = True
    order = {r.id: i for i, r in enumerate(racks)}
    racks.sort(key=lambda r: (not r.main, order[r.id]))
    for i, r in enumerate(racks, 1):  # главный — всегда ШТ1
        r.name = (over.get(r.id) or {}).get("name") or f"ШТ{i}"
    if small:
        main.kind = "box"
        main.name = (over.get(main.id) or {}).get("name") or "ЩС1"

    for l in weak:
        rk = line_rack[l.id]
        if small and rk is not main:
            rk = main
        kind = l.point_kind or ("camera" if (l.designation or "").startswith("ВН") else
                                "access" if (l.designation or "").startswith("СКУД") else
                                "wifi" if "wi-fi" in (l.name or "").lower() else "lan")
        room = (l.name or "").split(" — ", 1)[1] if " — " in (l.name or "") else ""
        room = room.split(" (")[0]
        rk.ports.append(Port(line=l.designation or f"Л{l.mark_no}", mark=l.mark_no or 0, kind=kind,
                             name=(l.name or "").split(" — ")[0], room=room, length=l.length_m or 0,
                             cable=l.cable_type or ""))
    racks = [r for r in racks if r.ports or r.main]

    cams = sum(1 for r in racks for p in r.ports if p.kind == "camera")
    has_nvr = cams >= 3 or (cams > 0 and not small)
    nvr_sku = ("DS-7608NI" if cams <= 8 else "DS-7616NI" if cams <= 16 else "DS-7732NI") if has_nvr else ""
    plan = RackPlan(racks=racks, small=small, cams=cams, nvr_sku=nvr_sku,
                    disks=max(1, math.ceil(cams / 8)) if has_nvr else 0)

    # --- магистрали до главного шкафа ---
    for r in racks:
        if r.main:
            continue
        dist = source_distance(plan_doc, main.id, r.id) if plan_doc else None
        length = dist if dist is not None else 0.0
        fiber = dist is None or dist > UTP_MAX_M
        r.trunk = {"to": main.name, "length": length, "medium": "ОВ" if fiber else "UTP",
                   "cable": "Кабель оптический 4 ОВ (одномод.)" if fiber else "UTP Cat5e 4×2×0,52",
                   "unknown": dist is None}
        if fiber:
            plan.trunks_fiber_m += length
        else:
            plan.trunks_utp_m += length

    a_no = x_no = xs_no = 0

    def A() -> str:
        nonlocal a_no
        a_no += 1
        return f"A{a_no}"

    def X() -> str:
        nonlocal x_no
        x_no += 1
        return f"X{x_no}"

    for r in racks:
        _fill_rack(r, plan, racks, title, A, X, over.get(r.id) or {}, db)
        xs_no += 1
        for e in r.equipment:
            if e.kind == "pdu":
                e.des = f"XS{xs_no}"
        _layout(r, over.get(r.id) or {})
    _renumber(racks)
    return plan


def _renumber(racks: list[Rack]) -> None:
    """Обозначения по порядку чтения схемы: шкаф за шкафом, сверху вниз (A1, A2… / X1, X2…)."""
    counters = {"A": 0, "X": 0}
    mapping: dict[str, str] = {}
    for r in racks:
        shelf_u = {id(h): sh.u_from for sh in r.equipment for h in sh.hosts}
        for e in sorted(r.equipment, key=lambda e: (-(e.u_from or shelf_u.get(id(e), 0)) + (0.5 if id(e) in shelf_u else 0),
                                                    r.equipment.index(e))):
            if not e.des or e.des.startswith("XS"):
                continue
            pref = "X" if e.des.startswith("X") else "A"
            counters[pref] += 1
            mapping[e.des] = f"{pref}{counters[pref]}"
    for r in racks:
        for e in r.equipment:
            e.des = mapping.get(e.des, e.des)
        for p in r.ports:
            p.panel, p.switch = mapping.get(p.panel, p.panel), mapping.get(p.switch, p.switch)
        for lk in r.links:
            lk.a, lk.b = mapping.get(lk.a, lk.a), mapping.get(lk.b, lk.b)
        r.outlets = [(mapping.get(d, d), n, w) for d, n, w in r.outlets]


def _fill_rack(r: Rack, plan: RackPlan, racks: list[Rack], title, A, X, over: dict | None = None,
               db: Session | None = None) -> None:
    """Состав шкафа и порты: патч-панели, коммутаторы, роутер, регистратор, ИБП; кроссировка.

    over — ручные правки шкафа: items {ключ: {"remove": true} | замена моделью из каталога},
    extra [добавленное оборудование], order [ключи в порядке сверху вниз]."""
    over = over or {}
    items_over: dict = over.get("items") or {}
    mat_ids = [v.get("material_id") for v in items_over.values() if isinstance(v, dict) and v.get("material_id")]
    mat_ids += [x.get("material_id") for x in over.get("extra") or [] if isinstance(x, dict) and x.get("material_id")]
    mats = {m.id: m for m in db.query(Material).filter(Material.id.in_(mat_ids)).all()} if db is not None and mat_ids else {}
    counters: dict[str, int] = {}
    ports = sorted(r.ports, key=lambda p: (KIND_ORDER.get(p.kind, 9), p.mark))
    r.ports = ports
    poe_lines = [p for p in ports if p.kind in ("camera", "wifi")]
    lan_lines = [p for p in ports if p.kind not in ("camera", "wifi")]
    secondaries = [x for x in racks if not x.main] if r.main else []
    wifis = sum(1 for x in racks for p in x.ports if p.kind == "wifi")
    eq: list[Equip] = []

    def apply(e: Equip, spec: dict) -> None:
        """Замена модели: позиция каталога (или своё название) + характеристики, заданные вручную."""
        m = mats.get(spec.get("material_id"))
        if m is not None:
            e.material_id, e.sku, e.name = m.id, m.sku or "", m.name
        elif spec.get("name"):
            e.material_id, e.sku, e.name = None, spec.get("sku") or "", str(spec["name"])[:120]
        for k in ("units", "ports", "poe_ports", "sfp"):
            if spec.get(k) is not None:
                setattr(e, k, max(0, min(int(spec[k]), 96 if k != "units" else 12)))
        if spec.get("power_w") is not None:
            e.power_w = max(0.0, min(float(spec["power_w"]), 5000.0))
        if e.kind == "switch":
            e.poe_ports = min(e.poe_ports, e.ports)
        e.auto = False

    def add(kind: str, sku: str, key: str | None = None, force: bool = False, **kw) -> Equip | None:
        """Позиция автосостава; key — для ручных правок (по умолчанию «вид:номер»)."""
        if key is None:
            key = f"{kind}:{counters.get(kind, 0)}"
            counters[kind] = counters.get(kind, 0) + 1
        spec = items_over.get(key) if isinstance(items_over.get(key), dict) else None
        if spec and spec.get("remove") and not force:
            return None
        name, units, nports, poe, sfp, w = EQUIP[sku]
        e = Equip(des=kw.pop("des", ""), kind=kind, sku=sku, name=title(sku), units=units, ports=nports,
                  poe_ports=poe, sfp=sfp, power_w=w, key=key, **kw)
        if spec and not spec.get("remove"):
            apply(e, spec)
        eq.append(e)
        return e

    # --- коммутаторы ---
    extra_lan = 1 if r.main and plan.nvr_sku else 0
    poe_sw = [e for i, s_ in enumerate(_pick(POE_MODELS, len(poe_lines)))
              if (e := add("switch", s_, key=f"switch:poe:{i}", des=A())) is not None]
    lan_sw = [e for i, s_ in enumerate(_pick(LAN_MODELS, len(lan_lines) + extra_lan))
              if (e := add("switch", s_, key=f"switch:lan:{i}", des=A())) is not None] \
        if lan_lines or (extra_lan and not poe_sw) else []
    # добавленное вручную: коммутаторы сразу идут в работу (PoE — к камерам и Wi-Fi), прочее — в шкаф
    for x in over.get("extra") or []:
        if not isinstance(x, dict) or not x.get("id"):
            continue
        kind = x.get("kind") if x.get("kind") in EDITABLE_KINDS else "other"
        e = Equip(des=A() if kind in ("switch", "router", "nvr", "ups", "other") else
                  X() if kind in ("patch", "odf") else "", kind=kind, sku="", name="", units=1,
                  key=f"extra:{x['id']}", customer=bool(x.get("customer")))
        apply(e, x)
        if not e.name:
            continue
        if e.customer:
            e.note = "поставка заказчика"
        eq.append(e)
        if kind == "switch":
            (poe_sw if e.poe_ports else lan_sw).append(e)
    fiber_in = bool(r.trunk and r.trunk["medium"] == "ОВ")
    head_list = lan_sw or poe_sw
    if fiber_in and head_list and head_list[0].sfp == 0 and head_list[0].auto:
        # оптическая магистраль приходит в SFP: коммутатор без SFP меняем на управляемый
        old = head_list[0]
        new = add("switch", "TL-SG3428" if old in lan_sw else "TL-SG3428MP", key=old.key, des=old.des)
        eq.remove(old)
        head_list[0] = new
    wlc = add("wlc", "OC200", des=A()) if r.main and wifis >= 3 else None

    # --- активное ядро главного шкафа ---
    router = None
    if r.main:
        router = add("router", "KN-1812" if plan.small else "RB5009", des=A())
        if plan.nvr_sku:
            nv = add("nvr", plan.nvr_sku, des=A())
            if nv is not None:
                nv.note = f"HDD 4 ТБ × {plan.disks}"

    # --- патч-панели (в щите квартиры / дома их нет: кабели обжимаются вилкой RJ-45) ---
    if r.kind == "rack":
        # патч-панели нельзя убрать (на них приходят линии), можно заменить, например, на 48 портов
        target = math.ceil(len(ports) * 1.1) if ports else 0
        panels: list[Equip] = []
        cap = 0
        while cap < target:
            pp = add("patch", "PP24-5E", force=True, des=X())
            pp.ports = pp.ports or 24
            panels.append(pp)
            cap += pp.ports
        pi = pport = 0
        for p in ports:
            if pport >= panels[pi].ports:
                pi, pport = pi + 1, 0
            pport += 1
            p.panel, p.panel_port = panels[pi].des, pport
        if fiber_in or (r.main and any(x.trunk and x.trunk["medium"] == "ОВ" for x in secondaries)):
            add("odf", "ODF-8", des=X())

    links: list[Link] = []

    def take(sw: Equip) -> str:
        """Порт под связь — с конца медных портов, чтобы линии шли подряд с первого."""
        sw.reserved += 1
        return str(sw.ports - sw.reserved + 1)

    switches = lan_sw + poe_sw
    core = (lan_sw or poe_sw or [None])[0]
    if router is not None:
        rport = 2  # ether1 — ввод провайдера
        router_ports = router.ports
        links.append(Link(router.des, "ether1", "Провайдер", "—", "по ТУ провайдера", "ввод интернета"))

        def router_or_core(note: str, medium: str, b: str, b_port: str) -> None:
            nonlocal rport
            if rport <= router_ports:
                links.append(Link(router.des, f"ether{rport}", b, b_port, medium, note))
                rport += 1
            elif core is not None:
                links.append(Link(core.des, take(core), b, b_port, medium, note))

        for sw in switches:
            router_or_core("uplink", "патч-корд UTP 5e", sw.des, take(sw))
        sfp_used = 0
        for x in secondaries:
            if not x.trunk:
                continue
            if x.trunk["medium"] == "UTP":
                router_or_core(f"магистраль до {x.name}", "UTP Cat5e", x.name, "магистраль")
            else:
                sfp_used += 1
                if sfp_used == 1 and router.sfp:
                    links.append(Link(router.des, "sfp-sfpplus1", x.name, "магистраль", "ОВ, модуль SFP 1G",
                                      f"магистраль до {x.name} через кросс"))
                elif core is not None and core.sfp:
                    links.append(Link(core.des, f"SFP{sfp_used - (1 if router.sfp else 0)}", x.name, "магистраль",
                                      "ОВ, модуль SFP 1G", f"магистраль до {x.name} через кросс"))
        if wlc is not None and (poe_sw or lan_sw):
            sw = (poe_sw or lan_sw)[0]
            links.append(Link(wlc.des, "ETH", sw.des, take(sw), "патч-корд UTP 5e", "контроллер Wi-Fi (PoE)"))
        nvr = next((e for e in eq if e.kind == "nvr"), None)
        if nvr is not None and core is not None:
            links.append(Link(nvr.des, "LAN", core.des, take(core), "патч-корд UTP 5e", "видеорегистратор"))
    elif switches:
        head = core
        if r.trunk:
            fib = r.trunk["medium"] == "ОВ"
            links.append(Link(head.des, "SFP1" if fib else take(head), racks[0].name, "магистраль",
                              "ОВ, модуль SFP 1G" if fib else "UTP Cat5e", f"магистраль от {racks[0].name}"))
        for sw in switches:
            if sw is not head:
                links.append(Link(head.des, take(head), sw.des, take(sw), "патч-корд UTP 5e", "каскад"))

    # --- линии на порты коммутаторов (после резерва портов под связи) ---
    def assign(lines: list[Port], sws: list[Equip]) -> list[Port]:
        nxt = {s.des: 1 for s in sws}
        si = 0
        left = []
        for p in lines:
            while si < len(sws) and nxt[sws[si].des] > min(sws[si].poe_ports or sws[si].ports,
                                                           sws[si].ports - sws[si].reserved):
                si += 1
            if si >= len(sws):
                left.append(p)
                continue
            sw = sws[si]
            p.switch, p.switch_port = sw.des, str(nxt[sw.des])
            nxt[sw.des] += 1
        return left

    for lines_, group, models in ((poe_lines, poe_sw, POE_MODELS), (lan_lines, lan_sw or poe_sw, LAN_MODELS)):
        left = assign(lines_, group)
        n_more = 0
        while left:  # не влезли после резерва — ещё один коммутатор в каскад
            sw = add("switch", models[-1] if not group or group[0] in lan_sw else POE_MODELS[-1],
                     key=f"switch:more:{models[-1]}:{n_more}", force=True, des=A())
            n_more += 1
            sw.note = "добавлен: не хватило портов"
            group.append(sw)
            if core is not None and core is not sw:
                links.append(Link(core.des, take(core), sw.des, take(sw), "патч-корд UTP 5e", "каскад"))
            left = assign(left, [sw])
    cords = [Link(p.panel, str(p.panel_port), p.switch, p.switch_port, "патч-корд UTP 5e", p.line)
             for p in ports if p.panel and p.switch]
    r.links = cords + links

    # --- полка, питание ---
    if r.kind == "rack":
        desk = [e for e in eq if e.units == 0 and e.kind != "nvr"]
        if desk and (sh := add("shelf", "ПФ-1U", key="shelf:0")) is not None:
            sh.hosts = desk
        nvrs = [e for e in eq if e.kind == "nvr" and e.units == 0]
        if nvrs and (sh := add("shelf", "ПФ-1U", key="shelf:1")) is not None:
            sh.hosts = nvrs
    load = sum(e.power_w for e in eq) + sum(POE_W.get(p.kind, 0) for p in poe_lines)
    if r.kind == "rack":
        add("pdu", "БР-8", key="pdu")
        add("ups", "SMART-1000R" if load <= 500 else "SMART-2000R", key="ups", des=A())
    else:
        add("ups", "BACK-650", key="ups", des=A())
    for e in eq:
        if e.power_w and e.kind not in ("ups", "wlc", "pdu"):  # контроллер Wi-Fi питается по PoE
            w = e.power_w + (sum(POE_W.get(p.kind, 0) for p in ports if p.switch == e.des) if e.poe_ports else 0)
            r.outlets.append((e.des, e.name, round(w)))
    # порядок в шкафу сверху вниз: патч-панель → органайзер → коммутатор, затем ядро, полки, БР, ИБП
    ordered: list[Equip] = []
    sws = [e for e in eq if e.kind == "switch" and e.units]
    for i, pp in enumerate([e for e in eq if e.kind == "patch"]):
        ordered.append(pp)
        org = add("organizer", "CM-1U", key=f"organizer:{i}")
        if org is not None:
            eq.remove(org)
            ordered.append(org)
        if i < len(sws):
            ordered.append(sws[i])
    for group in (sws,
                  [e for e in eq if e.kind == "odf"],
                  [e for e in eq if e.kind == "router" and e.units],
                  [e for e in eq if e.kind not in ("shelf", "pdu", "ups") and e.units],  # добавленное вручную
                  [e for e in eq if e.kind == "shelf"],
                  [e for e in eq if e.units == 0],          # на полке
                  [e for e in eq if e.kind == "pdu"],
                  [e for e in eq if e.kind == "ups"]):
        ordered += [e for e in group if e not in ordered]
    # ручной порядок сверху вниз (ИБП и блок розеток всегда внизу)
    order = [k for k in over.get("order") or [] if isinstance(k, str)]
    if order:
        pos = {k: i for i, k in enumerate(order)}
        idx = {id(e): i for i, e in enumerate(ordered)}
        ordered.sort(key=lambda e: (e.kind in ("pdu", "ups"), pos.get(e.key, len(pos) + idx[id(e)])))
    r.equipment = ordered
    r.removed = [{"key": k, "name": v.get("name") or k} for k, v in items_over.items()
                 if isinstance(v, dict) and v.get("remove")]


def _layout(r: Rack, over: dict) -> None:
    """Высота шкафа и юниты: сверху вниз, полка с регистратором занимает 2U, ИБП — внизу."""
    if r.kind != "rack":
        r.model = "Щит слаботочный (роутер, коммутатор, ИБП)"
        return
    stack = [e for e in r.equipment if e.units or e.kind == "shelf"]
    need = sum(max(e.units, 1) for e in stack)
    model = _rack_model(need)
    if over.get("sku"):
        model = next((m for m in RACK_MODELS if m[0] == over["sku"] and m[1] >= need), model)
    r.sku, r.size_u, r.model, r.mount = model
    bottom = [e for e in stack if e.kind in ("ups", "pdu")]
    top = [e for e in stack if e not in bottom]
    u = 1
    for e in reversed(bottom):  # ИБП в самом низу, над ним блок розеток
        e.u_from = u
        u += max(e.units, 1)
    u = r.size_u
    for e in top:
        h = max(e.units, 1)
        e.u_from = u - h + 1
        u -= h
    for sh in r.equipment:
        for e in sh.hosts:
            e.u_from = 0
            e.note = (e.note + "; " if e.note else "") + f"на полке, юнит {sh.u_from}"
