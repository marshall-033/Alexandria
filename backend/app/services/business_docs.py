"""Коммерческие документы объекта: КП, смета, договор подряда, акт, счёт на оплату.

Один стиль на все документы: шрифт IBM Plex Sans (OFL, как в интерфейсе), шапка с логотипом
и реквизитами компании, колонтитул «документ · стр. N из M» на каждой странице, суммы с
копейками и прописью, подписи сторон. Пустые реквизиты остаются линией для заполнения от руки.
"""
from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Frame,
    Image,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy.orm import object_session

from app.models.models import CompanySettings, Project, User, UserRole

# ── оформление ───────────────────────────────────────────────────────────────

INK = colors.HexColor("#16201C")
MUTED = colors.HexColor("#5F6F68")
FAINT = colors.HexColor("#93A29B")
RULE = colors.HexColor("#D9E0DC")
TINT = colors.HexColor("#F3F5F4")
ACCENT = colors.HexColor("#B8860B")  # золото маяка — тонкие акценты
ACCENT_TINT = colors.HexColor("#FBF4E2")
DARK = colors.HexColor("#1E2B26")

PAGE_W, PAGE_H = A4
M_L, M_R, M_T, M_B = 18 * mm, 16 * mm, 16 * mm, 18 * mm
BODY_W = PAGE_W - M_L - M_R

F, FM, FS, FB, FI = "Plex", "Plex-Medium", "Plex-SemiBold", "Plex-Bold", "Plex-Italic"
_FONTS_OK = False


def _fonts() -> None:
    global _FONTS_OK, F, FM, FS, FB, FI
    if _FONTS_OK:
        return
    d = os.path.join(os.path.dirname(__file__), "..", "fonts")
    files = {F: "IBMPlexSans-Regular.ttf", FM: "IBMPlexSans-Medium.ttf", FS: "IBMPlexSans-SemiBold.ttf",
             FB: "IBMPlexSans-Bold.ttf", FI: "IBMPlexSans-Italic.ttf"}
    try:
        for name, fn in files.items():
            pdfmetrics.registerFont(TTFont(name, os.path.join(d, fn)))
        pdfmetrics.registerFontFamily(F, normal=F, bold=FS, italic=FI, boldItalic=FB)
    except Exception:  # noqa: BLE001 — запасной вариант: DejaVu из поставки
        pdfmetrics.registerFont(TTFont("DejaVu", os.path.join(d, "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", os.path.join(d, "DejaVuSans-Bold.ttf")))
        pdfmetrics.registerFontFamily("DejaVu", normal="DejaVu", bold="DejaVu-Bold", italic="DejaVu", boldItalic="DejaVu-Bold")
        F = FI = "DejaVu"
        FM = FS = FB = "DejaVu-Bold"
    _FONTS_OK = True


def _st(name, **kw) -> ParagraphStyle:
    base = dict(fontName=F, fontSize=9.2, leading=12.6, textColor=INK)
    base.update(kw)
    return ParagraphStyle(name, **base)


class S:
    """Стили абзацев (создаются после регистрации шрифтов)."""

    @classmethod
    def init(cls):
        _fonts()
        cls.body = _st("body")
        cls.just = _st("just", alignment=TA_JUSTIFY)
        cls.small = _st("small", fontSize=7.8, leading=10.2, textColor=MUTED)
        cls.tiny = _st("tiny", fontSize=6.8, leading=8.6, textColor=FAINT)
        cls.label = _st("label", fontName=FM, fontSize=6.9, leading=8.8, textColor=MUTED)
        cls.value = _st("value", fontSize=9, leading=11.6)
        cls.title = _st("title", fontName=FS, fontSize=19, leading=23, spaceAfter=1)
        cls.subtitle = _st("subtitle", fontSize=9.4, leading=12.5, textColor=MUTED)
        cls.h2 = _st("h2", fontName=FS, fontSize=11.2, leading=14.5, spaceBefore=12, spaceAfter=5)
        cls.clause = _st("clause", fontName=FS, fontSize=9.6, leading=12.6, spaceBefore=9, spaceAfter=3)
        cls.p = _st("p", alignment=TA_JUSTIFY, spaceAfter=2.6)
        cls.cell = _st("cell", fontSize=8.4, leading=10.8)
        cls.cell_r = _st("cell_r", fontSize=8.4, leading=10.8, alignment=TA_RIGHT)
        cls.cell_c = _st("cell_c", fontSize=8.4, leading=10.8, alignment=TA_CENTER)
        cls.cell_m = _st("cell_m", fontSize=7.8, leading=10, textColor=MUTED)
        cls.cell_mc = _st("cell_mc", fontSize=7.8, leading=10, textColor=MUTED, alignment=TA_CENTER)
        cls.head = _st("head", fontName=FM, fontSize=7.4, leading=9.4, textColor=MUTED)
        cls.head_r = _st("head_r", fontName=FM, fontSize=7.4, leading=9.4, textColor=MUTED, alignment=TA_RIGHT)
        cls.head_c = _st("head_c", fontName=FM, fontSize=7.4, leading=9.4, textColor=MUTED, alignment=TA_CENTER)
        cls.sect = _st("sect", fontName=FS, fontSize=8.6, leading=11)
        cls.sect_r = _st("sect_r", fontName=FS, fontSize=8.6, leading=11, alignment=TA_RIGHT)
        cls.tot_l = _st("tot_l", fontSize=9, leading=12, alignment=TA_RIGHT, textColor=MUTED)
        cls.tot_v = _st("tot_v", fontName=FM, fontSize=9, leading=12, alignment=TA_RIGHT)
        cls.grand_l = _st("grand_l", fontName=FS, fontSize=10.5, leading=14, alignment=TA_RIGHT)
        cls.grand_v = _st("grand_v", fontName=FB, fontSize=12.5, leading=15, alignment=TA_RIGHT)
        cls.words = _st("words", fontSize=9, leading=12.4)
        cls.big_num = _st("big_num", fontName=FS, fontSize=15, leading=18)
        cls.big_lbl = _st("big_lbl", fontSize=7.6, leading=10, textColor=MUTED)


# ── числа ────────────────────────────────────────────────────────────────────

def _group(n: int) -> str:
    return f"{n:,}".replace(",", "\u00a0")


def money(v: float, kop: bool = True) -> str:
    v = round(float(v or 0), 2 if kop else 0)
    neg = v < 0
    v = abs(v)
    rub = int(v)
    k = int(round((v - rub) * 100))
    if k == 100:
        rub, k = rub + 1, 0
    s = _group(rub) + (f",{k:02d}" if kop else "")
    return ("−" if neg else "") + s


def rub(v: float, kop: bool = True) -> str:
    return money(v, kop) + "\u00a0₽"


def num(v: float) -> str:
    v = float(v or 0)
    if abs(v - round(v)) < 1e-9:
        return _group(int(round(v)))
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")


_ONES_M = ["", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]
_ONES_F = ["", "одна", "две", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]
_TEENS = ["десять", "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать",
          "шестнадцать", "семнадцать", "восемнадцать", "девятнадцать"]
_TENS = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят", "девяносто"]
_HUND = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот", "девятьсот"]
_SCALES = [(("", "", ""), False), (("тысяча", "тысячи", "тысяч"), True), (("миллион", "миллиона", "миллионов"), False),
           (("миллиард", "миллиарда", "миллиардов"), False)]


def plural(n: int, forms: tuple[str, str, str]) -> str:
    n = abs(n) % 100
    if 11 <= n <= 19:
        return forms[2]
    n %= 10
    return forms[0] if n == 1 else forms[1] if 2 <= n <= 4 else forms[2]


def _triad(n: int, fem: bool) -> list[str]:
    out = []
    h, r = divmod(n, 100)
    if h:
        out.append(_HUND[h])
    if 10 <= r <= 19:
        out.append(_TEENS[r - 10])
    else:
        t, o = divmod(r, 10)
        if t:
            out.append(_TENS[t])
        if o:
            out.append((_ONES_F if fem else _ONES_M)[o])
    return out


def int_words(n: int, fem: bool = False) -> str:
    if n == 0:
        return "ноль"
    words, i = [], 0
    while n:
        n, tri = divmod(n, 1000)
        if tri:
            forms, scale_fem = _SCALES[i]
            part = _triad(tri, scale_fem if i else fem)
            if i:
                part.append(plural(tri, forms))
            words = part + words
        i += 1
    return " ".join(words)


def rub_words(v: float) -> str:
    """39911.5 → «Тридцать девять тысяч девятьсот одиннадцать рублей 50 копеек»."""
    v = round(float(v or 0), 2)
    r = int(v)
    k = int(round((v - r) * 100))
    s = f"{int_words(r)} {plural(r, ('рубль', 'рубля', 'рублей'))} {k:02d} {plural(k, ('копейка', 'копейки', 'копеек'))}"
    return s[0].upper() + s[1:]


def ru_date(d: datetime) -> str:
    months = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября",
              "октября", "ноября", "декабря"]
    return f"«{d.day:02d}» {months[d.month - 1]} {d.year} г."


def esc(s) -> str:
    return escape(str(s or ""))


def item_name(s) -> str:
    """Название позиции для документа: десятичная запятая в сечениях и размерах (3×1.5 → 3×1,5)."""
    return esc(re.sub(r"(?<=\d)\.(?=\d)", ",", str(s or "")))


def blank(v, width: int = 24) -> str:
    """Значение или линия для заполнения от руки."""
    v = (v or "").strip() if isinstance(v, str) else v
    return esc(v) if v else "_" * width


# ── данные документа ─────────────────────────────────────────────────────────

def _norm_vat(rate) -> float:
    r = float(rate or 0)
    return 0.0 if r <= 0 else (r / 100 if r > 1 else r)


@dataclass
class Totals:
    works: float
    materials: float
    vat_rate: float

    @property
    def base(self) -> float:
        return round(self.works + self.materials, 2)

    @property
    def vat(self) -> float:
        return round(self.base * self.vat_rate, 2)

    @property
    def total(self) -> float:
        return round(self.base + self.vat, 2)

    @property
    def vat_pct(self) -> str:
        p = self.vat_rate * 100
        return str(int(round(p))) if abs(p - round(p)) < 1e-6 else f"{p:.1f}".replace(".", ",")


SECTIONS = [
    ("material_points", "Электроустановочные изделия и светильники"),
    ("material_cable", "Кабельная продукция"),
    ("material_panel", "Щит и аппараты защиты"),
    ("material_network", "Сетевое оборудование и СКС"),
    ("material_security", "Видеонаблюдение и СКУД"),
    ("material_consumables", "Расходные и монтажные материалы"),
    ("material", "Материалы"),
    ("work", "Работы"),
]


@dataclass
class Ctx:
    project: Project
    company: CompanySettings | None
    now: datetime = field(default_factory=datetime.now)
    manager: User | None = None
    director: User | None = None

    @property
    def network(self) -> bool:
        return (getattr(self.project, "discipline", None) or "power") == "network"

    @property
    def number(self) -> str:
        return str(self.project.id)

    @property
    def org(self) -> str:
        c = self.company
        return ((c.legal_name or c.company_name) if c else "") or "Исполнитель"

    @property
    def brand(self) -> str:
        return ((self.company.company_name if self.company else "") or self.org)

    @property
    def is_ip(self) -> bool:
        return bool(re.match(r"^\s*(ИП|индивидуальный предприниматель)\b", self.org, re.I))

    def c(self, attr: str):
        return getattr(self.company, attr, None) if self.company else None

    @property
    def client(self):
        return self.project.client

    @property
    def client_company(self) -> bool:
        return bool(self.client and getattr(self.client, "kind", "person") == "company")

    @property
    def works_phrase(self) -> str:
        if self.network:
            return "работы по монтажу и настройке сетевой инфраструктуры и слаботочных систем"
        return "электромонтажные работы"

    @property
    def totals(self) -> Totals:
        w = m = 0.0
        for i in self.project.estimate_items or []:
            s = (i.quantity or 0) * (i.unit_price or 0)
            if i.category == "work":
                w += s
            else:
                m += s
        return Totals(round(w, 2), round(m, 2), _norm_vat(self.c("vat_rate")))

    def sections(self) -> list[tuple[str, list]]:
        by: dict[str, list] = {}
        for i in self.project.estimate_items or []:
            by.setdefault(i.category, []).append(i)
        known = {k for k, _ in SECTIONS}
        out = [(t, by[k]) for k, t in SECTIONS if by.get(k)]
        rest = [i for k, items in by.items() if k not in known for i in items]
        if rest:
            out.insert(-1 if out and out[-1][0] == "Работы" else len(out), ("Прочее", rest))
        return out

    @property
    def advance_pct(self) -> int:
        v = self.c("advance_pct")
        return 30 if v is None else int(v)

    @property
    def warranty(self) -> int:
        v = self.c("warranty_months")
        return 12 if v is None else int(v)

    @property
    def offer_days(self) -> int:
        return int(self.c("offer_valid_days") or 14)

    @property
    def city(self) -> str:
        for a in (self.c("address"), self.project.address):
            m = re.search(r"\bг\.\s*([^,]+)", a or "")
            if m:
                return f"г. {m.group(1).strip()}"
        return ""


def make_ctx(project: Project, company: CompanySettings | None) -> Ctx:
    ctx = Ctx(project=project, company=company)
    db = object_session(project)
    if db is not None:
        if project.manager_id:
            ctx.manager = db.get(User, project.manager_id)
        ctx.director = (db.query(User).filter(User.role == UserRole.admin, User.is_active.is_(True))
                        .order_by(User.id).first())
    return ctx


# ── страница: шапка и колонтитул ─────────────────────────────────────────────

def _logo_file(company: CompanySettings | None, tmp: str) -> str | None:
    url = (company.logo_url or "") if company else ""
    if not url.startswith("/api/files/"):
        return None
    from app.core.config import settings

    path = os.path.join(settings.upload_dir, url[len("/api/files/"):])
    if not os.path.isfile(path):
        return None
    try:
        from PIL import Image as PImage

        out = os.path.join(tmp, "logo.png")
        im = PImage.open(path)
        im.thumbnail((360, 360))
        im.save(out)
        return out
    except Exception:  # noqa: BLE001
        return None


class _NumberedCanvas(canvas.Canvas):
    """Откладывает страницы до конца, чтобы в колонтитуле написать «из N»."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for st in self._pages:
            self.__dict__.update(st)
            self.setFont(F, 7)
            self.setFillColor(FAINT)
            self.drawRightString(PAGE_W - M_R, M_B - 7 * mm, f"Стр. {self._pageNumber} из {total}")
            super().showPage()
        super().save()


class _Doc(BaseDocTemplate):
    """Документ с «стр. N из M»: второй проход знает число страниц."""

    def __init__(self, path: str, ctx: Ctx, doc_title: str, doc_ref: str, **kw):
        super().__init__(path, pagesize=A4, leftMargin=M_L, rightMargin=M_R, topMargin=M_T, bottomMargin=M_B,
                         title=f"{doc_title} — {ctx.project.name}", author=ctx.brand, subject=doc_ref,
                         creator="Alexandria", **kw)
        self.ctx, self.doc_title, self.doc_ref = ctx, doc_title, doc_ref
        first = Frame(M_L, M_B, BODY_W, PAGE_H - M_T - M_B, id="first", leftPadding=0, rightPadding=0,
                      topPadding=0, bottomPadding=0)
        later = Frame(M_L, M_B, BODY_W, PAGE_H - M_T - M_B - 9 * mm, id="later", leftPadding=0, rightPadding=0,
                      topPadding=0, bottomPadding=0)
        self.addPageTemplates([PageTemplate("first", [first], onPage=self._decor),
                               PageTemplate("later", [later], onPage=self._decor_later)])

    def _footer(self, canv):
        canv.saveState()
        canv.setStrokeColor(RULE)
        canv.setLineWidth(0.5)
        y = M_B - 7 * mm
        canv.line(M_L, y + 3.6 * mm, PAGE_W - M_R, y + 3.6 * mm)
        canv.setFont(F, 7)
        canv.setFillColor(FAINT)
        canv.drawString(M_L, y, f"{self.doc_ref}  ·  {self.ctx.brand}")
        canv.restoreState()

    def _decor(self, canv, doc):
        self._footer(canv)

    def _decor_later(self, canv, doc):
        canv.saveState()
        canv.setFont(FM, 7.6)
        canv.setFillColor(MUTED)
        y = PAGE_H - M_T + 1.5 * mm
        canv.drawString(M_L, y, self.doc_ref)
        canv.setFont(F, 7.6)
        canv.drawRightString(PAGE_W - M_R, y, self.ctx.project.name[:80])
        canv.setStrokeColor(RULE)
        canv.setLineWidth(0.5)
        canv.line(M_L, y - 2.4 * mm, PAGE_W - M_R, y - 2.4 * mm)
        canv.restoreState()
        self._footer(canv)

    def build2(self, story):
        self.build(story, canvasmaker=_NumberedCanvas)


def letterhead(ctx: Ctx, tmp: str) -> list:
    """Шапка первой страницы: логотип и название слева, реквизиты и контакты справа."""
    c = ctx.company
    logo = _logo_file(c, tmp)
    name = Paragraph(f"<font name='{FS}' size='12.5'>{esc(ctx.brand)}</font>", _st("brand", leading=15))
    sub_bits = [b for b in [esc(ctx.org) if ctx.org != ctx.brand else "",
                            ("ИНН " + esc(ctx.c("inn"))) if ctx.c("inn") else "",
                            ("ОГРН " + esc(ctx.c("ogrn"))) if ctx.c("ogrn") else ""] if b]
    left = [name]
    if sub_bits:
        left.append(Paragraph(" · ".join(sub_bits), S.small))
    contacts = [b for b in [esc(ctx.c("phone")), esc(ctx.c("email")), esc(ctx.c("address"))] if b]
    right = Paragraph("<br/>".join(contacts), _st("contacts", fontSize=7.8, leading=10.4, textColor=MUTED, alignment=TA_RIGHT))
    if logo:
        from PIL import Image as PImage

        with PImage.open(logo) as im:
            w, h = im.size
        lh = 13 * mm
        lw = min(34 * mm, lh * w / h)
        img = Image(logo, width=lw, height=lw * h / w)
        row = [[img, left, right]]
        widths = [lw + 4 * mm, BODY_W * 0.52 - lw - 4 * mm, BODY_W * 0.48]
    else:
        row = [[left, right]]
        widths = [BODY_W * 0.55, BODY_W * 0.45]
    t = Table(row, colWidths=widths)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                           ("LINEBELOW", (0, 0), (-1, 0), 1.4, ACCENT)]))
    return [t, Spacer(1, 10)]


def title_block(title: str, sub: str | None = None) -> list:
    out = [Paragraph(esc(title), S.title)]
    if sub:
        out.append(Paragraph(sub, S.subtitle))
    out.append(Spacer(1, 9))
    return out


def facts(rows: list[tuple[str, str]], cols: int = 3) -> Table:
    """Плашка «подпись сверху — значение снизу» в несколько колонок."""
    cells = [[Paragraph(esc(k).upper(), S.label), Paragraph(v or "—", S.value)] for k, v in rows]
    grid, line = [], []
    for cell in cells:
        line.append(cell)
        if len(line) == cols:
            grid.append(line)
            line = []
    if line:
        grid.append(line + [""] * (cols - len(line)))
    t = Table(grid, colWidths=[BODY_W / cols] * cols)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), TINT), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                           ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                           ("LINEBELOW", (0, 0), (-1, -2), 0.5, colors.white)]))
    return t


def items_table(ctx: Ctx, sections: list[tuple[str, list]], *, prices: bool = True, numbering_start: int = 1) -> tuple[Table, int]:
    """Таблица позиций сметы: секции с подытогами, цены и суммы с копейками."""
    if prices:
        widths = [9 * mm, BODY_W - 9 * mm - 13 * mm - 17 * mm - 25 * mm - 27 * mm, 13 * mm, 17 * mm, 25 * mm, 27 * mm]
        head = [Paragraph("№", S.head_c), Paragraph("Наименование", S.head), Paragraph("Ед.", S.head_c),
                Paragraph("Кол-во", S.head_r), Paragraph("Цена, ₽", S.head_r), Paragraph("Сумма, ₽", S.head_r)]
    else:
        widths = [9 * mm, BODY_W - 9 * mm - 15 * mm - 20 * mm, 15 * mm, 20 * mm]
        head = [Paragraph("№", S.head_c), Paragraph("Наименование", S.head), Paragraph("Ед.", S.head_c),
                Paragraph("Кол-во", S.head_r)]
    rows, style = [head], []
    n = numbering_start
    for title, items in sections:
        r = len(rows)
        sub = sum((i.quantity or 0) * (i.unit_price or 0) for i in items)
        if prices:
            rows.append(["", Paragraph(esc(title), S.sect), "", "", "", Paragraph(money(sub), S.sect_r)])
        else:
            rows.append(["", Paragraph(esc(title), S.sect), "", ""])
        style += [("BACKGROUND", (0, r), (-1, r), TINT), ("SPAN", (1, r), (-2 if prices else -1, r))]
        for i in items:
            q = i.quantity or 0
            line = [Paragraph(str(n), S.cell_mc), Paragraph(item_name(i.name), S.cell), Paragraph(esc(i.unit or "шт"), S.cell_c),
                    Paragraph(num(q), S.cell_r)]
            if prices:
                line += [Paragraph(money(i.unit_price or 0), S.cell_r), Paragraph(money(q * (i.unit_price or 0)), S.cell_r)]
            rows.append(line)
            n += 1
    t = Table(rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEABOVE", (0, 0), (-1, 0), 0.8, INK),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, INK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.35, RULE),
        ("LINEBELOW", (0, -1), (-1, -1), 0.8, INK),
        ("TOPPADDING", (0, 0), (-1, -1), 3.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        *style,
    ]))
    return t, n


def totals_block(t: Totals, *, label: str = "Итого", show_split: bool = True) -> Table:
    rows = []
    if show_split:
        rows += [["", Paragraph("Материалы и оборудование", S.tot_l), Paragraph(rub(t.materials), S.tot_v)],
                 ["", Paragraph("Работы", S.tot_l), Paragraph(rub(t.works), S.tot_v)]]
    if t.vat_rate > 0:
        rows += [["", Paragraph("Итого без НДС", S.tot_l), Paragraph(rub(t.base), S.tot_v)],
                 ["", Paragraph(f"НДС {t.vat_pct}%", S.tot_l), Paragraph(rub(t.vat), S.tot_v)]]
    else:
        rows += [["", Paragraph("НДС", S.tot_l), Paragraph("без НДС", S.tot_v)]]
    rows.append(["", Paragraph(label + (" с НДС" if t.vat_rate > 0 else ""), S.grand_l), Paragraph(rub(t.total), S.grand_v)])
    last = len(rows) - 1
    tb = Table(rows, colWidths=[BODY_W - 112 * mm, 70 * mm, 42 * mm])
    tb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                            ("LINEABOVE", (1, last), (-1, last), 0.8, INK),
                            ("TOPPADDING", (0, last), (-1, last), 6)]))
    return tb


def words_line(t: Totals, prefix: str = "Сумма прописью") -> Paragraph:
    vat = f", в том числе НДС {t.vat_pct}% — {rub(t.vat)}" if t.vat_rate > 0 else ", без НДС"
    return Paragraph(f"<font name='{FM}'>{prefix}:</font> {rub_words(t.total)}{vat}.", S.words)


def sign_table(left: tuple[str, list[str]], right: tuple[str, list[str]], stamp: bool | tuple[bool, bool] = True):
    """Две колонки: заголовок и реквизиты сверху, линии подписей — строго на одном уровне."""
    stamps = stamp if isinstance(stamp, tuple) else (stamp, stamp)

    def head(title: str, lines: list[str]) -> list:
        out = [Paragraph(f"<font name='{FS}'>{esc(title)}</font>", S.body), Spacer(1, 3)]
        return out + [Paragraph(l, S.small) for l in lines if l]

    def sig(who: str, mp: bool) -> list:
        out = [Spacer(1, 16), Paragraph(f"______________________ / {who}", S.body)]
        out.append(Paragraph("подпись" + ("&nbsp;" * 26 + "М.П." if mp else ""), S.tiny))
        return out

    l_who = left[1][-1] if left[1] else "____________"
    r_who = right[1][-1] if right[1] else "____________"
    t = Table([[head(left[0], left[1][:-1]), head(right[0], right[1][:-1])],
               [sig(l_who, stamps[0]), sig(r_who, stamps[1])]],
              colWidths=[BODY_W / 2 - 4 * mm, BODY_W / 2 + 4 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 10)]))
    return KeepTogether([t])


def _short(full: str | None) -> str:
    parts = (full or "").split()
    if len(parts) >= 3:
        return f"{parts[0]} {parts[1][0]}.{parts[2][0]}."
    if len(parts) == 2:
        return f"{parts[0]} {parts[1][0]}."
    return full or "____________"


def our_signer(ctx: Ctx) -> tuple[str, str]:
    """(должность, ФИО полностью) подписанта со стороны компании."""
    title = ctx.c("signer_title") or ("Индивидуальный предприниматель" if ctx.is_ip else "Руководитель")
    name = ctx.c("signer_name") or (ctx.director.full_name if ctx.director and ctx.director.full_name else "")
    return title, name


def our_req_lines(ctx: Ctx) -> list[str]:
    c = ctx
    lines = [f"<font name='{FM}'>{esc(c.org)}</font>"]
    if c.c("inn") or c.c("kpp"):
        lines.append("ИНН " + blank(c.c("inn"), 12) + (f", КПП {esc(c.c('kpp'))}" if c.c("kpp") else ""))
    if c.c("ogrn"):
        lines.append(("ОГРНИП " if c.is_ip else "ОГРН ") + esc(c.c("ogrn")))
    if c.c("address"):
        lines.append("Адрес: " + esc(c.c("address")))
    if c.c("bank_account"):
        lines.append(f"Р/с {esc(c.c('bank_account'))}" + (f" в {esc(c.c('bank_name'))}" if c.c("bank_name") else ""))
    if c.c("bank_bik") or c.c("bank_corr_account"):
        lines.append(f"БИК {blank(c.c('bank_bik'), 9)}" + (f", к/с {esc(c.c('bank_corr_account'))}" if c.c("bank_corr_account") else ""))
    if c.c("phone") or c.c("email"):
        lines.append(", ".join(esc(x) for x in [c.c("phone"), c.c("email")] if x))
    return lines


def client_req_lines(ctx: Ctx) -> list[str]:
    cl = ctx.client
    if not cl:
        return ["_" * 34, "Адрес: " + "_" * 28, "Телефон: " + "_" * 25]
    lines = [f"<font name='{FM}'>{esc(cl.name)}</font>"]
    if ctx.client_company:
        lines.append("ИНН " + blank(cl.inn, 12) + (f", КПП {esc(cl.kpp)}" if cl.kpp else ""))
        lines.append("Адрес: " + blank(cl.address, 28))
    else:
        lines.append("Паспорт: серия ______ № __________")
        lines.append("выдан " + "_" * 30)
        lines.append("Адрес регистрации: " + blank(cl.address, 22))
    if cl.phone or cl.email:
        lines.append(", ".join(esc(x) for x in [cl.phone, cl.email] if x))
    return lines


def client_signer_short(ctx: Ctx) -> str:
    cl = ctx.client
    if not cl:
        return "____________"
    if ctx.client_company:
        m = re.search(r"([А-ЯЁ][а-яё]+)\s+([А-ЯЁ])[а-яё.]*\s*([А-ЯЁ])?", cl.signer or "")
        return f"{m.group(1)} {m.group(2)}.{(m.group(3) + '.') if m.group(3) else ''}" if m else "____________"
    return _short(cl.name)


# ── документы ────────────────────────────────────────────────────────────────

def _project_line(ctx: Ctx) -> str:
    p = ctx.project
    return esc(p.name) + (f", {esc(p.address)}" if p.address else "")


def generate_estimate(project: Project, company: CompanySettings | None, path: str) -> str:
    S.init()
    ctx = make_ctx(project, company)
    t = ctx.totals
    ref = f"Смета № {ctx.number} от {ctx.now:%d.%m.%Y}"
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        doc = _Doc(path, ctx, "Смета", ref)
        story = letterhead(ctx, tmp) + [NextPageTemplate("later")]
        story += title_block("Смета на " + ("монтаж сетевой инфраструктуры" if ctx.network else "электромонтажные работы"),
                             f"№ {ctx.number} от {ru_date(ctx.now)}")
        story.append(facts([
            ("Объект", esc(project.name)), ("Адрес", esc(project.address) or "—"),
            ("Заказчик", esc(ctx.client.name) if ctx.client else "—"),
            ("Подрядчик", esc(ctx.org)), ("Менеджер", esc(ctx.manager.full_name) if ctx.manager and ctx.manager.full_name else "—"),
            ("Расчётная мощность", f"{num(round(project.total_load_kw or 0, 2))} кВт" if not ctx.network else "—"),
        ]))
        story.append(Spacer(1, 12))
        table, _ = items_table(ctx, ctx.sections())
        story += [table, Spacer(1, 8), totals_block(t), Spacer(1, 6), words_line(t, "Итого по смете"), Spacer(1, 6)]
        notes = ["Цены указаны в рублях. Материалы — по ценам на дату составления сметы; при изменении объёма работ "
                 "стоимость уточняется по фактическим объёмам."]
        if getattr(project, "include_amortization", False):
            notes.append("В стоимость работ включена амортизация инструмента — 5%.")
        for n in notes:
            story.append(Paragraph(n, S.small))
        story.append(Spacer(1, 22))
        mgr = ctx.manager.full_name if ctx.manager and ctx.manager.full_name else ""
        story.append(sign_table(("Составил", [esc(ctx.org), _short(mgr) if mgr else "____________"]),
                                ("Согласовано заказчиком", [esc(ctx.client.name) if ctx.client else "", client_signer_short(ctx)]),
                                stamp=False))
        doc.build2(story)
    return path


def generate_proposal(project: Project, company: CompanySettings | None, path: str) -> str:
    from app.services.pdf import _build_proposal_blocks

    S.init()
    ctx = make_ctx(project, company)
    t = ctx.totals
    ref = f"Коммерческое предложение № {ctx.number} от {ctx.now:%d.%m.%Y}"
    blocks = _build_proposal_blocks(project)
    # блоки — раскладка по помещениям; итог всегда равен смете
    bw = sum(b.works for b in blocks) or 1
    bm = sum(b.materials for b in blocks) or 1
    kw, km = t.works / bw, t.materials / bm
    points = sum(c.quantity for r in project.rooms or [] for c in r.consumers if c.type.value not in ("breaker",))
    cable = sum(l.length_m or 0 for l in project.cable_lines or [])
    from datetime import timedelta

    valid = ctx.now + timedelta(days=ctx.offer_days)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        doc = _Doc(path, ctx, "Коммерческое предложение", ref)
        story = letterhead(ctx, tmp) + [NextPageTemplate("later")]
        story += title_block("Коммерческое предложение",
                             f"№ {ctx.number} от {ru_date(ctx.now)} · действует до {valid:%d.%m.%Y}")
        parts = (ctx.client.name or "").split() if ctx.client and not ctx.client_company else []
        greet = f"Здравствуйте, {esc(parts[1])} {esc(parts[2])}! " if len(parts) == 3 else ""
        intro = (f"{greet}"
                 f"Предлагаем выполнить {ctx.works_phrase} на объекте «{esc(project.name)}»"
                 f"{(', ' + esc(project.address)) if project.address else ''}. "
                 "Стоимость рассчитана по плану объекта и включает материалы, работы и сборку щита.")
        story.append(Paragraph(intro, S.p))
        story.append(Spacer(1, 8))

        def tile(value: str, label: str):
            return [Paragraph(value, S.big_num), Paragraph(label, S.big_lbl)]

        wd = ctx.c("work_days")
        tiles = Table([[tile(rub(t.total, kop=False), "стоимость под ключ" + (" с НДС" if t.vat_rate > 0 else "")),
                        tile(f"{wd} раб. дн." if wd else "по графику", "срок монтажа"),
                        tile(f"{ctx.warranty} мес." if ctx.warranty else "—", "гарантия на работы"),
                        tile(f"{num(points)} · {num(round(cable))} м", "точек · кабеля")]],
                      colWidths=[BODY_W * 0.31, BODY_W * 0.23, BODY_W * 0.23, BODY_W * 0.23])
        tiles.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), ACCENT_TINT), ("BACKGROUND", (1, 0), (-1, 0), TINT),
                                   ("LINEAFTER", (0, 0), (-2, 0), 2, colors.white),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 9),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 9), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story += [tiles, Spacer(1, 6), Paragraph("Расчёт по помещениям", S.h2)]

        head = [Paragraph("Помещение", S.head), Paragraph("Состав", S.head), Paragraph("Материалы, ₽", S.head_r),
                Paragraph("Работы, ₽", S.head_r), Paragraph("Итого, ₽", S.head_r)]
        rows = [head]
        for b in blocks:
            if b.materials <= 0 and b.works <= 0:
                continue  # помещение без точек — не показываем строку из нулей
            m, w = b.materials * km, b.works * kw
            rows.append([Paragraph(esc(b.title), S.cell), Paragraph(item_name(b.hint), S.cell_m),
                         Paragraph(money(m, False), S.cell_r), Paragraph(money(w, False), S.cell_r),
                         Paragraph(f"<font name='{FM}'>{money(m + w, False)}</font>", S.cell_r)])
        rows.append([Paragraph(f"<font name='{FS}'>Итого без НДС</font>" if t.vat_rate > 0 else f"<font name='{FS}'>Итого</font>", S.cell), "",
                     Paragraph(money(t.materials, False), S.cell_r), Paragraph(money(t.works, False), S.cell_r),
                     Paragraph(f"<font name='{FS}'>{money(t.base, False)}</font>", S.cell_r)])
        tb = Table(rows, colWidths=[BODY_W * 0.27, BODY_W * 0.27, BODY_W * 0.15, BODY_W * 0.15, BODY_W * 0.16], repeatRows=1)
        tb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                ("LINEABOVE", (0, 0), (-1, 0), 0.8, INK), ("LINEBELOW", (0, 0), (-1, 0), 0.6, INK),
                                ("LINEBELOW", (0, 1), (-1, -2), 0.35, RULE), ("LINEABOVE", (0, -1), (-1, -1), 0.8, INK),
                                ("TOPPADDING", (0, 0), (-1, -1), 4.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
                                ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]))
        story += [tb, Spacer(1, 6)]
        story.append(totals_block(t, label="Итого к оплате", show_split=False))
        story.append(Spacer(1, 4))

        incl = (["Монтаж точек: розетки, выключатели, светильники", "Прокладка кабеля по трассам плана",
                 "Распаечные коробки и соединения", "Сборка и подключение щита", "Проверка линий и пусконаладка",
                 "Фотоотчёт по каждой точке до закрытия стен"]
                if not ctx.network else
                ["Прокладка кабелей СКС по трассам плана", "Монтаж и подключение точек: RJ-45, камеры, Wi-Fi, СКУД",
                 "Сборка и коммутация шкафа", "Маркировка и тестирование линий", "Настройка оборудования",
                 "Фотоотчёт по каждой точке"])
        cond = [f"Аванс {ctx.advance_pct}% — при подписании договора, остаток — после подписания акта." if ctx.advance_pct
                else "Оплата — после подписания акта выполненных работ.",
                f"Гарантия на выполненные работы — {ctx.warranty} мес. с даты подписания акта." if ctx.warranty else "",
                "Цена фиксируется договором; меняется только при изменении объёма работ по согласованию сторон.",
                f"Предложение действительно до {valid:%d.%m.%Y}."]
        two = Table([[[Paragraph("Что входит", S.clause)] + [Paragraph("•&nbsp;&nbsp;" + esc(x), S.body) for x in incl],
                      [Paragraph("Условия", S.clause)] + [Paragraph("•&nbsp;&nbsp;" + esc(x), S.body) for x in cond if x]]],
                    colWidths=[BODY_W / 2, BODY_W / 2])
        two.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("RIGHTPADDING", (0, 0), (-1, -1), 10)]))
        story += [CondPageBreak(55 * mm), two, Spacer(1, 14)]

        mgr = ctx.manager
        contact = []
        if mgr and (mgr.full_name or mgr.phone):
            contact.append(f"<font name='{FS}'>{esc(mgr.full_name or mgr.username)}</font>, менеджер объекта")
            if mgr.phone or mgr.email:
                contact.append(" · ".join(esc(x) for x in [mgr.phone, mgr.email] if x))
        elif ctx.c("phone"):
            contact.append(f"<font name='{FS}'>Телефон:</font> {esc(ctx.c('phone'))}")
        sig_t, sig_n = our_signer(ctx)
        sign = [Paragraph(f"{esc(sig_t)}", S.small), Spacer(1, 14),
                Paragraph(f"______________________ / {esc(_short(sig_n)) if sig_n else '____________'}", S.body)]
        foot = Table([[[Paragraph("Готовы ответить на вопросы", S.clause)] + [Paragraph(x, S.body) for x in contact], sign]],
                     colWidths=[BODY_W * 0.55, BODY_W * 0.45])
        foot.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                  ("LINEABOVE", (0, 0), (-1, 0), 0.5, RULE), ("TOPPADDING", (0, 0), (-1, -1), 8)]))
        story.append(KeepTogether([foot]))
        doc.build2(story)
    return path


def _parties(ctx: Ctx, us_role: str, them_role: str) -> str:
    title, name = our_signer(ctx)
    if ctx.is_ip:
        us = (f"<b>{esc(ctx.org)}</b>"
              f"{(', ОГРНИП ' + esc(ctx.c('ogrn'))) if ctx.c('ogrn') else ''}, именуемый в дальнейшем «{us_role}»")
    else:
        basis = ctx.c("signer_basis") or "Устава"
        us = (f"<b>{esc(ctx.org)}</b>, именуемое в дальнейшем «{us_role}», от имени которого действует "
              f"{esc(title).lower() if title else '_______'} {blank(name, 28)}, на основании {esc(basis)}")
    cl = ctx.client
    if cl and ctx.client_company:
        them = (f"<b>{esc(cl.name)}</b>, именуемое в дальнейшем «{them_role}»"
                f"{(', от имени которого действует ' + esc(cl.signer)) if cl.signer else ', в лице ' + '_' * 34}")
    elif cl:
        them = f"гражданин(ка) <b>{esc(cl.name)}</b>, именуемый(ая) в дальнейшем «{them_role}»"
    else:
        them = f"{'_' * 40}, именуемый(ая) в дальнейшем «{them_role}»"
    return f"{us}, с одной стороны, и {them}, с другой стороны, совместно именуемые «Стороны»,"


def generate_contract(project: Project, company: CompanySettings | None, path: str) -> str:
    S.init()
    ctx = make_ctx(project, company)
    t = ctx.totals
    ref = f"Договор подряда № {ctx.number}"
    consumer = not ctx.client_company
    adv = ctx.advance_pct
    adv_sum = round(t.total * adv / 100, 2)
    wd = ctx.c("work_days")
    norms = ("СП 76.13330.2016, СП 134.13330.2022 и документацией изготовителей оборудования"
             if ctx.network else "Правилами устройства электроустановок (ПУЭ), СП 256.1325800.2016 и СП 76.13330.2016")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

    clauses: list[tuple[str, list[str]]] = [
        ("1. Предмет договора", [
            f"Подрядчик обязуется по заданию Заказчика выполнить {ctx.works_phrase} на объекте: "
            f"{_project_line(ctx)} (далее — «Объект»), а Заказчик обязуется принять и оплатить результат работ.",
            "Состав, объём и стоимость работ и материалов определены Сметой (Приложение № 1), "
            "которая является неотъемлемой частью Договора.",
            "Работы выполняются из материалов Подрядчика, если иное не согласовано Сторонами в Смете.",
        ]),
        ("2. Цена договора и порядок расчётов", [
            f"Цена Договора составляет <b>{rub(t.total)}</b> ({rub_words(t.total)})"
            + (f", в том числе НДС {t.vat_pct}% — {rub(t.vat)}." if t.vat_rate > 0 else ", без НДС."),
            (f"Заказчик выплачивает аванс в размере {adv}% цены Договора — <b>{rub(adv_sum)}</b> — в течение 3 (трёх) "
             "рабочих дней с даты подписания Договора." if adv else
             "Аванс Договором не предусмотрен."),
            f"Оставшаяся часть цены — <b>{rub(round(t.total - adv_sum, 2))}</b> — выплачивается в течение 5 (пяти) "
            "рабочих дней с даты подписания Акта выполненных работ.",
            "Цена Договора изменяется только при изменении объёма работ по письменному соглашению Сторон. "
            "Дополнительные работы выполняются после согласования их стоимости.",
            "Оплата производится наличными денежными средствами или перечислением на расчётный счёт Подрядчика."
            if consumer else "Оплата производится перечислением на расчётный счёт Подрядчика.",
        ]),
        ("3. Сроки выполнения работ", [
            "Подрядчик приступает к работам в течение 3 (трёх) рабочих дней с даты получения аванса и обеспечения "
            "доступа на Объект." if adv else
            "Подрядчик приступает к работам в течение 3 (трёх) рабочих дней с даты подписания Договора и обеспечения "
            "доступа на Объект.",
            (f"Срок выполнения работ — {wd} ({int_words(int(wd))}) {plural(int(wd), ('рабочий день', 'рабочих дня', 'рабочих дней'))} "
             "с даты начала работ." if wd else
             "Срок выполнения работ — ______ рабочих дней с даты начала работ."),
            "Срок продлевается на время задержки по вине Заказчика: отсутствие доступа на Объект, электроснабжения, "
            "изменение задания, задержка оплаты.",
        ]),
        ("4. Обязанности Подрядчика", [
            f"Выполнить работы качественно, в соответствии со Сметой, {norms}.",
            "Обеспечить работы инструментом и квалифицированным персоналом, соблюдать правила охраны труда "
            "и пожарной безопасности на Объекте.",
            "Поддерживать порядок в зоне работ, по окончании работ вывезти строительный мусор, образовавшийся по вине Подрядчика.",
            "До закрытия скрытых работ (штробы, потолки, короба) передать Заказчику фотоотчёт по каждой точке и трассе.",
            "Незамедлительно сообщать Заказчику об обстоятельствах, которые могут повлиять на качество или сроки работ.",
        ]),
        ("5. Обязанности Заказчика", [
            "Обеспечить Подрядчику доступ на Объект в согласованное время, электроснабжение для инструмента "
            "и место для хранения материалов.",
            "Своевременно согласовывать решения, требующие его участия, и принимать выполненные работы.",
            "Оплатить работы в порядке и сроки, установленные разделом 2 Договора.",
        ]),
        ("6. Сдача и приёмка работ", [
            "По окончании работ Подрядчик передаёт Заказчику Акт выполненных работ, исполнительную документацию "
            "и фотоотчёт по точкам.",
            "Заказчик в течение 5 (пяти) рабочих дней подписывает Акт или направляет мотивированный отказ с перечнем "
            "замечаний. Подрядчик устраняет обоснованные замечания за свой счёт в согласованный срок.",
            "Если в указанный срок Заказчик не подписал Акт и не направил мотивированный отказ, работы считаются принятыми.",
        ]),
        ("7. Гарантии", [
            f"Подрядчик гарантирует качество выполненных работ в течение {ctx.warranty} "
            f"({int_words(ctx.warranty)}) {plural(ctx.warranty, ('месяца', 'месяцев', 'месяцев'))} с даты подписания Акта."
            if ctx.warranty else "Гарантийный срок на работы устанавливается в соответствии с законодательством РФ.",
            "Гарантия на материалы и оборудование — в пределах гарантии изготовителя.",
            "Гарантия не распространяется на недостатки, возникшие из-за неправильной эксплуатации, вмешательства "
            "третьих лиц, перегрузки сети или аварий во внешних сетях.",
        ]),
        ("8. Ответственность сторон", [
            "За неисполнение или ненадлежащее исполнение обязательств Стороны несут ответственность в соответствии "
            "с законодательством Российской Федерации, в том числе Законом РФ «О защите прав потребителей»."
            if consumer else
            "За нарушение сроков выполнения работ Подрядчик уплачивает пени в размере 0,1% от стоимости невыполненных "
            "работ за каждый день просрочки, но не более 10% цены Договора.",
            "" if consumer else
            "За нарушение сроков оплаты Заказчик уплачивает пени в размере 0,1% от неоплаченной суммы за каждый день "
            "просрочки, но не более 10% цены Договора.",
            "Стороны освобождаются от ответственности за неисполнение обязательств вследствие обстоятельств "
            "непреодолимой силы, о наступлении которых сторона уведомляет другую в течение 5 (пяти) дней.",
        ]),
        ("9. Разрешение споров", [
            "Споры решаются путём переговоров. Срок ответа на письменную претензию — 10 (десять) дней.",
            "При недостижении согласия спор передаётся в суд в соответствии с законодательством РФ"
            + (", в том числе по выбору потребителя." if consumer else " по месту нахождения ответчика."),
        ]),
        ("10. Заключительные положения", [
            "Договор вступает в силу с даты подписания и действует до полного исполнения Сторонами обязательств.",
            "Изменения и дополнения действительны, если совершены в письменной форме и подписаны обеими Сторонами.",
            "Договор составлен в двух экземплярах, имеющих равную юридическую силу, по одному для каждой из Сторон.",
            "Приложение № 1 — Смета.",
        ]),
    ]

    with tempfile.TemporaryDirectory() as tmp:
        doc = _Doc(path, ctx, "Договор подряда", ref)
        story = letterhead(ctx, tmp) + [NextPageTemplate("later")]
        story.append(Paragraph(f"Договор подряда № {ctx.number}", _st("ct", fontName=FS, fontSize=16, leading=20, alignment=TA_CENTER)))
        story.append(Paragraph("на выполнение " + ("работ по монтажу сетевой инфраструктуры" if ctx.network else "электромонтажных работ"),
                               _st("cs", fontSize=9.6, leading=13, alignment=TA_CENTER, textColor=MUTED)))
        story.append(Spacer(1, 10))
        place = Table([[Paragraph(esc(ctx.city) or "г. ____________", S.body),
                        Paragraph(ru_date(ctx.now), _st("dr", alignment=TA_RIGHT))]], colWidths=[BODY_W / 2] * 2)
        place.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        story += [place, Spacer(1, 8)]
        story.append(Paragraph(_parties(ctx, "Подрядчик", "Заказчик") + " заключили настоящий договор (далее — «Договор») о нижеследующем:", S.p))
        for head, items in clauses:
            block = [Paragraph(head, S.clause)]
            sec = head.split(".")[0]
            k = 1
            for it in items:
                if not it:
                    continue
                block.append(Paragraph(f"{sec}.{k}. {it}", S.p))
                k += 1
            story.append(KeepTogether(block[:2]))
            story += block[2:]
        story.append(CondPageBreak(70 * mm))
        story.append(Paragraph("11. Реквизиты и подписи сторон", S.clause))
        story.append(Spacer(1, 4))
        st, sn = our_signer(ctx)
        story.append(sign_table(("Подрядчик", our_req_lines(ctx) + [_short(sn) if sn else "____________"]),
                                ("Заказчик", client_req_lines(ctx) + [client_signer_short(ctx)]),
                                stamp=(True, ctx.client_company)))

        # Приложение 1 — смета
        story.append(PageBreak())
        story.append(Paragraph(f"Приложение № 1<br/>к Договору подряда № {ctx.number} от {ctx.now:%d.%m.%Y}",
                               _st("app", fontSize=8.4, leading=11, alignment=TA_RIGHT, textColor=MUTED)))
        story.append(Spacer(1, 6))
        story += title_block("Смета", _project_line(ctx))
        table, _ = items_table(ctx, ctx.sections())
        story += [table, Spacer(1, 8), totals_block(t), Spacer(1, 6), words_line(t, "Итого по смете"), Spacer(1, 22)]
        story.append(sign_table(("Подрядчик", [_short(sn) if sn else "____________"]),
                                ("Заказчик", [client_signer_short(ctx)]), stamp=(True, ctx.client_company)))
        doc.build2(story)
    return path


def generate_act(project: Project, company: CompanySettings | None, path: str) -> str:
    S.init()
    ctx = make_ctx(project, company)
    t = ctx.totals
    ref = f"Акт № {ctx.number} от {ctx.now:%d.%m.%Y}"
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        doc = _Doc(path, ctx, "Акт выполненных работ", ref)
        story = letterhead(ctx, tmp) + [NextPageTemplate("later")]
        story += title_block(f"Акт выполненных работ № {ctx.number}",
                             f"от {ru_date(ctx.now)} · к Договору подряда № {ctx.number}")
        story.append(facts([
            ("Подрядчик", esc(ctx.org)), ("Заказчик", esc(ctx.client.name) if ctx.client else "—"),
            ("Объект", _project_line(ctx)),
        ], cols=3))
        story.append(Spacer(1, 10))
        story.append(Paragraph(
            f"{_parties(ctx, 'Подрядчик', 'Заказчик')} составили настоящий Акт о том, что Подрядчик выполнил, "
            f"а Заказчик принял следующие работы и материалы:", S.p))
        story.append(Spacer(1, 6))
        table, n = items_table(ctx, ctx.sections())
        story += [table, Spacer(1, 8), totals_block(t, label="Всего"), Spacer(1, 6)]
        story.append(KeepTogether([Paragraph(f"Всего наименований {n - 1}, на сумму {rub(t.total)}.", S.body), words_line(t)]))
        closing = [Spacer(1, 8)]
        for line in ["Работы выполнены в полном объёме, в установленные сроки и с надлежащим качеством. "
                     "Заказчик претензий по объёму, качеству и срокам выполнения работ не имеет.",
                     (f"Гарантийный срок — {ctx.warranty} мес. с даты подписания настоящего Акта. " if ctx.warranty else "")
                     + "Акт составлен в двух экземплярах, по одному для каждой из Сторон."]:
            closing.append(Paragraph(line, S.p))
        closing.append(Spacer(1, 18))
        st, sn = our_signer(ctx)
        closing.append(sign_table(("Работы сдал — Подрядчик", [esc(ctx.org), esc(st) if st else "", _short(sn) if sn else "____________"]),
                                  ("Работы принял — Заказчик", [esc(ctx.client.name) if ctx.client else "", client_signer_short(ctx)]),
                                  stamp=(True, ctx.client_company)))
        story.append(KeepTogether(closing))
        doc.build2(story)
    return path


def generate_invoice(project: Project, company: CompanySettings | None, path: str) -> str:
    S.init()
    ctx = make_ctx(project, company)
    t = ctx.totals
    ref = f"Счёт № {ctx.number} от {ctx.now:%d.%m.%Y}"
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

    def bp(text, style=S.cell):
        return Paragraph(text, style)

    with tempfile.TemporaryDirectory() as tmp:
        doc = _Doc(path, ctx, "Счёт на оплату", ref)
        story = letterhead(ctx, tmp) + [NextPageTemplate("later")]
        # банковский блок — как в образце счёта (ЦБ / 1С)
        w = [BODY_W * 0.52, BODY_W * 0.1, BODY_W * 0.38]
        bank = Table([
            [bp(f"{blank(ctx.c('bank_name'), 40)}"), bp("БИК", S.cell_m), bp(blank(ctx.c("bank_bik"), 12))],
            [bp("Банк получателя", S.cell_m), bp("Сч. №", S.cell_m), bp(blank(ctx.c("bank_corr_account"), 22))],
            [bp(f"ИНН {blank(ctx.c('inn'), 12)}&nbsp;&nbsp;&nbsp;&nbsp;КПП {esc(ctx.c('kpp')) or '—'}"), bp("Сч. №", S.cell_m),
             bp(blank(ctx.c("bank_account"), 22))],
            [bp(f"<font name='{FM}'>{esc(ctx.org)}</font>"), "", ""],
            [bp("Получатель", S.cell_m), "", ""],
        ], colWidths=w)
        bank.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.7, INK), ("LINEAFTER", (0, 0), (1, -1), 0.5, INK),
            ("LINEBELOW", (0, 1), (-1, 1), 0.5, INK), ("LINEBELOW", (1, 0), (-1, 0), 0.5, INK),
            ("LINEAFTER", (0, 2), (0, 2), 0.5, INK),
            ("SPAN", (1, 3), (1, 4)), ("SPAN", (2, 3), (2, 4)),
            ("SPAN", (1, 1), (1, 1)), ("LINEBELOW", (0, 2), (0, 2), 0.5, INK),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ("LEFTPADDING", (0, 0), (-1, -1), 5), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story += [bank, Spacer(1, 12)]
        story.append(Paragraph(f"Счёт на оплату № {ctx.number} от {ru_date(ctx.now)}",
                               _st("it", fontName=FS, fontSize=15, leading=19)))
        story.append(Table([[""]], colWidths=[BODY_W], rowHeights=[2],
                           style=[("LINEBELOW", (0, 0), (-1, -1), 1.4, INK)]))
        story.append(Spacer(1, 6))
        cl = ctx.client

        def party(label, text):
            r = Table([[bp(label, S.cell_m), bp(text)]], colWidths=[28 * mm, BODY_W - 28 * mm])
            r.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 2),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            return r

        us = ", ".join(x for x in [f"<font name='{FM}'>{esc(ctx.org)}</font>",
                                   f"ИНН {esc(ctx.c('inn'))}" if ctx.c("inn") else "",
                                   f"КПП {esc(ctx.c('kpp'))}" if ctx.c("kpp") else "",
                                   esc(ctx.c("address")), esc(ctx.c("phone"))] if x)
        them = (", ".join(x for x in [f"<font name='{FM}'>{esc(cl.name)}</font>",
                                      f"ИНН {esc(cl.inn)}" if getattr(cl, "inn", None) else "",
                                      f"КПП {esc(cl.kpp)}" if getattr(cl, "kpp", None) else "",
                                      esc(cl.address), esc(cl.phone)] if x) if cl else "_" * 50)
        story += [party("Поставщик<br/>(исполнитель)", us), party("Покупатель<br/>(заказчик)", them),
                  party("Основание", f"Договор подряда № {ctx.number}"), Spacer(1, 8)]

        lines = []
        if t.works:
            lines.append((f"{ctx.works_phrase[0].upper() + ctx.works_phrase[1:]} на объекте «{esc(project.name)}»", "усл.", 1, t.works))
        if t.materials:
            lines.append((f"Материалы и оборудование по смете к договору № {ctx.number}", "компл.", 1, t.materials))
        head = [bp("№", S.head_c), bp("Товары (работы, услуги)", S.head), bp("Кол-во", S.head_r), bp("Ед.", S.head_c),
                bp("Цена, ₽", S.head_r), bp("Сумма, ₽", S.head_r)]
        rows = [head] + [[bp(str(i + 1), S.cell_c), bp(n), bp(num(q), S.cell_r), bp(u, S.cell_c), bp(money(s), S.cell_r),
                          bp(money(s), S.cell_r)] for i, (n, u, q, s) in enumerate(lines)]
        tb = Table(rows, colWidths=[9 * mm, BODY_W - 9 * mm - 16 * mm - 15 * mm - 28 * mm - 28 * mm, 16 * mm, 15 * mm, 28 * mm, 28 * mm])
        tb.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, INK), ("BACKGROUND", (0, 0), (-1, 0), TINT),
                                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        story += [tb, Spacer(1, 6), totals_block(t, label="Всего к оплате", show_split=False), Spacer(1, 6)]
        story.append(Paragraph(f"Всего наименований {len(lines)}, на сумму {rub(t.total)}", S.body))
        story.append(Paragraph(f"<font name='{FS}'>{rub_words(t.total)}</font>", S.body))
        story.append(Spacer(1, 6))
        story.append(Paragraph("Оплата данного счёта означает согласие с условиями договора подряда. "
                               "В назначении платежа укажите номер счёта.", S.small))
        story.append(Table([[""]], colWidths=[BODY_W], rowHeights=[8], style=[("LINEBELOW", (0, 0), (-1, -1), 1.4, INK)]))
        story.append(Spacer(1, 18))
        st, sn = our_signer(ctx)
        if ctx.is_ip:
            sig = Table([[bp(f"<font name='{FM}'>Индивидуальный предприниматель</font>"), bp("______________________"),
                          bp(esc(_short(sn)) if sn else "____________")]],
                        colWidths=[BODY_W * 0.4, BODY_W * 0.32, BODY_W * 0.28])
        else:
            sig = Table([[bp(f"<font name='{FM}'>Руководитель</font>"), bp("______________________"), bp(esc(_short(sn)) if sn else "____________")],
                         [bp(f"<font name='{FM}'>Бухгалтер</font>"), bp("______________________"), bp("____________")]],
                        colWidths=[BODY_W * 0.4, BODY_W * 0.32, BODY_W * 0.28], rowHeights=[12 * mm, 12 * mm])
        sig.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
        story += [sig, Spacer(1, 4), Paragraph("М.П.", S.tiny)]
        doc.build2(story)
    return path
