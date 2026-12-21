"""Монтажная схема щита, расключение РК и кабельный журнал (с маркировкой)."""

from __future__ import annotations

import re

import math
from collections import defaultdict
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from app.models.models import CompanySettings, Project
from app.services import pdf as pdf_svc


INK = colors.HexColor("#0F172A")
MUTED = colors.HexColor("#64748B")
LINE = colors.HexColor("#94A3B8")
FILL = colors.HexColor("#F1F5F9")
FILL_IN = colors.HexColor("#CCFBF1")
FILL_OUT = colors.HexColor("#FEF3C7")
FILL_DIF = colors.HexColor("#DCFCE7")
ACCENT = colors.HexColor("#0F766E")
MARK_BG = colors.HexColor("#FACC15")
L_COL = colors.HexColor("#DC2626")
N_COL = colors.HexColor("#2563EB")
PE_COL = colors.HexColor("#16A34A")


def _fonts() -> tuple[str, str]:
    pdf_svc._setup_fonts()
    return pdf_svc.FONT, pdf_svc.FONT_BOLD


def _clip(text: str, n: int) -> str:
    text = (text or "").strip()
    if len(text) <= n:
        return text
    return text[: max(0, n - 1)] + "…"


def _header(c: canvas.Canvas, w: float, h: float, title: str, subtitle: str):
    font, bold = _fonts()
    c.setFillColor(ACCENT)
    c.setFont(bold, 15)
    c.drawString(12 * mm, h - 14 * mm, title)
    c.setFillColor(MUTED)
    c.setFont(font, 8)
    c.drawString(12 * mm, h - 20 * mm, subtitle)
    c.setStrokeColor(LINE)
    c.setLineWidth(0.5)
    c.line(10 * mm, h - 23 * mm, w - 10 * mm, h - 23 * mm)


def _footer(c: canvas.Canvas, w: float, project: Project, sheet: str):
    font, _ = _fonts()
    c.setFillColor(MUTED)
    c.setFont(font, 7)
    c.drawString(12 * mm, 6 * mm, _clip(f"{project.name or ''}  ·  {datetime.now():%d.%m.%Y}", 80))
    c.drawRightString(w - 12 * mm, 6 * mm, sheet)


def _mark_badge(c: canvas.Canvas, x: float, y: float, mark: int | str, r: float = 4.2 * mm):
    font, bold = _fonts()
    c.setFillColor(MARK_BG)
    c.setStrokeColor(INK)
    c.setLineWidth(0.8)
    c.circle(x, y, r, fill=1, stroke=1)
    c.setFillColor(INK)
    c.setFont(bold, 8)
    c.drawCentredString(x, y - 2.2 * mm, str(mark))


def _sorted_lines(project: Project) -> list:
    lines = list(project.cable_lines or [])
    lines.sort(key=lambda l: (l.mark_no is None, l.mark_no or 0, l.id or 0))
    return lines


def _room_name(project: Project, room_id: int | None) -> str:
    if not room_id or not project.rooms:
        return ""
    ro = next((r for r in project.rooms if r.id == room_id), None)
    return ro.name if ro else ""


# ── монтажная схема щита (DIN-рейки, «живые» автоматы как у Разряда) ──────────


PE_YELLOW = colors.HexColor("#EAB308")


def _curve_for(amps: int) -> str:
    """Кривая расцепителя: освещение B, розетки/силы C."""
    if amps <= 10:
        return "B"
    return "C"


def _amps_from_text(text: str | None) -> int | None:
    if not text:
        return None
    for token in text.replace(",", " ").replace("×", " ").split():
        t = token.upper().replace("А", "A")
        if t.endswith("A") and t[:-1].isdigit():
            return int(t[:-1])
    return None


def _panel_meta(project: Project) -> dict[str, dict]:
    """brand/modules из panel_items по designation (корпус щита пропускаем)."""
    meta: dict[str, dict] = {}
    for it in project.panel_items or []:
        des = (it.designation or "").strip()
        if not des:
            continue
        cat = (it.category or "").lower()
        if "корпус" in cat or "щит" in cat:
            continue
        meta[des] = {
            "brand": it.brand or "ABB",
            "modules": max(1, it.modules or 1),
            "name": it.name or "",
        }
    return meta


def _build_panel_devices(project: Project) -> list[dict]:
    """
    Монтажный порядок как у Разряда:
    QF0 ввод → KV реле → QD0 УЗО → отходящие из cable_lines.
    """
    lines = [l for l in _sorted_lines(project) if (getattr(l, "line_group", None) or "power") != "weak"]
    meta = _panel_meta(project)
    main_a = project.main_breaker_a or 40
    devices: list[dict] = []

    def brand_for(des: str, default: str = "ABB") -> str:
        return (meta.get(des) or {}).get("brand") or default

    def mods_for(des: str, default: int) -> int:
        return int((meta.get(des) or {}).get("modules") or default)

    # — вводная цепь —
    devices.append({
        "des": "QF0",
        "rating": f"{_curve_for(main_a)}{main_a}",
        "rating2": "",
        "brand": brand_for("QF0"),
        "kind": "breaker",
        "modules": mods_for("QF0", 2),
        "role": "in",
        "mark": None,
        "cable": "",
        "name": "Ввод",
    })
    if (project.relay_count or 1) > 0 or "KV1" in meta or "KV" in meta:
        devices.append({
            "des": "KV1",
            "rating": "U~",
            "rating2": "230V",
            "brand": brand_for("KV1", "Digitop"),
            "kind": "relay",
            "modules": mods_for("KV1", 2),
            "role": "in",
            "mark": None,
            "cable": "",
            "name": "Реле напряжения",
        })
    if (project.rcd_count if project.rcd_count is not None else 1) > 0 or "QD0" in meta:
        rcd_name = (meta.get("QD0") or {}).get("name") or ""
        rcd_a = max(_amps_from_text(rcd_name) or 0, main_a, 40)
        leak = re.search(r"(\d+)\s*мА", rcd_name)
        devices.append({
            "des": "QD0",
            "rating": f"{rcd_a}А",
            "rating2": f"{leak.group(1) if leak else 100}мА",
            "brand": brand_for("QD0"),
            "kind": "rcd",
            "modules": mods_for("QD0", 2),
            "role": "in",
            "mark": None,
            "cable": "",
            "name": "УЗО ввода",
        })

    # — отходящие линии —
    for ln in lines:
        des = (ln.designation or "").strip() or f"QF{ln.mark_no or ''}"
        is_dif = des.upper().startswith("QD") and des.upper() != "QD0"
        amps = ln.breaker_a or 16
        if is_dif:
            rating, rating2 = f"{amps}А", "30мА"
            kind, default_mods = "rcd", 2
        else:
            rating, rating2 = f"{_curve_for(amps)}{amps}", ""
            kind, default_mods = "breaker", 1
        devices.append({
            "des": des,
            "rating": rating,
            "rating2": rating2,
            "brand": brand_for(des),
            "kind": kind,
            "modules": mods_for(des, default_mods),
            "role": "out",
            "mark": ln.mark_no,
            "cable": ln.cable_type or "",
            "name": ln.name or "",
        })
    return devices


def _draw_pe_bus(c: canvas.Canvas, x0: float, x1: float, y: float, width: float = 2.4):
    """Желто-зелёная штриховка шины PE."""
    c.setStrokeColor(PE_COL)
    c.setLineWidth(width)
    c.line(x0, y, x1, y)
    c.setStrokeColor(PE_YELLOW)
    c.setLineWidth(width * 0.45)
    step = 2.2 * mm
    x = x0
    while x < x1:
        c.line(x, y, min(x + 1.1 * mm, x1), y)
        x += step


def _draw_din_module(
    c: canvas.Canvas,
    x: float,
    y: float,
    mw: float,
    mh: float,
    *,
    designation: str,
    rating: str,
    brand: str,
    kind: str = "breaker",  # breaker | rcd | relay | blank
    rating2: str = "",
):
    """Один модуль на DIN: серый/чёрный корпус, рычаг ON, номинал, бренд."""
    font, bold = _fonts()
    body = colors.HexColor("#D1D5DB") if kind != "blank" else colors.HexColor("#F8FAFC")
    face = colors.HexColor("#E5E7EB") if kind != "blank" else colors.HexColor("#F1F5F9")
    top = {
        "breaker": colors.HexColor("#111827"),
        "rcd": colors.HexColor("#14532D"),
        "relay": colors.HexColor("#78350F"),
        "blank": colors.HexColor("#CBD5E1"),
    }.get(kind, INK)

    # корпус
    c.setFillColor(body)
    c.setStrokeColor(INK)
    c.setLineWidth(0.75)
    c.roundRect(x, y, mw, mh, 0.8 * mm, fill=1, stroke=1)

    # лицевая панель
    inset = 0.9 * mm
    c.setFillColor(face)
    c.setStrokeColor(colors.HexColor("#9CA3AF"))
    c.setLineWidth(0.4)
    c.roundRect(x + inset, y + inset, mw - 2 * inset, mh - 2 * inset - 2.8 * mm, 0.5 * mm, fill=1, stroke=1)

    # верхняя крышка / планка
    c.setFillColor(top)
    c.rect(x, y + mh - 3.4 * mm, mw, 3.4 * mm, fill=1, stroke=0)
    c.setStrokeColor(INK)
    c.setLineWidth(0.6)
    c.line(x, y + mh - 3.4 * mm, x + mw, y + mh - 3.4 * mm)

    if kind == "blank":
        c.setFillColor(MUTED)
        c.setFont(font, 5)
        c.drawCentredString(x + mw / 2, y + mh / 2 - 1 * mm, "резерв")
        return

    # винты клемм
    c.setFillColor(colors.HexColor("#6B7280"))
    c.setStrokeColor(colors.HexColor("#374151"))
    c.setLineWidth(0.3)
    for sx in (x + mw * 0.28, x + mw * 0.72):
        c.circle(sx, y + mh - 5.4 * mm, 1.0 * mm, fill=1, stroke=1)
        c.circle(sx, y + 3.4 * mm, 1.0 * mm, fill=1, stroke=1)

    # рычажок ON (вверх)
    lever_w = max(4.5 * mm, mw * 0.38)
    lever_h = 6.2 * mm
    lx = x + (mw - lever_w) / 2
    ly = y + mh * 0.48
    if kind == "rcd":
        lever_col = colors.HexColor("#16A34A")
    elif kind == "relay":
        lever_col = colors.HexColor("#D97706")
    else:
        lever_col = colors.HexColor("#1F2937")
    c.setFillColor(lever_col)
    c.setStrokeColor(INK)
    c.setLineWidth(0.55)
    c.roundRect(lx, ly, lever_w, lever_h, 0.7 * mm, fill=1, stroke=1)
    # «язычок» рычага
    c.setFillColor(colors.HexColor("#F3F4F6"))
    c.roundRect(lx + 0.7 * mm, ly + lever_h - 2.2 * mm, lever_w - 1.4 * mm, 1.4 * mm, 0.3 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(bold, 4.2)
    c.drawCentredString(lx + lever_w / 2, ly + 1.5 * mm, "ON")

    # зелёный акцент УЗО/диф — тест-кнопка
    if kind == "rcd":
        c.setFillColor(colors.HexColor("#22C55E") )
        c.setStrokeColor(colors.HexColor("#14532D"))
        c.circle(x + mw * 0.82, y + mh * 0.42, 1.3 * mm, fill=1, stroke=1)
        c.setFillColor(INK)
        c.setFont(font, 3.5)
        c.drawCentredString(x + mw * 0.82, y + mh * 0.42 - 3.2 * mm, "T")

    # номинал
    c.setFillColor(INK)
    fs = 7.5 if mw >= 11 * mm else 5.8
    c.setFont(bold, fs)
    c.drawCentredString(x + mw / 2, y + mh * 0.34, rating)
    if rating2:
        c.setFillColor(colors.HexColor("#166534") if kind == "rcd" else MUTED)
        c.setFont(bold, 5)
        c.drawCentredString(x + mw / 2, y + mh * 0.34 - 3.2 * mm, rating2)

    # бренд
    c.setFillColor(MUTED)
    c.setFont(font, 4.2)
    c.drawCentredString(x + mw / 2, y + 5.8 * mm, _clip(brand or "ABB", 10))

    # обозначение над модулем
    c.setFillColor(INK)
    c.setFont(bold, 6.5)
    c.drawCentredString(x + mw / 2, y + mh + 2.4 * mm, designation)


def _draw_outgoing_label(
    c: canvas.Canvas,
    cx: float,
    y_top: float,
    *,
    mark: int | str | None,
    cable: str,
    name: str,
):
    """Под отходящим: жёлтая бирка + кабель + название линии."""
    font, bold = _fonts()
    if mark is not None:
        c.setStrokeColor(L_COL)
        c.setLineWidth(1.1)
        c.line(cx, y_top + 0.5 * mm, cx, y_top - 3.5 * mm)
        _mark_badge(c, cx, y_top - 7.5 * mm, mark, 3.8 * mm)
        ty = y_top - 13.5 * mm
    else:
        ty = y_top - 4 * mm
    c.setFillColor(INK)
    c.setFont(bold, 4.5)
    c.drawCentredString(cx, ty, _clip(f"[{cable}]" if cable else "", 16))
    c.setFillColor(MUTED)
    c.setFont(font, 4)
    # «Розетки — Комната» → две строки, каждая в ширину модуля, чтобы соседние подписи не слипались
    for k, part in enumerate([x for x in (name or "").split(" — ") if x][:2]):
        c.drawCentredString(cx, ty - (3.2 + 2.4 * k) * mm, _clip(part, 13))


_TITLES = {
    "generate_panel_scheme_pdf": "Монтажная схема щита",
    "generate_weak_panel_scheme_pdf": "Схема слаботочного шкафа",
    "generate_junction_scheme_pdf": "Схема распаечных коробок",
    "generate_cable_journal_pdf": "Кабельный журнал",
}


def _meta(c: canvas.Canvas, project: Project, company) -> None:
    """Заголовок, автор и программа в свойствах PDF — вместо «untitled / anonymous»."""
    import inspect

    fn = inspect.stack()[1].function
    c.setTitle(f"{_TITLES.get(fn, 'Схема')} — {project.name}")
    c.setAuthor((company.company_name if company else None) or "Alexandria")
    c.setCreator("Alexandria")


def generate_panel_scheme_pdf(project: Project, company: CompanySettings | None, output_path: str) -> str:
    font, bold = _fonts()
    w, h = landscape(A4)
    c = canvas.Canvas(output_path, pagesize=landscape(A4))
    _meta(c, project, company)
    company_name = (company.company_name if company else None) or "Alexandria"
    lines = [l for l in _sorted_lines(project) if (getattr(l, "line_group", None) or "power") != "weak"]
    devices = _build_panel_devices(project)
    total_mods = project.panel_modules or 18

    # модулей на рейку: по размеру щита (12/18/24…)
    if total_mods <= 12:
        per_rail = 12
    elif total_mods <= 18:
        per_rail = 18
    elif total_mods <= 24:
        per_rail = 12
    else:
        per_rail = 18
    per_rail = min(18, per_rail)

    rails: list[list[dict]] = [[]]
    used = 0
    for d in devices:
        need = d["modules"]
        if used + need > per_rail and rails[-1]:
            rails.append([])
            used = 0
        rails[-1].append(d)
        used += need

    rails_per_page = 2
    pages = max(1, math.ceil(len(rails) / rails_per_page))
    module_pitch = 13.2 * mm
    module_h = 40 * mm
    left = 14 * mm

    for page in range(pages):
        page_rails = rails[page * rails_per_page : (page + 1) * rails_per_page]
        _header(
            c, w, h,
            "Монтажная схема щита",
            f"{company_name}  ·  {project.name or '—'}  ·  ввод {project.main_breaker_a or 40}А  ·  "
            f"{len(lines)} линий  ·  щит {total_mods} мод.  ·  вид спереди DIN",
        )
        c.setFillColor(MUTED)
        c.setFont(font, 7)
        c.drawString(
            12 * mm, h - 28 * mm,
            "QF0 → KV → QD0 → отходящие. Жёлтая бирка — номер линии в кабельном журнале. Шины: L / N / PE.",
        )

        # легенда цветов
        lx = w - 62 * mm
        legend = [(L_COL, "L фаза", False), (N_COL, "N ноль", False), (PE_COL, "PE земля", True)]
        for i, (col, lab, is_pe) in enumerate(legend):
            yy = h - 30 * mm - i * 5 * mm
            if is_pe:
                _draw_pe_bus(c, lx, lx + 11 * mm, yy, 2.6)
            else:
                c.setStrokeColor(col)
                c.setLineWidth(2.6)
                c.line(lx, yy, lx + 11 * mm, yy)
            c.setFillColor(INK)
            c.setFont(font, 7)
            c.drawString(lx + 13 * mm, yy - 1.5 * mm, lab)

        # модули стоят на рейке и растут вверх: верх модулей — под шапкой и легендой
        rail_top = h - 44 * mm - module_h - 9 * mm
        rail_gap = module_h + 40 * mm

        for ri, rail_devs in enumerate(page_rails):
            rail_no = page * rails_per_page + ri + 1
            ry = rail_top - ri * rail_gap
            rail_w = per_rail * module_pitch + 6 * mm

            # подпись рейки
            c.setFillColor(INK)
            c.setFont(bold, 8)
            c.drawString(left, ry + module_h + 7 * mm, f"Рейка {rail_no}")

            # металлическая DIN-рейка под модулями
            c.setFillColor(colors.HexColor("#94A3B8"))
            c.setStrokeColor(colors.HexColor("#475569"))
            c.setLineWidth(0.7)
            c.roundRect(left - 2 * mm, ry - 3.5 * mm, rail_w, 7 * mm, 1 * mm, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.rect(left, ry - 1.2 * mm, rail_w - 4 * mm, 2.2 * mm, fill=1, stroke=0)

            # горизонтальные шины над рейкой (гребёнка L + N/PE справа)
            bus_y_l = ry + module_h + 1.2 * mm
            first_x = left + 2 * mm
            last_x = left + 2 * mm + sum(d["modules"] for d in rail_devs) * module_pitch - module_pitch * 0.35
            if rail_devs:
                c.setStrokeColor(L_COL)
                c.setLineWidth(2.0)
                c.line(first_x, bus_y_l, max(first_x + 8 * mm, last_x), bus_y_l)

            # N / PE шины справа
            bus_x = left + rail_w + 8 * mm
            for bi, (col, lab, is_pe) in enumerate([
                (L_COL, "L", False),
                (N_COL, "N", False),
                (PE_COL, "PE", True),
            ]):
                by = ry + module_h * 0.62 - bi * 8 * mm
                if is_pe:
                    _draw_pe_bus(c, bus_x, bus_x + 20 * mm, by, 3.0)
                else:
                    c.setStrokeColor(col)
                    c.setLineWidth(3.0)
                    c.line(bus_x, by, bus_x + 20 * mm, by)
                c.setFillColor(INK)
                c.setFont(bold, 8)
                c.drawString(bus_x + 22 * mm, by - 2 * mm, lab)

            # модули на рейке
            mx = left + 2 * mm
            for d in rail_devs:
                mw = d["modules"] * module_pitch - 1.4 * mm
                _draw_din_module(
                    c, mx, ry, mw, module_h,
                    designation=d["des"],
                    rating=d["rating"],
                    brand=d["brand"],
                    kind=d["kind"],
                    rating2=d.get("rating2") or "",
                )
                # капля L от гребёнки к верхним клеммам
                if d["role"] in ("in", "out") and d["kind"] != "blank":
                    c.setStrokeColor(L_COL)
                    c.setLineWidth(1.0)
                    c.line(mx + mw / 2, bus_y_l, mx + mw / 2, ry + module_h - 0.3 * mm)

                if d["role"] == "out":
                    _draw_outgoing_label(
                        c, mx + mw / 2, ry,
                        mark=d.get("mark"),
                        cable=d.get("cable") or "",
                        name=d.get("name") or "",
                    )
                elif d["role"] == "in":
                    c.setFillColor(MUTED)
                    c.setFont(font, 4.5)
                    c.drawCentredString(mx + mw / 2, ry - 4 * mm, _clip(d.get("name") or "", 16))

                mx += d["modules"] * module_pitch

            # пустые слоты (резерв)
            filled = sum(d["modules"] for d in rail_devs)
            while filled < per_rail:
                mw = module_pitch - 1.4 * mm
                _draw_din_module(
                    c, mx, ry, mw, module_h,
                    designation="", rating="", brand="", kind="blank",
                )
                mx += module_pitch
                filled += 1

        if not devices and page == 0:
            c.setFillColor(MUTED)
            c.setFont(font, 11)
            c.drawCentredString(w / 2, h / 2, "Нет комплектации щита — добавьте точки и пересчитайте объект")

        _footer(c, w, project, f"{page + 1}/{pages}")
        c.showPage()

    c.save()
    return output_path


# ── расключение РК ───────────────────────────────────────────────────────────


def _box_groups(project: Project) -> list[dict]:
    rooms = list(project.rooms or [])
    groups: list[dict] = []
    # коробки, расставленные по плану: точки сгруппированы по «РК-n»
    plan_boxes: dict[str, dict] = {}
    for room in rooms:
        for p in room.consumers or []:
            box = getattr(p, "junction_box", None)
            if box:
                plan_boxes.setdefault(box, {"room": room.name, "points": []})["points"].append(p)

    def _num(box: str) -> int:
        tail = box.rsplit("-", 1)[-1]
        return int(tail) if tail.isdigit() else 0

    for box in sorted(plan_boxes, key=_num):
        feeder = next((l for l in (project.cable_lines or []) if box in (l.junction_refs or "").split(", ")), None)
        groups.append({"num": _num(box), "room": plan_boxes[box]["room"], "points": plan_boxes[box]["points"], "feeder": feeder})
    box_no = max((_num(b) for b in plan_boxes), default=0) + 1
    for room in rooms:
        points = [
            p for p in (room.consumers or [])
            # точки плана без коробки (техника, слаботочка) в расключение коробок не попадают
            if getattr(p.type, "value", "") != "breaker" and not getattr(p, "plan_id", None)
        ]
        if not points:
            continue
        chunk = 5
        for i in range(0, len(points), chunk):
            part = points[i : i + chunk]
            feeders = [l for l in (project.cable_lines or []) if l.room_id == room.id]
            groups.append({
                "num": box_no,
                "room": room.name,
                "points": part,
                "feeder": feeders[min(i // chunk, len(feeders) - 1)] if feeders else None,
            })
            box_no += 1
    if not groups:
        by_room: dict[str, list] = defaultdict(list)
        for line in project.cable_lines or []:
            key = _room_name(project, line.room_id) or "Объект"
            by_room[key].append(line)
        for room_name, ls in by_room.items():
            groups.append({"num": box_no, "room": room_name, "points": ls, "feeder": ls[0] if ls else None})
            box_no += 1
    return groups


def _point_label(p) -> tuple[str, str]:
    name = getattr(p, "name", None) or str(p)
    qty = getattr(p, "quantity", 1) or 1
    ptype = getattr(p, "type", None)
    if ptype is not None and hasattr(ptype, "value"):
        kind = {"outlet": "Розетка", "switch": "Выключатель", "light": "Свет", "appliance": "Нагрузка"}.get(
            ptype.value, ptype.value
        )
    else:
        kind = "Линия"
        if hasattr(p, "cable_type"):
            kind = "Кабель"
    title = f"{name} ×{qty}" if qty > 1 else name
    extra = getattr(p, "cable_type", None) or getattr(p, "designation", None) or ""
    if hasattr(p, "mark_no") and p.mark_no:
        extra = f"бирка {p.mark_no}" + (f" · {extra}" if extra else "")
    return f"{kind}: {title}", extra


def generate_junction_scheme_pdf(project: Project, company: CompanySettings | None, output_path: str) -> str:
    font, bold = _fonts()
    w, h = landscape(A4)
    c = canvas.Canvas(output_path, pagesize=landscape(A4))
    _meta(c, project, company)
    company_name = (company.company_name if company else None) or "Alexandria"
    groups = _box_groups(project)

    if not groups:
        _header(c, w, h, "Расключение распредкоробок", f"{company_name}  ·  {project.name or '—'}")
        c.setFillColor(MUTED)
        c.setFont(font, 12)
        c.drawCentredString(w / 2, h / 2, "Нет данных — добавьте комнаты и точки")
        _footer(c, w, project, "1/1")
        c.showPage()
        c.save()
        return output_path

    for page, g in enumerate(groups):
        feeder = g.get("feeder")
        mark = getattr(feeder, "mark_no", None) if feeder else None
        des = getattr(feeder, "designation", None) if feeder else None
        _header(
            c, w, h,
            f"РК-{g['num']} · {g['room']}",
            f"{company_name}  ·  {project.name or '—'}  ·  питание: {des or '—'}  ·  бирка {mark or '—'}",
        )

        in_w, in_h = 100 * mm, 16 * mm
        in_x = (w - in_w) / 2
        in_y = h - 42 * mm
        feeder_txt = "от щита"
        if feeder is not None:
            feeder_txt = f"от щита: [{getattr(feeder, 'cable_type', '')}] {getattr(feeder, 'name', '')}"
        c.setFillColor(FILL_IN)
        c.setStrokeColor(INK)
        c.roundRect(in_x, in_y, in_w, in_h, 2 * mm, fill=1, stroke=1)
        c.setFillColor(INK)
        c.setFont(bold, 9)
        c.drawCentredString(w / 2, in_y + 9 * mm, "ПИТАНИЕ")
        c.setFont(font, 7)
        c.drawCentredString(w / 2, in_y + 3 * mm, _clip(feeder_txt, 55))
        if mark:
            _mark_badge(c, in_x + 8 * mm, in_y + in_h / 2, mark)

        pad_w, pad_h = 52 * mm, 20 * mm
        pads = [("L · фаза", "коричневый/чёрный", L_COL), ("N · ноль", "синий", N_COL), ("PE · земля", "жёлто-зелёный", PE_COL)]
        total = 3 * pad_w + 2 * 8 * mm
        pad_x0 = (w - total) / 2
        pad_y = in_y - 12 * mm - pad_h
        c.setStrokeColor(INK)
        c.setLineWidth(1.2)
        c.line(w / 2, in_y, w / 2, pad_y + pad_h + 6 * mm)
        c.line(pad_x0 + pad_w / 2, pad_y + pad_h + 6 * mm, pad_x0 + 2 * (pad_w + 8 * mm) + pad_w / 2, pad_y + pad_h + 6 * mm)

        for i, (title, color_name, border) in enumerate(pads):
            px = pad_x0 + i * (pad_w + 8 * mm)
            c.setStrokeColor(border)
            c.setFillColor(FILL)
            c.setLineWidth(1.5)
            c.roundRect(px, pad_y, pad_w, pad_h, 2 * mm, fill=1, stroke=1)
            c.setFillColor(INK)
            c.setFont(bold, 9)
            c.drawCentredString(px + pad_w / 2, pad_y + 11 * mm, title)
            c.setFont(font, 6)
            c.drawCentredString(px + pad_w / 2, pad_y + 4 * mm, color_name)

        points = g.get("points") or []
        c.setFillColor(INK)
        c.setFont(bold, 10)
        c.drawString(12 * mm, pad_y - 10 * mm, "Куда идёт:")
        cols = 3
        cell_w = (w - 24 * mm) / cols
        cell_h = 18 * mm
        start_y = pad_y - 16 * mm - cell_h
        for i, p in enumerate(points):
            col = i % cols
            row = i // cols
            bx = 12 * mm + col * cell_w
            by = start_y - row * (cell_h + 4 * mm)
            title, extra = _point_label(p)
            c.setFillColor(FILL_OUT)
            c.setStrokeColor(INK)
            c.setLineWidth(1)
            c.roundRect(bx, by, cell_w - 3 * mm, cell_h, 1.5 * mm, fill=1, stroke=1)
            c.setFillColor(INK)
            c.setFont(bold, 7)
            c.drawString(bx + 2 * mm, by + 10 * mm, _clip(title, 36))
            c.setFont(font, 6)
            c.setFillColor(MUTED)
            c.drawString(bx + 2 * mm, by + 3 * mm, _clip(extra, 36))

        c.setFillColor(MUTED)
        c.setFont(font, 7)
        c.drawString(12 * mm, 12 * mm, "L→L, N→N, PE→PE в своей клемме. Не смешивать.")
        _footer(c, w, project, f"{page + 1}/{len(groups)}")
        c.showPage()

    c.save()
    return output_path


# ── кабельный журнал PDF ─────────────────────────────────────────────────────


def generate_cable_journal_pdf(project: Project, company: CompanySettings | None, output_path: str) -> str:
    font, bold = _fonts()
    w, h = A4
    c = canvas.Canvas(output_path, pagesize=A4)
    _meta(c, project, company)
    company_name = (company.company_name if company else None) or "Alexandria"
    lines = _sorted_lines(project)

    power = [l for l in lines if (l.line_group or "power") == "power"]
    lighting = [l for l in lines if (l.line_group or "") == "lighting"]
    weak = [l for l in lines if (l.line_group or "") == "weak"]

    # сводка сечений
    by_type: dict[str, float] = defaultdict(float)
    for l in lines:
        by_type[l.cable_type or "?"] += l.length_m or 0

    def draw_section(title: str, items: list, start_y: float) -> float:
        nonlocal c
        y = start_y
        c.setFillColor(ACCENT)
        c.setFont(bold, 10)
        c.drawString(14 * mm, y, f"{title}  ({len(items)} лин.)")
        y -= 6 * mm
        # header
        c.setFillColor(MUTED)
        c.setFont(font, 6)
        headers = [("№", 14), ("Авт.", 28), ("Кабель", 55), ("м", 72), ("Клемма", 88), ("РК", 110), ("Линия", 130)]
        for lab, x in headers:
            c.drawString(x * mm, y, lab)
        y -= 2 * mm
        c.setStrokeColor(LINE)
        c.line(12 * mm, y, w - 12 * mm, y)
        y -= 5 * mm

        for ln in items:
            if y < 28 * mm:
                _footer(c, w, project, "…")
                c.showPage()
                _header(
                    c, w, h,
                    "Кабельный журнал",
                    f"{company_name}  ·  {project.name or '—'}  ·  продолжение",
                )
                y = h - 32 * mm

            mark = ln.mark_no if ln.mark_no is not None else "—"
            _mark_badge(c, 17 * mm, y + 1 * mm, mark, 3.5 * mm)
            c.setFillColor(INK)
            c.setFont(bold, 7)
            c.drawString(28 * mm, y, _clip(ln.designation or f"{ln.breaker_a}А", 10))
            c.setFont(font, 7)
            c.drawString(55 * mm, y, _clip(f"[{ln.cable_type}]", 18))
            c.drawString(72 * mm, y, f"{ln.length_m:g}")
            c.drawString(88 * mm, y, _clip(ln.terminal or "—", 12))
            c.drawString(110 * mm, y, _clip(ln.junction_refs or "—", 12))
            c.setFont(bold, 7)
            c.drawString(130 * mm, y, _clip(ln.name, 42))
            y -= 7 * mm
        return y - 4 * mm

    _header(
        c, w, h,
        f"Кабельный журнал · {len(lines)}",
        f"{company_name}  ·  {project.name or '—'}  ·  каждая линия промаркирована биркой",
    )
    y = h - 32 * mm
    if power:
        y = draw_section("СИЛОВЫЕ ЛИНИИ 220/380 V", power, y)
    if lighting:
        y = draw_section("ЛИНИИ ОСВЕЩЕНИЯ", lighting, y)
    if weak:
        y = draw_section("СЛАБОТОЧНЫЕ ЛИНИИ (LAN / оптика)", weak, y)

    if y < 50 * mm:
        _footer(c, w, project, "1")
        c.showPage()
        _header(c, w, h, "Кабельный журнал — спецификация", f"{company_name}  ·  {project.name or '—'}")
        y = h - 32 * mm

    c.setFillColor(ACCENT)
    c.setFont(bold, 10)
    c.drawString(14 * mm, y, "Спецификация кабеля")
    y -= 7 * mm
    c.setFillColor(INK)
    c.setFont(font, 8)
    for ct, meters in sorted(by_type.items(), key=lambda x: -x[1]):
        spare = round(meters * 1.1, 1)
        c.drawString(16 * mm, y, f"{ct}")
        c.drawRightString(w - 16 * mm, y, f"{meters:g} м  (+10% → {spare:g} м)")
        y -= 5 * mm

    y -= 4 * mm
    c.setFillColor(MUTED)
    c.setFont(font, 7)
    c.drawString(14 * mm, y, "Бирка на кабеле = номер в журнале = автомат/порт на схеме щита.")
    _footer(c, w, project, "конец")
    c.showPage()
    c.save()
    return output_path


def generate_weak_panel_scheme_pdf(project: Project, company: CompanySettings | None, output_path: str) -> str:
    """Схема слаботочного щита / кросса: патч-панель с портами ЛВС-n / ВН-n / СКУД-n, не DIN-автоматы."""
    font, bold = _fonts()
    w, h = landscape(A4)
    c = canvas.Canvas(output_path, pagesize=landscape(A4))
    _meta(c, project, company)
    company_name = (company.company_name if company else None) or "Alexandria"
    lines = [l for l in _sorted_lines(project) if (getattr(l, "line_group", None) or "") == "weak"]

    def start_page(title: str, subtitle: str) -> None:
        _header(c, w, h, title, subtitle)

    start_page(
        "Схема слаботочного щита (кросс)",
        f"{company_name}  ·  {project.name or '—'}  ·  {len(lines)} портов / линий",
    )
    y = h - 28 * mm
    c.setFillColor(MUTED)
    c.setFont(font, 8)
    c.drawString(
        14 * mm, y,
        "Патч-панель 19\": порт = обозначение линии (ЛВС-n, ВН-n, СКУД-n) / бирка №. Силовой щит — отдельный документ «Схема щита».",
    )
    y -= 10 * mm

    if not lines:
        c.setFillColor(INK)
        c.setFont(bold, 11)
        c.drawString(14 * mm, y, "Нет слаботочных линий. Добавьте точки «Слаботочка» в комнатах и пересчитайте.")
        _footer(c, w, project, "1")
        c.save()
        return output_path

    cols = 12
    port_h = 14 * mm
    panel_x = 14 * mm
    panel_w = w - 28 * mm
    port_w = (panel_w - 10 * mm) / cols
    page = 1
    i = 0
    while i < len(lines):
        panel_top = y
        panel_y = 28 * mm
        panel_h = panel_top - panel_y
        c.setStrokeColor(LINE)
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.setLineWidth(1.2)
        c.roundRect(panel_x, panel_y, panel_w, panel_h, 2, fill=1, stroke=1)
        c.setFillColor(ACCENT)
        c.setFont(bold, 9)
        c.drawString(panel_x + 4 * mm, panel_y + panel_h - 7 * mm, "Патч-панель / кросс  ·  вид спереди")

        start_y = panel_y + panel_h - 16 * mm
        rows_fit = max(1, int((start_y - (panel_y + 10 * mm)) // (port_h + 4 * mm)))
        slots = rows_fit * cols
        chunk = lines[i : i + slots]
        for j, ln in enumerate(chunk):
            row, col = divmod(j, cols)
            px = panel_x + 5 * mm + col * port_w
            py = start_y - row * (port_h + 4 * mm) - port_h
            c.setFillColor(colors.HexColor("#111827"))
            c.rect(px + 1 * mm, py + 5 * mm, port_w - 2 * mm, 6 * mm, fill=1, stroke=0)
            c.setFillColor(colors.HexColor("#F5C518"))
            c.setFont(bold, 6)
            c.drawCentredString(px + port_w / 2, py + 6.5 * mm, (ln.designation or f"P{i + j + 1}")[:6])
            c.setFillColor(INK)
            c.setFont(font, 5.5)
            mark = ln.mark_no if ln.mark_no is not None else i + j + 1
            c.drawCentredString(px + port_w / 2, py + 1.5 * mm, f"№{mark}")
            c.setFillColor(MUTED)
            c.setFont(font, 4.5)
            c.drawCentredString(px + port_w / 2, py + 11.5 * mm, _clip(ln.cable_type or "", 10))

        c.setFillColor(MUTED)
        c.setFont(font, 7)
        c.drawString(panel_x + 4 * mm, panel_y + 4 * mm, "ЛВС/ВН/СКУД-n = порт патч-панели; бирка № = кабельный журнал.")
        _footer(c, w, project, str(page))
        i += len(chunk)
        if i < len(lines):
            c.showPage()
            page += 1
            start_page(
                "Схема слаботочного щита (продолжение)",
                f"{company_name}  ·  {project.name or '—'}  ·  порты {i + 1}…",
            )
            y = h - 28 * mm

    # таблица портов
    c.showPage()
    start_page("Схема слаботочного щита — таблица портов", f"{company_name}  ·  {project.name or '—'}")
    y = h - 32 * mm
    c.setFillColor(MUTED)
    c.setFont(font, 6)
    for lab, x in [("№", 14), ("Порт", 28), ("Кабель", 55), ("м", 95), ("Клемма", 110), ("Линия", 140)]:
        c.drawString(x * mm, y, lab)
    y -= 5 * mm
    for ln in lines:
        if y < 24 * mm:
            _footer(c, w, project, "…")
            c.showPage()
            start_page("Таблица портов (продолжение)", f"{company_name}  ·  {project.name or '—'}")
            y = h - 32 * mm
        mark = ln.mark_no if ln.mark_no is not None else "—"
        _mark_badge(c, 18 * mm, y + 1 * mm, mark, 3.5 * mm)
        c.setFillColor(INK)
        c.setFont(bold, 8)
        c.drawString(28 * mm, y, ln.designation or "ЛВС")
        c.setFont(font, 8)
        c.drawString(55 * mm, y, _clip(f"[{ln.cable_type}]", 28))
        c.drawString(95 * mm, y, f"{ln.length_m:g}")
        c.drawString(110 * mm, y, _clip(ln.terminal or "RJ-45", 14))
        c.setFont(bold, 8)
        c.drawString(140 * mm, y, _clip(ln.name, 48))
        y -= 7 * mm

    _footer(c, w, project, "конец")
    c.save()
    return output_path
