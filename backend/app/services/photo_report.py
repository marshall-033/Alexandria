"""Фотоотчёт монтажа: точки плана (и щит) → фото монтажника → решение менеджера.

Цель отчёта («target»):
  • «pt:<id>» — точка плана (розетка, светильник, камера, щит на плане…);
  • «panel»   — щит/шкаф, если на плане его нет (или плана нет вовсе).

Состояние цели вычисляется, а не хранится:
  none    — фото ещё нет;
  pending — фото есть, менеджер не смотрел;
  ok      — менеджер принял;
  rework  — менеджер вернул, новых фото после возврата нет;
  fixed   — вернули, монтажник уже добавил новые фото (ждёт проверки).
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models.models import Photo, Project, ReportMark, User
from app.models.plan import ProjectPlan
from app.schemas.plan import PlanDoc
from app.services.plan_sync import point_name

PANEL_TYPES = ("panel", "panel_weak")


def _local_tz():
    """Часовой пояс для дат в PDF (время в базе — UTC). APP_TZ в окружении, по умолчанию Москва."""
    try:
        return ZoneInfo(os.environ.get("APP_TZ") or "Europe/Moscow")
    except Exception:  # noqa: BLE001
        return timezone.utc
PANEL_TARGET = "panel"
DONE_STATES = ("pending", "ok", "fixed")


def _panel_label(project: Project) -> str:
    return "Шкаф / кросс" if (getattr(project, "discipline", None) or "power") == "network" else "Щит"


def report_targets(db: Session, project: Project) -> list[dict]:
    """Цели отчёта в порядке обхода: щиты, затем по этажам и помещениям."""
    row = db.get(ProjectPlan, project.id)
    out: list[dict] = []
    if row:
        doc = PlanDoc.model_validate(row.data)
        floors = {f.id: (i, f.name) for i, f in enumerate(doc.floors)}
        rooms = {r.id: r for r in doc.rooms}
        lines = {}
        try:
            from app.services.plan_routing import route_plan_full

            routes, _ = route_plan_full(doc.model_dump(mode="json"))
            by_line = {l.plan_line: l.designation for l in project.cable_lines if l.plan_line and l.designation}
            lines = {pid: by_line.get(r.group) for pid, r in routes.items() if getattr(r, "group", None)}
        except Exception:  # noqa: BLE001 — обозначение линии лишь подсказка
            lines = {}
        for p in doc.points:
            room = rooms.get(p.room)
            fl = floors.get(room.floor if room else "", (0, ""))
            out.append(dict(
                key=f"pt:{p.id}",
                kind="panel" if p.type in PANEL_TYPES else "point",
                point_id=p.id,
                type=p.type,
                label=point_name(p) + (f" ×{p.qty}" if p.qty > 1 else ""),
                floor=room.floor if room else None,
                floor_name=fl[1],
                room=room.name if room else "",
                line=lines.get(p.id),
                _order=(0 if p.type in PANEL_TYPES else 1, fl[0], room.name if room else "", point_name(p)),
            ))
    if not any(t["kind"] == "panel" for t in out):
        out.append(dict(key=PANEL_TARGET, kind="panel", point_id=None, type="panel", label=_panel_label(project),
                        floor=None, floor_name="", room="", line=None, _order=(0, -1, "", "")))
    out.sort(key=lambda t: t["_order"])
    for t in out:
        t.pop("_order")
    return out


def _state(photos: list[Photo], mark: ReportMark | None) -> str:
    if mark and mark.status == "rework":
        newer = [p for p in photos if p.uploaded_at and mark.updated_at and p.uploaded_at > mark.updated_at]
        return "fixed" if newer else "rework"
    if not photos:
        return "none"
    if mark and mark.status == "ok":
        return "ok"
    return "pending"


def build_report(db: Session, project: Project) -> dict:
    targets = report_targets(db, project)
    keys = {t["key"] for t in targets}
    photos = (db.query(Photo).filter(Photo.project_id == project.id, Photo.target.isnot(None))
              .order_by(Photo.uploaded_at, Photo.id).all())
    marks = {m.target: m for m in db.query(ReportMark).filter(ReportMark.project_id == project.id).all()}
    user_ids = {p.uploaded_by for p in photos if p.uploaded_by} | {m.updated_by for m in marks.values() if m.updated_by}
    names = {u.id: (u.full_name or u.username) for u in db.query(User).filter(User.id.in_(user_ids)).all()} if user_ids else {}

    def photo_out(p: Photo) -> dict:
        return dict(id=p.id, filename=p.filename, caption=p.caption, target=p.target,
                    uploaded_at=p.uploaded_at.isoformat() if p.uploaded_at else None,
                    uploaded_by=p.uploaded_by, uploaded_by_name=names.get(p.uploaded_by))

    by_target: dict[str, list[Photo]] = {}
    for p in photos:
        by_target.setdefault(p.target, []).append(p)

    counts = dict(total=len(targets), none=0, pending=0, ok=0, rework=0, fixed=0)
    for t in targets:
        ph = by_target.get(t["key"], [])
        m = marks.get(t["key"])
        t["state"] = _state(ph, m)
        t["photos"] = [photo_out(p) for p in ph]
        t["mark"] = (dict(status=m.status, note=m.note, by=names.get(m.updated_by),
                          at=m.updated_at.isoformat() if m.updated_at else None) if m else None)
        counts[t["state"]] += 1
    # фото точек, которые потом удалили с плана, — не теряем, показываем отдельно
    orphans = [photo_out(p) for p in photos if p.target not in keys]
    return dict(
        targets=targets,
        orphans=orphans,
        counts=counts,
        can_submit=counts["none"] == 0 and counts["rework"] == 0,
    )


def submit_blocker(db: Session, project: Project) -> str | None:
    """Текст, почему монтаж нельзя сдать на проверку (None — можно)."""
    c = build_report(db, project)["counts"]
    parts = []
    if c["none"]:
        parts.append(f"без фото {c['none']} из {c['total']}")
    if c["rework"]:
        parts.append(f"на доработке {c['rework']}")
    if not parts:
        return None
    return "Фотоотчёт не закрыт: " + ", ".join(parts) + ". Откройте «Фотоотчёт» и добавьте фото к каждой точке и щиту."


# ── PDF для архива ────────────────────────────────────────────────────────────

STATE_RU = {"none": "нет фото", "pending": "не проверено", "ok": "принято", "rework": "на доработке",
            "fixed": "исправлено, не проверено"}


def render_pdf(db: Session, project: Project, company, path: str) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import Image as RLImage
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from PIL import Image as PILImage

    from app.core.config import settings
    from app.services import pdf as P

    styles = P._styles()
    rep = build_report(db, project)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    doc = SimpleDocTemplate(path, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm, title=f"Фотоотчёт — {project.name}")
    page_w = A4[0] - 36 * mm
    story: list = []
    company_name = (company.company_name if company else "") or "Alexandria"
    c = rep["counts"]
    P._header(story, styles, company_name, "Фотоотчёт о монтаже", project,
              subtitle=f"Точек: {c['total']} · принято: {c['ok']} · не проверено: {c['pending'] + c['fixed']}"
                       f" · на доработке: {c['rework']} · без фото: {c['none']}")
    story.append(Spacer(1, 8))

    photo_dir = os.path.join(settings.upload_dir, "photos", str(project.id))
    cell_w = (page_w - 8) / 3

    def thumb(fn: str):
        fp = os.path.join(photo_dir, fn)
        if not os.path.exists(fp):
            return Paragraph("файл не найден", styles["cell_muted"])
        try:
            with PILImage.open(fp) as im:
                w, h = im.size
        except Exception:  # noqa: BLE001
            return Paragraph("файл повреждён", styles["cell_muted"])
        box_h = 62 * mm
        k = min(cell_w / w, box_h / h)
        return RLImage(fp, width=w * k, height=h * k)

    def esc(s: str | None) -> str:
        return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def fmt_dt(iso: str | None) -> str:
        if not iso:
            return ""
        try:
            d = datetime.fromisoformat(iso)
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            return d.astimezone(_local_tz()).strftime("%d.%m.%Y %H:%M")
        except ValueError:
            return ""

    def block(title: str, sub: str, state: str, mark, photos: list[dict]):
        head = Paragraph(f"<b>{esc(title)}</b>  <font color='#64748B'>{esc(sub)}</font>"
                         f"  —  <font color='#0F766E'>{STATE_RU.get(state, state)}</font>", styles["normal"])
        parts = [head]
        if mark and mark.get("note"):
            who = f" ({esc(mark.get('by'))})" if mark.get("by") else ""
            parts.append(Paragraph(f"Замечание менеджера{who}: {esc(mark['note'])}", styles["cell_muted"]))
        parts.append(Spacer(1, 4))
        if not photos:
            parts.append(Paragraph("Фото нет", styles["cell_muted"]))
            return [KeepTogether(parts), Spacer(1, 10)]
        cells = []
        for ph in photos:
            cap = " · ".join(x for x in [esc(ph.get("caption")), esc(ph.get("uploaded_by_name")),
                                          fmt_dt(ph.get("uploaded_at"))] if x)
            cells.append([thumb(ph["filename"]), Paragraph(cap, styles["cell_muted"])])
        rows = []
        for i in range(0, len(cells), 3):
            chunk = cells[i:i + 3] + [["", ""]] * (3 - len(cells[i:i + 3]))
            rows.append([x[0] for x in chunk])
            rows.append([x[1] for x in chunk])
        t = Table(rows, colWidths=[cell_w] * 3)
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 2), ("TOPPADDING", (0, 0), (-1, -1), 2),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        return [KeepTogether(parts + [t]), Spacer(1, 10)]

    for t in rep["targets"]:
        sub = ", ".join(x for x in [t.get("floor_name"), t.get("room"), t.get("line")] if x)
        story += block(t["label"], sub, t["state"], t["mark"], t["photos"])
    if rep["orphans"]:
        story += block("Фото точек, удалённых с плана", "", "pending", None, rep["orphans"])
    P._footer_note(story, styles, f"Сформировано {datetime.now(_local_tz()).strftime('%d.%m.%Y %H:%M')} · {company_name}")
    doc.build(story)
