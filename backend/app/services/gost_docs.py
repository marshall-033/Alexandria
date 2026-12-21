"""Комплект рабочей документации по ГОСТ (PDF + DXF) из данных объекта.

Собирает из базы простые данные для app.gost.eom.build_eom: план и трассы, кабельный журнал,
аппараты щита, спецификацию (без цен), реквизиты компании и подписантов.
Шрифт ISOCPEUR (ГОСТ 2.304) в поставку не входит (лицензия Autodesk): его загружают в
«Настройках → Документы»; без него PDF собирается черновым шрифтом, DXF не зависит от шрифта.
"""
from __future__ import annotations

import glob
import os
import re
from collections import Counter, OrderedDict
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import CompanySettings, ConsumerType, Project, User, UserRole
from app.models.plan import ProjectPlan
from app.schemas.plan import PlanDoc
from app.services.plan_routing import route_plan_full

FONT_DIR_NAME = "fonts"

WEAK = {ConsumerType.lan, ConsumerType.camera, ConsumerType.wifi, ConsumerType.access}
SPEC_POINT_NAMES = {
    ConsumerType.outlet: "Розетка штепсельная с заземляющим контактом, скрытой установки",
    ConsumerType.switch: "Выключатель скрытой установки",
    ConsumerType.light: "Светильник",
    ConsumerType.lan: "Розетка информационная RJ-45, кат. 5e",
    ConsumerType.camera: "Камера видеонаблюдения IP",
    ConsumerType.wifi: "Точка доступа Wi-Fi",
    ConsumerType.access: "Комплект точки доступа СКУД (считыватель, замок, кнопка выхода)",
}
TYPE_SHORT = {
    "outlet": "розетка", "outlet_double": "розетка двойная", "switch": "выключатель", "light": "светильник",
    "appliance": "техника", "lan": "RJ-45", "camera": "камера", "wifi": "Wi-Fi", "access": "СКУД",
}


def font_dir() -> str:
    return os.path.join(settings.upload_dir, FONT_DIR_NAME)


def gost_font_path() -> str | None:
    """Загруженный шрифт ГОСТ: сначала ISOCPEUR, иначе любой TTF в папке шрифтов."""
    d = font_dir()
    files = sorted(glob.glob(os.path.join(d, "*.ttf")) + glob.glob(os.path.join(d, "*.TTF")))
    for f in files:
        if "isocpeur" in os.path.basename(f).lower():
            return f
    return files[0] if files else None


def _short_name(full: str | None) -> str:
    """«Иванов Иван Иванович» → «Иванов И.И.»; другие формы — как есть."""
    parts = (full or "").split()
    if len(parts) == 3:
        return f"{parts[0]} {parts[1][0]}.{parts[2][0]}."
    return " ".join(parts)


def _city(*addresses: str | None) -> str:
    for a in addresses:
        m = re.search(r"\bг\.\s*([^,]+)", a or "")
        if m:
            return f"г. {m.group(1).strip()}"
    return ""


def _logo_png(company: CompanySettings | None, tmp_dir: str) -> str | None:
    url = (company.logo_url or "") if company else ""
    if not url.startswith("/api/files/"):
        return None
    path = os.path.join(settings.upload_dir, url[len("/api/files/"):])
    if not os.path.isfile(path):
        return None
    try:
        from PIL import Image

        out = os.path.join(tmp_dir, "logo.png")
        im = Image.open(path).convert("RGBA")
        im.thumbnail((400, 400))  # в штампе логотип ~30 мм — больше не нужно, а крупный тормозит PDF
        side = max(im.size)  # графа под логотип квадратная — дополняем прозрачными полями, чтобы не растянуть
        sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        sq.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
        sq.save(out)
        return out
    except Exception:
        return None


def _breaker_spec(name: str) -> tuple[str, str] | None:
    """Наименование аппарата щита для спецификации (без обозначения и назначения линии)."""
    n = re.sub(r"^(QF|QD|KV)\d+\s*", "", name).split(" — ")[0].strip()
    m = re.search(r"(\d+)\s*А\s*([BCD])?", n)
    if name.startswith("QD") and "УЗО" not in n:
        return (f"Автоматический выключатель дифференциального тока {m.group(1)} А, х-ка {m.group(2) or 'C'}, 30 мА"
                if m else "Автоматический выключатель дифференциального тока", "")
    if "УЗО" in n:
        mm = re.search(r"(\d+)\s*А\s*(\d+)\s*мА", n)
        return (f"Выключатель дифференциального тока (УЗО) {mm.group(1)} А, {mm.group(2)} мА" if mm
                else "Выключатель дифференциального тока (УЗО)", "")
    if name.startswith("QF") and m:
        return (f"Автоматический выключатель {m.group(1)} А, х-ка {m.group(2) or 'C'}", "")
    if name.startswith("KV") or "реле" in n.lower():
        return ("Реле контроля напряжения", "")
    if n.lower().startswith("щит"):
        mods = re.search(r"(\d+)\s*мод", n)
        return (f"Щит распределительный на {mods.group(1)} модулей" if mods else "Щит распределительный", "")
    return (n, "")


def build_spec(project: Project, boxes_n: int) -> list[list[str]]:
    sections: "OrderedDict[str, Counter]" = OrderedDict()
    meta: dict[tuple, tuple[str, str, str]] = {}  # ключ → (тип/марка, завод, ед.)

    def add(section, name, typ="", maker="", unit="шт", qty=1.0, note=""):
        key = (name, typ, maker, unit, note)
        sections.setdefault(section, Counter())[key] += qty

    for pi in project.panel_items:
        sp = _breaker_spec(pi.name)
        if sp:
            add("Электрооборудование щита", sp[0], "—", pi.brand or "", "шт", pi.quantity or 1,
                "" if pi.brand else "модель уточнить")
    for room in project.rooms:
        for c in room.consumers:
            if c.type in (ConsumerType.breaker, ConsumerType.appliance) or c.type in WEAK:
                continue
            sec = "Электроустановочные изделия и светильники"
            name = SPEC_POINT_NAMES.get(c.type, c.name)
            if c.type == ConsumerType.outlet and "двой" in (c.name or "").lower():
                name = "Розетка штепсельная двухместная с заземляющим контактом, скрытой установки"
            mat = c.material
            typ = mat.name if mat else "—"
            maker = (mat.brand or "") if mat else ""
            add(sec, name, typ, maker, "шт", max(c.quantity, 1), "" if mat else "модель уточнить")
    cable = Counter()
    for l in project.cable_lines:
        if (l.line_group or "") == "weak":
            continue
        cable[(l.cable_type or "").replace("ВВГнг", "ВВГнг(А)-LS")] += l.length_m or 0
    for typ, ln in sorted(cable.items()):
        name = "Кабель силовой, не распространяющий горение" if typ.startswith("ВВГ") else "Кабель связи (витая пара)"
        add("Кабельная продукция", name, typ.replace(".", ","), "", "м", round(ln, 1))
    if boxes_n:
        add("Изделия монтажные", "Коробка распаечная для скрытой установки", "—", "", "шт", boxes_n, "тип уточнить")
    for c in project.consumables:
        if c.item_group in ("box",) and boxes_n:
            continue
        add("Изделия монтажные", c.name, "—", "", c.unit or "шт", c.quantity or 0)

    rows, pos = [], 1
    for sec, items in sections.items():
        rows.append(["", sec, "", "", "", "", "", "", ""])
        for (name, typ, maker, unit, note), qty in items.items():
            q = f"{qty:g}".replace(".", ",")
            rows.append([str(pos), name, typ or "—", "", maker, unit, q, "", note])
            pos += 1
    return rows


def des_range(des: list[str]) -> str:
    """['ЛВС-1', 'ЛВС-2', 'ЛВС-3', 'ЛВС-5'] → 'ЛВС-1…3, 5' (одна точка плана с несколькими кабелями)."""
    if len(des) == 1:
        return des[0]
    groups: "OrderedDict[str, list[int]]" = OrderedDict()
    other = []
    for d in des:
        m = re.match(r"^(.*?)(\d+)$", d)
        if m:
            groups.setdefault(m.group(1), []).append(int(m.group(2)))
        else:
            other.append(d)
    parts = []
    for pref, nums in groups.items():
        nums = sorted(set(nums))
        runs, i = [], 0
        while i < len(nums):
            j = i
            while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
                j += 1
            runs.append(f"{nums[i]}…{nums[j]}" if j > i else str(nums[i]))
            i = j + 1
        parts.append(pref + ", ".join(runs))
    return ", ".join(parts + other)


def collect(db: Session, project: Project, tmp_dir: str) -> dict:
    company = db.query(CompanySettings).first()
    plan_row = db.query(ProjectPlan).filter(ProjectPlan.project_id == project.id).first()
    doc = PlanDoc.model_validate(plan_row.data).model_dump(mode="json") if plan_row else None
    routes, boxes = route_plan_full(doc) if doc else ({}, [])

    lines = sorted(project.cable_lines, key=lambda l: (l.mark_no or 0, l.id))
    line_dicts = [dict(mark=l.mark_no, designation=l.designation or "—", name=l.name, cable=l.cable_type,
                       length=l.length_m, current=l.current_a, breaker=l.breaker_a, group=l.line_group,
                       refs=l.junction_refs, points=l.points_count, plan_line=l.plan_line, power_w=l.power_w or 0)
                  for l in lines]
    by_line_all: dict[str, list[str]] = {}
    for l in line_dicts:
        if l["plan_line"]:
            by_line_all.setdefault(l["plan_line"], []).append(l["designation"])
    by_line = {k: des_range(v) for k, v in by_line_all.items()}
    line_of_point, point_labels, box_line = {}, {}, {}
    if doc:
        for p in doc["points"]:
            r = routes.get(p["id"])
            if r and r.group in by_line:
                line_of_point[p["id"]] = by_line[r.group]
            point_labels[p["id"]] = TYPE_SHORT.get(p["type"], p["type"])
        for b in boxes:
            box_line[b.id] = by_line.get(b.group, "—")

    manager = db.get(User, project.manager_id) if project.manager_id else None
    director = (db.query(User).filter(User.role == UserRole.admin, User.is_active.is_(True)).order_by(User.id).first()
                if hasattr(User, "is_active") else db.query(User).filter(User.role == UserRole.admin).first())
    people = {}
    if manager and manager.full_name:
        people["Разраб."] = _short_name(manager.full_name)
    if director and director.full_name:
        people["Утв."] = _short_name(director.full_name)

    # сети связи — отдельный комплект (collect_ss / app.gost.ss): в ЭОМ только силовые линии
    weak_lines = [l for l in line_dicts if l["group"] == "weak"]
    line_dicts = [l for l in line_dicts if l["group"] != "weak"]
    code = (getattr(project, "doc_code", None) or "").strip() or f"ОБ{project.id}.ЭОМ"
    # шифр вводится в одном поле для обоих комплектов: введённый «….СС» для ЭОМ меняется на «….ЭОМ»
    code = re.sub(r"\.СС$", ".ЭОМ", code)
    obj = project.name + (f"\n{project.address}" if project.address else "")
    input_chain = []
    for pi in sorted(project.panel_items, key=lambda x: x.id):
        m = re.match(r"^(QF|QD|KV)\d+", pi.name)
        d = pi.designation or (m.group(0) if m else None)
        if d and (d in ("QF0", "QD0") or d.startswith("KV")):
            input_chain.append((d, re.sub(r"^(QF|QD|KV)\d+\s*", "", pi.name)))
    box_count = len(boxes) or (project.junction_box_count or 0)
    return dict(
        code=code,
        obj=obj,
        obj_short=project.name,
        building="Электрооборудование и электроосвещение",
        org=(company.company_name if company else "") or "",
        logo=_logo_png(company, tmp_dir),
        city=_city(project.address, company.address if company else None),
        year=str(datetime.now().year),
        people=people,
        font=gost_font_path(),
        plan=doc,
        routes=routes,
        boxes=boxes,
        lines=line_dicts,
        line_of_point=line_of_point,
        point_labels=point_labels,
        box_line=box_line,
        room_names={r["id"]: r["name"] for r in (doc or {}).get("rooms", [])},
        panel_name="ЩР1",
        input_text="Ввод ~230 В, 50 Гц (от ВРУ / счётчика)",
        input_chain=input_chain,
        main_breaker=project.main_breaker_a,
        total_kw=round(project.total_load_kw or 0, 2),
        grounding_note=None,
        spec=build_spec(project, box_count),
        weak_lines=weak_lines,
    )


def ss_code(project: Project) -> str:
    """Шифр комплекта СС: из шифра ЭОМ («АБВ.12.ЭОМ» → «АБВ.12.СС»), иначе «ОБ<id>.СС»."""
    base = (getattr(project, "doc_code", None) or "").strip()
    if not base:
        return f"ОБ{project.id}.СС"
    return re.sub(r"\.?(ЭОМ|СС)$", "", base) + ".СС"


def build_spec_ss(db: Session, project: Project, racks) -> tuple[list[list[str]], dict[str, str]]:
    """Спецификация сетей связи (без цен) и позиции по артикулу для схем шкафов."""
    from app.models.models import Material

    sections: "OrderedDict[str, OrderedDict]" = OrderedDict()

    def add(section, key, name, typ="", maker="", unit="шт", qty=1.0, note=""):
        sec = sections.setdefault(section, OrderedDict())
        if key in sec:
            sec[key][5] += qty
        else:
            sec[key] = [name, typ, maker, unit, note, qty]

    skus = {e.sku for r in racks.racks for e in r.equipment if e.sku} | {r.sku for r in racks.racks if r.sku}
    mats = {m.sku: m for m in db.query(Material).filter(Material.sku.in_(list(skus))).all()} if skus else {}
    ids = {e.material_id for r in racks.racks for e in r.equipment if e.material_id}
    by_id = {m.id: m for m in db.query(Material).filter(Material.id.in_(list(ids))).all()} if ids else {}

    def eq(section, sku, name, qty=1, note="", material_id=None, customer=False):
        m = by_id.get(material_id) if material_id else mats.get(sku)
        key = f"m{material_id}" if material_id else (sku or name) + (":cust" if customer else "")
        add(section, key, m.name if m else name, (m.sku if m else sku) or "—", (m.brand or "") if m else "", "шт",
            qty, "поставка заказчика" if customer else note)
        return key

    for r in racks.racks:
        if r.sku:
            eq("Шкафы и конструктивы", r.sku, r.model)
    equip_pos: dict[int, str] = {}
    for r in racks.racks:
        for e in r.equipment:
            sec = ("Активное сетевое оборудование" if e.kind in ("switch", "router", "wlc", "nvr", "ups", "other") else
                   "Пассивное оборудование СКС" if e.kind in ("patch", "odf") else "Шкафы и конструктивы")
            equip_pos[id(e)] = eq(sec, e.sku, e.name, material_id=e.material_id, customer=e.customer)
    if racks.disks:
        add("Активное сетевое оборудование", "HDD", "Жёсткий диск для видеонаблюдения 4 ТБ", "—", "", "шт",
            racks.disks, "модель уточнить")
    fib = [r for r in racks.racks if r.trunk and r.trunk["medium"] == "ОВ"]
    if fib:
        add("Активное сетевое оборудование", "SFP", "Модуль SFP 1000BASE-LX, одномодовый, LC", "—", "", "шт",
            2 * len(fib), "совместимость с коммутатором")
        add("Пассивное оборудование СКС", "PC-OPT", "Шнур оптический SC/UPC–LC/UPC, одномод., 2 м", "—", "", "шт",
            2 * len(fib))

    ports = [p for r in racks.racks for p in r.ports]
    kinds = {k: sum(1 for p in ports if p.kind == k) for k in ("lan", "wifi", "camera", "access")}
    cords = sum(1 for r in racks.racks for lk in r.links if "патч-корд" in lk.medium)
    if kinds["lan"]:
        add("Пассивное оборудование СКС", "RJ45-OUT", "Розетка информационная RJ-45 кат. 5e, одинарная",
            "—", "", "шт", kinds["lan"], "серию уточнить")
    if cords:
        add("Пассивное оборудование СКС", "PC5E-1M", "Шнур коммутационный (патч-корд) U/UTP кат. 5e, 1 м",
            "PC5E-1M", "", "шт", cords)
    plugs = kinds["wifi"] + kinds["camera"] + (kinds["lan"] * 2 if racks.small else 0)
    if plugs:
        add("Пассивное оборудование СКС", "RJ45", "Вилка RJ-45 кат. 5e (обжим у устройства)", "—", "", "шт", plugs)

    for k, name in (("camera", "Камера видеонаблюдения IP, PoE"), ("wifi", "Точка доступа Wi-Fi, PoE"),
                    ("access", "Комплект точки доступа СКУД (считыватель, контроллер, замок, кнопка выхода, "
                               "блок питания)")):
        if kinds[k]:
            add("Оконечное оборудование", k, name, "—", "", "шт" if k != "access" else "компл.", kinds[k],
                "модель — по смете")

    cable: "OrderedDict[str, float]" = OrderedDict()
    for p in sorted(ports, key=lambda p: p.cable):
        cable[p.cable] = cable.get(p.cable, 0) + (p.length or 0)
    for r in racks.racks:
        if r.trunk:
            cable[r.trunk["cable"]] = cable.get(r.trunk["cable"], 0) + (r.trunk["length"] or 0)
    for typ, ln in cable.items():
        name = "Кабель оптический одномодовый" if "оптич" in typ.lower() else "Кабель связи (витая пара)"
        add("Кабельная продукция", typ, name, typ.replace(".", ","), "", "м", round(ln, 1))

    rows, pos, spec_pos = [], 1, {}
    for sec, items in sections.items():
        rows.append(["", sec, "", "", "", "", "", "", ""])
        for key, (name, typ, maker, unit, note, qty) in items.items():
            q = f"{qty:g}".replace(".", ",")
            rows.append([str(pos), name, typ or "—", "", maker, unit, q, "", note])
            spec_pos[key] = str(pos)
            pos += 1
    for r in racks.racks:  # позиция по самому оборудованию (для фасадов шкафов)
        for e in r.equipment:
            if id(e) in equip_pos and equip_pos[id(e)] in spec_pos:
                spec_pos[f"eq:{id(e)}"] = spec_pos[equip_pos[id(e)]]
    return rows, spec_pos


def collect_ss(db: Session, project: Project, tmp_dir: str) -> dict:
    """Данные комплекта сетей связи: общие реквизиты + шкафы, кроссировка, спецификация."""
    from app.services.racks import build_racks

    data = collect(db, project, tmp_dir)
    plan = build_racks(db, project, data["plan"], data["routes"])
    spec, spec_pos = build_spec_ss(db, project, plan)
    data.update(
        code=ss_code(project),
        building="Сети связи (СКС, ЛВС, видеонаблюдение, СКУД)",
        racks=plan,
        rack_names={r.id: r.name for r in plan.racks},
        lines=data["weak_lines"],
        spec=spec,
        spec_pos=spec_pos,
    )
    return data
