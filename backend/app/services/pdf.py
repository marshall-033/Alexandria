"""Красивые PDF: предварительное КП (блоки) и детальная смета."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable,
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.models.models import CompanySettings, DocumentType, Project, Tier
from app.services.electrical import TIER_COEF

_FONTS_READY = False
FONT = "Helvetica"
FONT_BOLD = "Helvetica-Bold"

# Alexandria — спокойный индустриальный акцент
ACCENT = colors.HexColor("#0F766E")
ACCENT_SOFT = colors.HexColor("#CCFBF1")
INK = colors.HexColor("#0F172A")
MUTED = colors.HexColor("#64748B")
LINE = colors.HexColor("#E2E8F0")
SURFACE = colors.HexColor("#F8FAFC")
WHITE = colors.white



def _is_network(project) -> bool:
    return (getattr(project, "discipline", None) or "power") == "network"


def _works_phrase(project) -> str:
    """Предмет работ в договоре и акте по направлению объекта."""
    if _is_network(project):
        return "работы по монтажу и настройке сетевой инфраструктуры (СКС, Wi-Fi, видеонаблюдение, СКУД)"
    return "электромонтажные работы"

def _setup_fonts() -> None:
    global _FONTS_READY, FONT, FONT_BOLD
    if _FONTS_READY:
        return
    bundled = os.path.join(os.path.dirname(__file__), "..", "fonts")
    candidates = [
        (os.path.join(bundled, "DejaVuSans.ttf"), os.path.join(bundled, "DejaVuSans-Bold.ttf")),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("/usr/share/fonts/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
        ("/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf"),
        ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ]
    for regular, bold in candidates:
        if os.path.exists(regular):
            pdfmetrics.registerFont(TTFont("DejaVu", regular))
            if os.path.exists(bold) and bold != regular:
                pdfmetrics.registerFont(TTFont("DejaVu-Bold", bold))
            else:
                pdfmetrics.registerFont(TTFont("DejaVu-Bold", regular))
            FONT = "DejaVu"
            FONT_BOLD = "DejaVu-Bold"
            break
    _FONTS_READY = True


def _fmt_money(value: float) -> str:
    return f"{value:,.0f}".replace(",", " ") + " ₽"


def _tier_label(tier: Tier | None) -> str:
    return {
        Tier.budget: "Бюджет",
        Tier.standard: "Средний",
        Tier.premium: "Люкс",
    }.get(tier, "Средний")


def _mat_price(mat, tier: Tier) -> float:
    if tier == Tier.budget:
        return mat.price_budget
    if tier == Tier.premium:
        return mat.price_premium
    return mat.price_standard


class ColoredBar(Flowable):
    def __init__(self, width, height=8, color=ACCENT):
        super().__init__()
        self.width = width
        self.height = height
        self.color = color

    def draw(self):
        self.canv.setFillColor(self.color)
        self.canv.roundRect(0, 0, self.width, self.height, 2, fill=1, stroke=0)


def _styles():
    _setup_fonts()
    base = getSampleStyleSheet()
    return {
        "brand": ParagraphStyle(
            "Brand", parent=base["Normal"], fontName=FONT_BOLD, fontSize=18,
            textColor=ACCENT, leading=22, spaceAfter=2,
        ),
        "brand_sub": ParagraphStyle(
            "BrandSub", parent=base["Normal"], fontName=FONT, fontSize=9,
            textColor=MUTED, leading=12, spaceAfter=10,
        ),
        "doc_title": ParagraphStyle(
            "DocTitle", parent=base["Normal"], fontName=FONT_BOLD, fontSize=20,
            textColor=INK, leading=26, spaceBefore=4, spaceAfter=6,
        ),
        "meta": ParagraphStyle(
            "Meta", parent=base["Normal"], fontName=FONT, fontSize=9,
            textColor=MUTED, leading=13,
        ),
        "section": ParagraphStyle(
            "Section", parent=base["Normal"], fontName=FONT_BOLD, fontSize=11,
            textColor=INK, leading=14, spaceBefore=14, spaceAfter=8,
        ),
        "normal": ParagraphStyle(
            "RuNormal", parent=base["Normal"], fontName=FONT, fontSize=10,
            textColor=INK, leading=14,
        ),
        "cell": ParagraphStyle(
            "RuCell", parent=base["Normal"], fontName=FONT, fontSize=8,
            textColor=INK, leading=11,
        ),
        "cell_muted": ParagraphStyle(
            "RuCellMuted", parent=base["Normal"], fontName=FONT, fontSize=8,
            textColor=MUTED, leading=11,
        ),
        "cell_bold": ParagraphStyle(
            "RuCellBold", parent=base["Normal"], fontName=FONT_BOLD, fontSize=9,
            textColor=INK, leading=12,
        ),
        "room_title": ParagraphStyle(
            "RoomTitle", parent=base["Normal"], fontName=FONT_BOLD, fontSize=12,
            textColor=INK, leading=15,
        ),
        "room_line": ParagraphStyle(
            "RoomLine", parent=base["Normal"], fontName=FONT, fontSize=9,
            textColor=MUTED, leading=12,
        ),
        "room_sum": ParagraphStyle(
            "RoomSum", parent=base["Normal"], fontName=FONT_BOLD, fontSize=11,
            textColor=ACCENT, leading=14, alignment=TA_RIGHT,
        ),
        "total_label": ParagraphStyle(
            "TotalLabel", parent=base["Normal"], fontName=FONT, fontSize=10,
            textColor=MUTED, leading=14, alignment=TA_RIGHT,
        ),
        "total_value": ParagraphStyle(
            "TotalValue", parent=base["Normal"], fontName=FONT_BOLD, fontSize=10,
            textColor=INK, leading=14, alignment=TA_RIGHT,
        ),
        "grand_label": ParagraphStyle(
            "GrandLabel", parent=base["Normal"], fontName=FONT_BOLD, fontSize=12,
            textColor=WHITE, leading=16, alignment=TA_LEFT,
        ),
        "grand_value": ParagraphStyle(
            "GrandValue", parent=base["Normal"], fontName=FONT_BOLD, fontSize=14,
            textColor=WHITE, leading=18, alignment=TA_RIGHT,
        ),
        "footer": ParagraphStyle(
            "Footer", parent=base["Normal"], fontName=FONT, fontSize=8,
            textColor=MUTED, leading=11, alignment=TA_CENTER,
        ),
        "note": ParagraphStyle(
            "Note", parent=base["Normal"], fontName=FONT, fontSize=8,
            textColor=MUTED, leading=11, spaceBefore=8,
        ),
    }


def _header(story, styles, company: str, title: str, project: Project, subtitle: str | None = None):
    page_w = A4[0] - 36 * mm
    story.append(ColoredBar(page_w, 5, ACCENT))
    story.append(Spacer(1, 10))
    story.append(Paragraph(company, styles["brand"]))
    story.append(Paragraph("Электромонтаж · проектирование · сметы", styles["brand_sub"]))
    story.append(Paragraph(title, styles["doc_title"]))
    if subtitle:
        story.append(Paragraph(subtitle, styles["meta"]))

    client = project.client.name if project.client else "—"
    meta_rows = [
        [
            Paragraph(f"<b>Объект</b><br/>{project.name}", styles["meta"]),
            Paragraph(f"<b>Заказчик</b><br/>{client}", styles["meta"]),
            Paragraph(f"<b>Дата</b><br/>{datetime.now().strftime('%d.%m.%Y')}", styles["meta"]),
        ],
        [
            Paragraph(f"<b>Адрес</b><br/>{project.address or '—'}", styles["meta"]),
            Paragraph(f"<b>Сегмент</b><br/>{_tier_label(project.tier)}", styles["meta"]),
            Paragraph(f"<b>Нагрузка</b><br/>{project.total_load_kw:g} кВт", styles["meta"]),
        ],
    ]
    meta = Table(meta_rows, colWidths=[page_w / 3] * 3)
    meta.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SURFACE),
                ("BOX", (0, 0), (-1, -1), 0.5, LINE),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(Spacer(1, 10))
    story.append(meta)


def _footer_note(story, styles, text: str):
    story.append(Spacer(1, 16))
    story.append(HRFlowable(width="100%", thickness=0.5, color=LINE, spaceBefore=4, spaceAfter=8))
    story.append(Paragraph(text, styles["footer"]))


def _normalize_vat_rate(rate: float | None) -> float:
    """Доля НДС 0…1. Допускает и 0.2, и 20 (%)."""
    if rate is None:
        return 0.0
    r = float(rate)
    if r <= 0:
        return 0.0
    if r > 1:
        return r / 100.0
    return r


def _apply_vat(subtotal: float, vat_rate: float | None) -> tuple[float, float, float]:
    """(без НДС, сумма НДС, итого с НДС)."""
    rate = _normalize_vat_rate(vat_rate)
    base = round(float(subtotal or 0), 2)
    vat = round(base * rate, 2)
    return base, vat, round(base + vat, 2)


def _grand_total_block(works: float, materials: float, styles, vat_rate: float | None = None) -> Table:
    page_w = A4[0] - 36 * mm
    subtotal = works + materials
    base, vat, grand = _apply_vat(subtotal, vat_rate)
    rate = _normalize_vat_rate(vat_rate)
    rows = [
        [
            Paragraph("Работы", styles["total_label"]),
            Paragraph(_fmt_money(works), styles["total_value"]),
        ],
        [
            Paragraph("Материалы", styles["total_label"]),
            Paragraph(_fmt_money(materials), styles["total_value"]),
        ],
    ]
    if rate > 0:
        rows.append(
            [
                Paragraph("Итого без НДС", styles["total_label"]),
                Paragraph(_fmt_money(base), styles["total_value"]),
            ]
        )
        pct = int(round(rate * 100)) if abs(rate * 100 - round(rate * 100)) < 1e-6 else round(rate * 100, 1)
        rows.append(
            [
                Paragraph(f"НДС {pct}%", styles["total_label"]),
                Paragraph(_fmt_money(vat), styles["total_value"]),
            ]
        )
        grand_label = "ИТОГО С НДС"
    else:
        grand_label = "ИТОГО К ОПЛАТЕ"
    rows.append(
        [
            Paragraph(grand_label, styles["grand_label"]),
            Paragraph(_fmt_money(grand), styles["grand_value"]),
        ]
    )
    last = len(rows) - 1
    t = Table(rows, colWidths=[page_w * 0.62, page_w * 0.38])
    style_cmds = [
        ("BACKGROUND", (0, last), (-1, last), ACCENT),
        ("BACKGROUND", (0, 0), (-1, last - 1), SURFACE),
        ("BOX", (0, 0), (-1, -1), 0.5, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, last - 1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, last - 1), 8),
        ("TOPPADDING", (0, last), (-1, last), 12),
        ("BOTTOMPADDING", (0, last), (-1, last), 12),
    ]
    for i in range(last):
        style_cmds.append(("LINEBELOW", (0, i), (-1, i), 0.4, LINE))
    t.setStyle(TableStyle(style_cmds))
    return t


@dataclass
class CostBlock:
    title: str
    works: float = 0.0
    materials: float = 0.0
    hint: str = ""

    @property
    def total(self) -> float:
        return self.works + self.materials


def _build_proposal_blocks(project: Project) -> list[CostBlock]:
    """Блоки по комнатам + общеобъектовые без детализации позиций."""
    coef = TIER_COEF.get(project.tier, 1.4)
    rooms = sorted(project.rooms or [], key=lambda r: r.sort_order)
    work_rate = 800 * coef
    cable_work_rate = 120 * coef
    panel_work = 8000 * coef

    # Кабель по комнатам
    cable_by_room: dict[int | None, float] = {}
    for line in project.cable_lines or []:
        cable_by_room[line.room_id] = cable_by_room.get(line.room_id, 0) + line.length_m

    # Цены кабеля из сметы (агрегат)
    cable_price_per_m: dict[str, float] = {}
    for item in project.estimate_items or []:
        if item.category == "material_cable" and item.quantity:
            cable_price_per_m[item.name] = item.unit_price

    blocks: list[CostBlock] = []
    for room in rooms:
        points = sum(
            c.quantity
            for c in room.consumers
            if c.type.value not in ("switch", "breaker")
        )
        works = points * work_rate
        room_cable_m = cable_by_room.get(room.id, 0.0)
        works += room_cable_m * cable_work_rate

        materials = 0.0
        for c in room.consumers:
            if c.material_id and c.material:
                materials += _mat_price(c.material, project.tier) * c.quantity

        for line in project.cable_lines or []:
            if line.room_id == room.id:
                ppm = cable_price_per_m.get(line.cable_type, 80 * coef)
                materials += ppm * line.length_m

        # Точки без каталога — доля общей строки
        unlinked = sum(
            c.quantity
            for c in room.consumers
            if c.type.value in ("outlet", "switch", "light") and not c.material_id
        )
        if unlinked:
            materials += unlinked * 180 * coef

        hint_parts = []
        if points:
            hint_parts.append(f"{points} точ.")
        if room_cable_m:
            hint_parts.append(f"кабель {room_cable_m:g} м")
        blocks.append(
            CostBlock(
                title=room.name,
                works=round(works, 2),
                materials=round(materials, 2),
                hint=" · ".join(hint_parts),
            )
        )

    # Общеобъектовые: щиток + расходники (только реальные) + сборка щита
    common = CostBlock(title="Общеобъектовые работы и материалы", hint="щиток")
    common.works += panel_work
    for pi in project.panel_items or []:
        common.materials += pi.quantity * pi.unit_price
    cons_list = project.consumables or []
    if cons_list:
        common.hint = "щиток, расходники"
        for cons in cons_list:
            common.materials += cons.quantity * cons.unit_price

    # Кабель без room_id
    orphan_cable = cable_by_room.get(None, 0.0)
    if orphan_cable:
        common.works += orphan_cable * cable_work_rate
        for line in project.cable_lines or []:
            if line.room_id is None:
                ppm = cable_price_per_m.get(line.cable_type, 80 * coef)
                common.materials += ppm * line.length_m

    # Амортизация из сметы, если есть
    amort = next(
        (
            i.quantity * i.unit_price
            for i in (project.estimate_items or [])
            if i.category == "work" and "Амортизация" in (i.name or "")
        ),
        None,
    )
    if amort is None and getattr(project, "include_amortization", False):
        room_works = sum(b.works for b in blocks) + common.works
        amort = round(room_works * 0.05, 2)
    if amort:
        common.works += amort
        common.hint = (common.hint + " · амортизация 5%").strip(" ·")

    common.works = round(common.works, 2)
    common.materials = round(common.materials, 2)
    if common.total > 0:
        blocks.append(common)

    return blocks


def generate_proposal_pdf(
    project: Project, settings: CompanySettings | None, output_path: str
) -> str:
    """Предварительное КП — блоки по помещениям без детализации материалов/объёмов."""
    _setup_fonts()
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    styles = _styles()
    company = settings.company_name if settings else "Alexandria"
    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    story = []
    _header(
        story,
        styles,
        company,
        "Коммерческое предложение",
        project,
        subtitle="Предварительный расчёт по помещениям — без детализации материалов и объёмов",
    )
    story.append(Paragraph("Состав по блокам", styles["section"]))

    blocks = _build_proposal_blocks(project)
    page_w = A4[0] - 36 * mm
    works_total = 0.0
    mats_total = 0.0

    for block in blocks:
        works_total += block.works
        mats_total += block.materials
        head = Table(
            [[
                Paragraph(block.title, styles["room_title"]),
                Paragraph(_fmt_money(block.total), styles["room_sum"]),
            ]],
            colWidths=[page_w * 0.7, page_w * 0.3],
        )
        head.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), ACCENT_SOFT),
                    ("LEFTPADDING", (0, 0), (-1, -1), 12),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                    ("TOPPADDING", (0, 0), (-1, -1), 10),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ]
            )
        )
        body_rows = [
            [
                Paragraph("Электромонтажные работы", styles["room_line"]),
                Paragraph(_fmt_money(block.works), styles["cell_bold"]),
            ],
            [
                Paragraph("Материалы", styles["room_line"]),
                Paragraph(_fmt_money(block.materials), styles["cell_bold"]),
            ],
        ]
        if block.hint:
            body_rows.append(
                [
                    Paragraph(f"<font color='#94A3B8'>{block.hint}</font>", styles["room_line"]),
                    Paragraph("", styles["cell"]),
                ]
            )
        body = Table(body_rows, colWidths=[page_w * 0.7, page_w * 0.3])
        body.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), WHITE),
                    ("BOX", (0, 0), (-1, -1), 0.5, LINE),
                    ("LINEBELOW", (0, 0), (-1, -2), 0.3, LINE),
                    ("LEFTPADDING", (0, 0), (-1, -1), 12),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                    ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ]
            )
        )
        story.append(KeepTogether([head, body, Spacer(1, 10)]))

    story.append(Spacer(1, 6))
    story.append(_grand_total_block(works_total, mats_total, styles, getattr(settings, "vat_rate", 0) if settings else 0))
    story.append(
        Paragraph(
            "Цены ориентировочные. Детальная смета с наименованиями, объёмами и артикулами "
            "предоставляется отдельно по запросу.",
            styles["note"],
        )
    )
    _footer_note(story, styles, f"{company} · предварительное КП · сформировано в Alexandria")
    doc.build(story)
    return output_path


def generate_estimate_pdf(
    project: Project, settings: CompanySettings | None, output_path: str
) -> str:
    """Детальная смета / полное КП с позициями."""
    _setup_fonts()
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    styles = _styles()
    company = settings.company_name if settings else "Alexandria"
    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    story = []
    _header(
        story,
        styles,
        company,
        "Смета работ по сетевой инфраструктуре" if _is_network(project) else "Смета электромонтажных работ",
        project,
        subtitle="Детализация материалов, работ и объёмов",
    )

    section_order = [
        ("material_points", "Материалы — точки"),
        ("material_cable", "Материалы — кабель"),
        ("material_panel", "Материалы — щиток"),
        ("material_network", "Сетевое оборудование и СКС"),
        ("material_security", "Видеонаблюдение и СКУД"),
        ("material_consumables", "Расходные материалы"),
        ("material", "Материалы"),
        ("work", "Работы"),
    ]
    by_cat: dict[str, list] = {}
    for item in project.estimate_items or []:
        by_cat.setdefault(item.category, []).append(item)

    page_w = A4[0] - 36 * mm
    col_w = [22, page_w - 22 - 32 - 40 - 62 - 68, 32, 40, 62, 68]
    work_total = 0.0
    mat_total = 0.0
    num = 1

    for cat, title in section_order:
        items = by_cat.get(cat) or []
        if not items:
            continue
        story.append(Paragraph(title, styles["section"]))
        data = [[
            Paragraph("№", styles["cell_bold"]),
            Paragraph("Наименование", styles["cell_bold"]),
            Paragraph("Ед.", styles["cell_bold"]),
            Paragraph("Кол-во", styles["cell_bold"]),
            Paragraph("Цена", styles["cell_bold"]),
            Paragraph("Сумма", styles["cell_bold"]),
        ]]
        for item in items:
            total = item.quantity * item.unit_price
            if item.category == "work":
                work_total += total
            else:
                mat_total += total
            data.append([
                Paragraph(str(num), styles["cell_muted"]),
                Paragraph(item.name, styles["cell"]),
                Paragraph(item.unit, styles["cell"]),
                Paragraph(f"{item.quantity:g}", styles["cell"]),
                Paragraph(_fmt_money(item.unit_price), styles["cell"]),
                Paragraph(_fmt_money(total), styles["cell"]),
            ])
            num += 1

        table = Table(data, colWidths=col_w, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), INK),
                    ("TEXTCOLOR", (0, 0), (-1, 0), WHITE),
                    ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
                    ("FONTNAME", (0, 1), (-1, -1), FONT),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("ALIGN", (0, 0), (0, -1), "CENTER"),
                    ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("GRID", (0, 0), (-1, -1), 0.4, LINE),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, SURFACE]),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(table)

    story.append(Spacer(1, 14))
    story.append(_grand_total_block(work_total, mat_total, styles, getattr(settings, "vat_rate", 0) if settings else 0))
    if getattr(project, "include_amortization", False):
        story.append(Paragraph("В стоимость включена амортизация инструмента 5% от работ.", styles["note"]))
    _footer_note(story, styles, f"{company} · детальная смета · сформировано в Alexandria")
    doc.build(story)
    return output_path


def generate_contract_pdf(
    project: Project, settings: CompanySettings | None, output_path: str
) -> str:
    _setup_fonts()
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    styles = _styles()
    company = settings.company_name if settings else "Исполнитель"
    subtotal = sum(i.quantity * i.unit_price for i in (project.estimate_items or []))
    _, vat_sum, total = _apply_vat(subtotal, getattr(settings, "vat_rate", 0) if settings else 0)
    vat_rate = _normalize_vat_rate(getattr(settings, "vat_rate", 0) if settings else 0)
    if vat_rate > 0:
        pct = int(round(vat_rate * 100)) if abs(vat_rate * 100 - round(vat_rate * 100)) < 1e-6 else round(vat_rate * 100, 1)
        cost_line = (
            f"Общая стоимость работ и материалов: <b>{_fmt_money(subtotal)}</b> без НДС, "
            f"НДС {pct}%: <b>{_fmt_money(vat_sum)}</b>, "
            f"итого с НДС: <b>{_fmt_money(total)}</b>."
        )
    else:
        cost_line = f"Общая стоимость работ и материалов: <b>{_fmt_money(total)}</b> (без НДС)."
    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
    )
    story = []
    _header(story, styles, company, f"Договор подряда №{project.id}", project)
    story.append(Spacer(1, 8))
    text = f"""
    <b>1. Предмет договора</b><br/>
    Исполнитель обязуется выполнить {_works_phrase(project)} на объекте
    <b>{project.name}</b>, адрес: {project.address or '_______________'}.<br/><br/>
    <b>2. Стоимость</b><br/>
    {cost_line}<br/><br/>
    <b>3. Сроки</b><br/>
    Срок выполнения: _______________ календарных дней с момента начала работ.<br/><br/>
    <b>4. Порядок оплаты</b><br/>
    Аванс 30% — при подписании договора.<br/>
    40% — по завершении чернового монтажа.<br/>
    30% — после подписания акта выполненных работ.<br/><br/>
    <b>5. Подписи сторон</b><br/><br/>
    Исполнитель: _________________ / _________________<br/><br/>
    Заказчик: _________________ / _________________
    """
    story.append(Paragraph(text, styles["normal"]))
    doc.build(story)
    return output_path


def generate_act_pdf(
    project: Project, settings: CompanySettings | None, output_path: str
) -> str:
    _setup_fonts()
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    styles = _styles()
    company = settings.company_name if settings else "Исполнитель"
    subtotal = sum(i.quantity * i.unit_price for i in (project.estimate_items or []))
    _, vat_sum, total = _apply_vat(subtotal, getattr(settings, "vat_rate", 0) if settings else 0)
    vat_rate = _normalize_vat_rate(getattr(settings, "vat_rate", 0) if settings else 0)
    if vat_rate > 0:
        pct = int(round(vat_rate * 100)) if abs(vat_rate * 100 - round(vat_rate * 100)) < 1e-6 else round(vat_rate * 100, 1)
        cost_line = (
            f"<b>Стоимость выполненных работ:</b> {_fmt_money(subtotal)} без НДС, "
            f"НДС {pct}%: {_fmt_money(vat_sum)}, итого с НДС: {_fmt_money(total)}"
        )
    else:
        cost_line = f"<b>Стоимость выполненных работ:</b> {_fmt_money(total)} (без НДС)"
    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
    )
    story = []
    _header(story, styles, company, f"Акт выполненных работ №{project.id}", project)
    story.append(Spacer(1, 8))
    text = f"""
    к Договору подряда №{project.id} от «{datetime.now().strftime('%d.%m.%Y')}».<br/><br/>
    Стороны подтверждают, что {_works_phrase(project)} на объекте выполнены в полном объёме.<br/><br/>
    {cost_line}<br/><br/>
    Претензий по объёму и качеству работ не имеется.<br/><br/>
    Исполнитель: _________________ / _________________<br/><br/>
    Заказчик: _________________ / _________________
    """
    story.append(Paragraph(text, styles["normal"]))
    doc.build(story)
    return output_path


def generate_panel_scheme_pdf(project, company, output_path: str) -> str:
    from app.services.schematics import generate_panel_scheme_pdf as _gen
    return _gen(project, company, output_path)


def generate_junction_scheme_pdf(project, company, output_path: str) -> str:
    from app.services.schematics import generate_junction_scheme_pdf as _gen
    return _gen(project, company, output_path)


def generate_cable_journal_pdf(project, company, output_path: str) -> str:
    from app.services.schematics import generate_cable_journal_pdf as _gen
    return _gen(project, company, output_path)


def generate_weak_panel_scheme_pdf(project, company, output_path: str) -> str:
    from app.services.schematics import generate_weak_panel_scheme_pdf as _gen
    return _gen(project, company, output_path)


from app.services import business_docs as _bd  # noqa: E402 — новый оформленный набор документов

DOC_GENERATORS = {
    DocumentType.estimate: _bd.generate_estimate,
    DocumentType.proposal: _bd.generate_proposal,
    DocumentType.contract: _bd.generate_contract,
    DocumentType.act: _bd.generate_act,
    DocumentType.invoice: _bd.generate_invoice,
    DocumentType.panel_scheme: generate_panel_scheme_pdf,
    DocumentType.panel_scheme_weak: generate_weak_panel_scheme_pdf,
    DocumentType.junction_scheme: generate_junction_scheme_pdf,
    DocumentType.cable_journal: generate_cable_journal_pdf,
}
