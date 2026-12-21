"""
gostlib — оформление чертежей по ГОСТ (СПДС/ЕСКД) для комплекта IT-эксперт.

Один источник геометрии -> два выхода:
  * PDF  (matplotlib, текст — векторные контуры шрифта)
  * DXF R2010 (ezdxf): каждый лист альбома — отдельная вкладка-лист (Layout) 1:1 мм
+ автопроверка надписей (пересечение с линиями, выход за графу/рамку, наложения)
+ PNG-превью каждого листа.

Все размеры — в мм. Начало координат листа — левый нижний угол формата.

Минимальный пример:
    from gostlib import Album, Sheet
    alb = Album(code="ИТЭ.КГО.АТС", org="IT-эксперт", obj="Гостиничный комплекс ...")
    s = alb.add_sheet("A3", title="Схема структурная")
    s.text(100, 150, "A1 Шлюз", 3.5, layer="EQ")
    alb.build("out/ИТЭ.КГО.АТС_Комплект")   # -> .pdf + .dxf + превью + отчёт проверки
"""
from __future__ import annotations

import glob
import math
import os
import platform
import sys
import warnings
from dataclasses import dataclass, field

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from matplotlib.font_manager import FontProperties  # noqa: E402
from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.textpath import TextPath  # noqa: E402
from matplotlib.transforms import Affine2D  # noqa: E402

# --------------------------------------------------------------------------
# Константы оформления
# --------------------------------------------------------------------------
FORMATS = {  # (ширина, высота) в книжной ориентации
    "A4": (210, 297),
    "A3": (297, 420),
    "A2": (420, 594),
}
H_ALLOWED = (2.5, 3.5, 5.0, 7.0)
LW_MAIN = 0.5          # основная линия, мм
LW_THIN_PDF = 0.18     # тонкая линия в PDF, мм (в DXF ширина 0)

LAYERS = {  # имя: цвет ACI
    "0": 7, "FRAME": 7, "TEXT": 7, "TABLE": 7, "EQ": 7, "WALL": 8,
    "NET": 3, "PWR": 1, "FREE": 8,
    "GRP1": 5, "GRP2": 30, "GRP3": 6, "GRP4": 4,
    # волокна по TIA-598 (1 синий … 12 бирюзовый) — для схем сварки
    "FO1": 5, "FO2": 30, "FO3": 3, "FO4": 34, "FO5": 8, "FO6": 9,
    "FO7": 1, "FO8": 250, "FO9": 2, "FO10": 6, "FO11": 221, "FO12": 4,
}
ACI_RGB = {1: "#d00000", 3: "#008a00", 4: "#008a8a", 5: "#0030d0",
           6: "#a000a0", 7: "#000000", 8: "#808080", 30: "#e07000",
           2: "#c9a800", 9: "#b8b8b8", 34: "#8b4513", 221: "#ff4fa3", 250: "#202020"}

# Слои линий связи/проводов: на их истинных пересечениях рисуется полукруг-
# перескок (мостик), а не крест (ГОСТ 2.721). EQ/FRAME/TEXT/TABLE/FREE — не провода.
WIRE_LAYERS = {"NET", "PWR", "GRP1", "GRP2", "GRP3", "GRP4",
               "FO1", "FO2", "FO3", "FO4", "FO5", "FO6",
               "FO7", "FO8", "FO9", "FO10", "FO11", "FO12"}

# --------------------------------------------------------------------------
# Шрифт
# --------------------------------------------------------------------------
FONT_NAMES = ("ISOCPEUR.TTF", "isocpeur.ttf")


def find_font(explicit: str | None = None) -> tuple[str, bool]:
    """Ищет ISOCPEUR.TTF (прямой, как в чертежах заказчиков). Возвращает (путь, найден_ли_гостовский)."""
    cands = []
    if explicit:
        cands.append(explicit)
    if os.environ.get("GOST_FONT"):
        cands.append(os.environ["GOST_FONT"])
    here = os.path.dirname(os.path.abspath(__file__))
    for n in FONT_NAMES:
        cands += [os.path.join(here, "..", "fonts", n), os.path.join(os.getcwd(), "fonts", n),
                  os.path.join(os.getcwd(), n)]
    sysname = platform.system()
    if sysname == "Windows":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        local = os.environ.get("LOCALAPPDATA", "")
        for n in FONT_NAMES:
            cands.append(os.path.join(windir, "Fonts", n))
            if local:
                cands.append(os.path.join(local, "Microsoft", "Windows", "Fonts", n))
        for base in (r"C:\Program Files\Autodesk", r"C:\Program Files (x86)\Autodesk"):
            cands += glob.glob(os.path.join(base, "*", "Fonts", "[Ii][Ss][Oo][Cc][Pp][Ee][Uu][Rr].[Tt][Tt][Ff]"))
    elif sysname == "Darwin":
        cands += glob.glob("/Applications/Autodesk/AutoCAD*/AutoCAD*.app/Contents/Resources/Fonts/ttf/ISOCPEUR.TTF")
        cands += [os.path.expanduser("~/Library/Fonts/ISOCPEUR.TTF"), "/Library/Fonts/ISOCPEUR.TTF"]
    else:
        cands += glob.glob(os.path.expanduser("~/.local/share/fonts/**/[Ii][Ss][Oo][Cc][Pp][Ee][Uu][Rr].[Tt][Tt][Ff]"), recursive=True)
        cands += glob.glob("/usr/share/fonts/**/[Ii][Ss][Oo][Cc][Pp][Ee][Uu][Rr].[Tt][Tt][Ff]", recursive=True)
    for c in cands:
        if c and os.path.isfile(c):
            return os.path.abspath(c), True
    # запасной вариант — только для черновика
    import matplotlib as _m
    fb = os.path.join(os.path.dirname(_m.__file__), "mpl-data", "fonts", "ttf", "DejaVuSans.ttf")
    warnings.warn("ISOCPEUR.TTF не найден — PDF будет ЧЕРНОВИКОМ на DejaVu Sans. "
                  "Укажите путь: переменная GOST_FONT или папка fonts/ рядом со scripts/.")
    return fb, False


class Font:
    def __init__(self, path: str | None = None):
        self.path, self.is_gost = find_font(path)
        self.fp = FontProperties(fname=self.path)
        cap = TextPath((0, 0), "Н", size=100, prop=self.fp).get_extents()
        self.cap_ratio = cap.height / 100.0  # высота прописной / кегль
        self._cache: dict = {}

    def size_for(self, h: float) -> float:
        return h / self.cap_ratio

    def outline(self, s: str, h: float):
        key = (s, h)
        if key not in self._cache:
            self._cache[key] = TextPath((0, 0), s, size=self.size_for(h), prop=self.fp)
        return self._cache[key]

    def extents(self, s: str, h: float):
        """(x0, y0, x1, y1) контура по опорным точкам (быстро; охватывает кривые с запасом)."""
        key = ("ext", s, h)
        if key not in self._cache:
            v = self.outline(s, h).vertices
            self._cache[key] = ((float(v[:, 0].min()), float(v[:, 1].min()), float(v[:, 0].max()),
                                 float(v[:, 1].max())) if len(v) else (0.0, 0.0, 0.0, 0.0))
        return self._cache[key]

    def width(self, s: str, h: float, wf: float = 1.0) -> float:
        if not s.strip():
            return 0.0
        return self.extents(s, h)[2] * wf  # от точки вставки до правого края

    def wrap(self, s: str, h: float, maxw: float, wf: float = 1.0) -> list[str]:
        """Перенос по реальной ширине шрифта. Явные \\n сохраняются."""
        out: list[str] = []
        import re
        for para in s.split("\n"):
            # токены: слово с пробелом перед ним или часть слова после дефиса (перенос по дефису)
            toks = []
            words = []
            for w in para.split(" "):  # не отрывать «г.», «д.», «ул.», «№», «A1» от следующего слова
                if words and (re.fullmatch(r"\w{1,3}\.|№|[A-ZА-Я]\d*", words[-1]) is not None) and w:
                    words[-1] += " " + w
                else:
                    words.append(w)
            for i, word in enumerate(words):
                parts = re.findall(r"[^-]+-|[^-]+$|-", word) or [word]
                for j, p in enumerate(parts):
                    toks.append((" " if (i and j == 0) else "", p))
            line = ""
            for sep, p in toks:
                trial = line + sep + p if line else p
                if self.width(trial, h, wf) <= maxw or not line:
                    line = trial
                else:
                    out.append(line)
                    line = p
            out.append(line)
        return [ln.replace("\u00a0", " ") for ln in out]


# --------------------------------------------------------------------------
# Примитивы
# --------------------------------------------------------------------------
@dataclass
class Line:
    x1: float
    y1: float
    x2: float
    y2: float
    layer: str = "FRAME"
    w: float = 0.0  # 0 = тонкая


@dataclass
class Poly:
    pts: list
    layer: str = "FRAME"
    w: float = 0.0
    closed: bool = False
    fill: str | None = None  # заливка (только PDF): для аксонометрий — ближние грани закрывают дальние
    edge: bool = True        # False — только заливка, без контура (не попадает в DXF и в проверку)


@dataclass
class Circle:
    x: float
    y: float
    r: float
    layer: str = "EQ"


@dataclass
class Text:
    x: float
    y: float
    s: str
    h: float
    layer: str = "TEXT"
    halign: str = "left"      # left | center | right
    rot: float = 0.0          # градусы
    wf: float = 1.0           # коэффициент сжатия (DXF код 41)
    cell: tuple | None = None  # (x0, y0, x1, y1) — куда обязана влезть надпись
    bbox: tuple = field(default=(0, 0, 0, 0))  # вычисляется


# --------------------------------------------------------------------------
# Лист
# --------------------------------------------------------------------------
class Sheet:
    PAD = 0.8  # внутренний отступ текста в графе, мм

    def __init__(self, album: "Album", fmt: str = "A3", landscape: bool | None = None,
                 title: str = "", kind: str = "drawing", form: int = 3, building: str | None = None):
        """
        kind: 'drawing' (рамка + штамп), 'title' (только рамка и боковые графы), 'text' (A4, штамп ф.3 на первом / ф.6 сокращ. на последующих — здесь ф.3 упрощённо)
        form: 3 или 5 (5 — для спецификации .СО)
        """
        self.album = album
        self.font = album.font
        self.fmt = fmt
        if landscape is None:
            landscape = fmt != "A4"
        w, h = FORMATS[fmt]
        self.W, self.H = (h, w) if landscape else (w, h)
        self.title = title
        self.kind = kind
        self.form = form
        self.building = building
        self.code = None  # переопределить шифр (напр. для .СО)
        self.num = None   # номер листа, ставится альбомом
        self.total = None
        self.lines: list[Line] = []
        self.polys: list[Poly] = []
        self.circles: list[Circle] = []
        self.texts: list[Text] = []
        self.problems: list[str] = []
        # внутренняя рамка
        self.fx0, self.fy0, self.fx1, self.fy1 = 20, 5, self.W - 5, self.H - 5

    # ---- примитивы --------------------------------------------------------
    def line(self, x1, y1, x2, y2, layer="FRAME", w=0.0):
        self.lines.append(Line(x1, y1, x2, y2, layer, w))

    def rect(self, x0, y0, x1, y1, layer="FRAME", w=0.0):
        self.polys.append(Poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], layer, w, True))

    def poly(self, pts, layer="NET", w=0.0, closed=False, fill=None, edge=True):
        """fill — цвет заливки замкнутого контура (только PDF, рисуется в порядке вызова).
        edge=False — только заливка (тонировка граней 3D), контур не рисуется и в DXF не пишется."""
        self.polys.append(Poly(list(pts), layer, w, closed, fill, edge))

    def circle(self, x, y, r, layer="EQ"):
        self.circles.append(Circle(x, y, r, layer))

    def text(self, x, y, s, h=3.5, layer="TEXT", halign="left", valign="baseline",
             rot=0.0, wf=1.0, cell=None, fit=True):
        """valign: baseline | middle (по высоте прописной). cell — граница для проверки и автосжатия."""
        if h not in H_ALLOWED:
            self.problems.append(f"высота {h} не из ряда 2.5/3.5/5/7: «{s}»")
        if valign == "middle":
            # смещаем точку вставки на h/2 вниз в системе текста
            a = math.radians(rot)
            x, y = x + math.sin(a) * h / 2, y - math.cos(a) * h / 2
        if cell is not None and fit and s.strip():
            avail = (cell[2] - cell[0]) if rot % 180 == 0 else (cell[3] - cell[1])
            avail -= 2 * self.PAD
            need = self.font.width(s, h, wf)
            if need > avail > 0:
                wf = round(wf * avail / need - 0.005, 3)
                if wf < 0.5:
                    self.problems.append(f"не влезает даже при сжатии {wf:.2f}: «{s}»")
        t = Text(x, y, s, h, layer, halign, rot, wf, cell)
        t.bbox = self._bbox(t)
        self.texts.append(t)
        return t

    def cell_text(self, cell, s, h=3.5, halign="center", layer="TEXT", wrap=True, pitch=1.6):
        """Текст в графе: перенос по ширине, центрирование по вертикали."""
        x0, y0, x1, y1 = cell
        maxw = (x1 - x0) - 2 * self.PAD
        maxh = (y1 - y0) - 0.6 - 0.3 * h        # с учётом нижних выносных элементов букв
        fits = lambda n, p: h + h * p * (n - 1) <= maxh  # noqa: E731
        explicit = s.split("\n")
        if not wrap:
            lines = explicit
        elif "\n" in s and max(self.font.width(x, h) for x in explicit) <= maxw / 0.75 \
                and fits(len(explicit), max(1.35, pitch if fits(len(explicit), pitch) else 1.35)):
            lines = explicit                      # явная разбивка автора, допустимо сжатие до 0.75
        else:
            lines = None
            for k in (1.0, 1.15, 1.3, 1.5, 1.75, 1.95):  # меньше строк — сильнее сжатие по ширине (≥ 0.5)
                cand = self.font.wrap(s, h, maxw * k)
                if fits(len(cand), 1.35):
                    lines = cand
                    break
            lines = lines or explicit
        while pitch > 1.35 and not fits(len(lines), pitch):
            pitch = round(pitch - 0.05, 2)
        step = h * pitch
        total = h + step * (len(lines) - 1)
        ytop = (y0 + y1) / 2 + (total + 0.3 * h) / 2 - h  # базовая линия первой строки (блок с выносными)
        xs = {"left": x0 + self.PAD, "center": (x0 + x1) / 2, "right": x1 - self.PAD}[halign]
        for i, ln in enumerate(lines):
            self.text(xs, ytop - i * step, ln, h, layer, halign, cell=cell)

    def row_height(self, widths, row, h=2.5, row_h=8.0, min_row_h=None):
        """Высота строки таблицы с учётом переноса (та же, что рисует table())."""
        need = row_h if min_row_h is None else min_row_h
        for c, val in enumerate(row):
            n = len(self.font.wrap(str(val), h, widths[c] - 2 * self.PAD))
            need = max(need, h + h * 1.6 * (n - 1) + 2 * 1.5)
        if need > row_h:
            need = math.ceil(need / (row_h / 2)) * (row_h / 2)
        return need

    def split_rows(self, widths, rows, avail, h=2.5, row_h=8.0, header_h=None):
        """Сколько строк rows помещается по высоте avail (с учётом строки шапки header_h)."""
        used, n = header_h or 0.0, 0
        for row in rows:
            rh = self.row_height(widths, row, h, row_h)
            if used + rh > avail:
                break
            used += rh
            n += 1
        return n

    def image(self, path, x0, y0, x1, y1):
        """Растровое изображение (логотип). Только в PDF: DXF изображений не поддерживает."""
        self.images = getattr(self, "images", [])
        self.images.append((path, x0, y0, x1, y1))

    def table(self, x0, ytop, widths, rows, h=2.5, row_h=8.0, header_rows=1, layer="TABLE",
              halign=None, w_outer=LW_MAIN, min_row_h=None):
        """Таблица с переносом в ячейках. rows — список списков строк. Возвращает y низа.
        Высота строки растёт под перенос (кратно row_h/2)."""
        halign = halign or ["center"] * len(widths)
        xs = [x0]
        for w in widths:
            xs.append(xs[-1] + w)
        y = ytop
        ys = [y]
        for r, row in enumerate(rows):
            need = self.row_height(widths, row, h, row_h, min_row_h)
            y2 = y - need
            for c, val in enumerate(row):
                al = "center" if r < header_rows else halign[c]
                self.cell_text((xs[c], y2, xs[c + 1], y), str(val), h, al, "TEXT")
            y = y2
            ys.append(y)
        # линии
        for i, yy in enumerate(ys):
            thick = i in (0, header_rows) or i == len(ys) - 1
            self.line(xs[0], yy, xs[-1], yy, layer, w_outer if thick else 0)
        for xx in xs:
            self.line(xx, ys[0], xx, ys[-1], layer, w_outer)
        return y

    # ---- геометрия текста --------------------------------------------------
    def _local_extents(self, t: Text):
        if not t.s.strip():
            return 0, 0, 0, 0
        ex0, ey0, ex1, ey1 = self.font.extents(t.s, t.h)
        x0, x1 = ex0 * t.wf, ex1 * t.wf
        dx = {"left": 0, "center": -x1 / 2, "right": -x1}[t.halign]
        return x0 + dx, ey0, x1 + dx, ey1

    def _transform(self, t: Text):
        x0, y0, x1, y1 = self._local_extents(t)
        dx = {"left": 0, "center": -(self.font.width(t.s, t.h, t.wf)) / 2,
              "right": -self.font.width(t.s, t.h, t.wf)}[t.halign]
        return Affine2D().scale(t.wf, 1).translate(dx, 0).rotate_deg(t.rot).translate(t.x, t.y)

    def _bbox(self, t: Text):
        x0, y0, x1, y1 = self._local_extents(t)
        a = math.radians(t.rot)
        ca, sa = math.cos(a), math.sin(a)
        pts = [(t.x + px * ca - py * sa, t.y + px * sa + py * ca)
               for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    # ---- рамка и штампы ----------------------------------------------------
    def draw_frame(self):
        self.rect(self.fx0, self.fy0, self.fx1, self.fy1, "FRAME", LW_MAIN)
        self._side_columns()
        fmt_lbl = f"Формат {self.fmt}"
        self.text(self.fx1 - 90, 1.2, "Копировал", 2.5, halign="center", cell=(self.fx1 - 120, 0, self.fx1 - 60, self.fy0))
        self.text(self.fx1, 1.2, fmt_lbl, 2.5, halign="right", cell=(self.fx1 - 40, 0, self.fx1, self.fy0))
        if self.kind == "title":
            return
        if self.form == 5:
            self._stamp5()
        elif self.form == 6:
            self._stamp6()
        else:
            self._stamp3()

    def _side_columns(self):
        x0, xm, x1 = 8, 13, 20
        y = self.fy0
        for label, hh in (("Инв. № подл.", 25), ("Подп. и дата", 35), ("Взам. инв. №", 25)):
            self.line(x0, y, x0, y + hh, "FRAME", LW_MAIN)
            self.line(xm, y, xm, y + hh, "FRAME", LW_MAIN)
            self.line(x0, y + hh, x1, y + hh, "FRAME", LW_MAIN)
            self.line(x0, y, x1, y, "FRAME", LW_MAIN)
            cell = (x0, y, xm, y + hh)
            self.text((x0 + xm) / 2, y + hh / 2, label, 2.5, rot=90, halign="center",
                      valign="middle", cell=cell)
            y += hh

    def _stamp_left(self, sx, sy, head_y):
        """Левая часть 65 мм: Изм./Кол.уч./Лист/№док./Подп./Дата. head_y — низ шапки."""
        cols = [0, 10, 20, 30, 40, 55, 65]
        top = head_y + 5 + (20 if self.form == 3 else 10)
        # вертикали
        for c in cols[1:-1]:
            if c in (10, 30):  # в строках фамилий графы объединены
                self.line(sx + c, sy + head_y, sx + c, sy + top, "FRAME", LW_MAIN)
            else:
                self.line(sx + c, sy, sx + c, sy + top, "FRAME", LW_MAIN)
        # горизонтали
        yy = 5
        while yy < top:
            thick = yy in (head_y, head_y + 5)
            self.line(sx, sy + yy, sx + 65, sy + yy, "FRAME", LW_MAIN if thick else 0)
            yy += 5
        heads = ["Изм.", "Кол.уч.", "Лист", "№ док.", "Подп.", "Дата"]
        for i, hd in enumerate(heads):
            cell = (sx + cols[i], sy + head_y, sx + cols[i + 1], sy + head_y + 5)
            self.text((cell[0] + cell[2]) / 2, (cell[1] + cell[3]) / 2, hd, 2.5,
                      halign="center", valign="middle", cell=cell)
        names = (["Разраб.", "Пров.", "", "", "Н.контр.", "Утв."] if self.form == 3
                 else ["Разраб.", "Пров.", "", "Н.контр.", "Утв."])
        for i, nm in enumerate(names):
            y1 = head_y - 5 * i
            if nm:
                cell = (sx, sy + y1 - 5, sx + 20, sy + y1)
                self.text(sx + self.PAD, sy + y1 - 2.5, nm, 2.5, valign="middle", cell=cell)
                who = (self.album.people or {}).get(nm)
                if who:  # фамилия — в графе 20–40 (Лист + № док.)
                    cell = (sx + 20, sy + y1 - 5, sx + 40, sy + y1)
                    self.text(sx + 20 + self.PAD, sy + y1 - 2.5, who, 2.5, valign="middle", cell=cell)
                    sign = (getattr(self.album, "signs", None) or {}).get(nm)
                    if sign:  # подпись — в графе «Подп.» 40–55
                        self.sign_image(sign, sx + 47.5, sy + y1 - 2.3, 14.0)
        return top

    def sign_image(self, path, cx, cy, w):
        """Подпись (PNG с прозрачным фоном) шириной w мм с центром (cx, cy). Только в PDF."""
        from PIL import Image as _I
        iw, ih = _I.open(path).size
        h = w * ih / iw
        self.image(path, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)

    def _org_cell(self, sx, sy):
        """Графа организации 135–185 × 0–15: логотип (только PDF) + наименование, h 5."""
        oc = (sx + 135, sy, sx + 185, sy + 15)
        logo = self.album.logo
        if logo:
            self.image(logo, sx + 136.5, sy + 1.5, sx + 148.5, sy + 13.5)
            tc = (sx + 149.5, sy, sx + 185, sy + 15)
            self.text((tc[0] + tc[2]) / 2, sy + 7.5, self.album.org, 5, halign="center", valign="middle", cell=tc)
        else:
            self.text((oc[0] + oc[2]) / 2, sy + 7.5, self.album.org, 5, halign="center", valign="middle", cell=oc)

    def _sheet_code(self):
        return self.code or self.album.code

    def _stamp3(self):
        sx, sy = self.fx1 - 185, self.fy0
        top = self._stamp_left(sx, sy, 30)
        R = sx + 65
        self.rect(sx, sy, sx + 185, sy + top, "FRAME", LW_MAIN)
        L = LW_MAIN
        self.line(R, sy, R, sy + top, "FRAME", L)
        for yy in (30, 45):
            self.line(R, sy + yy, sx + 185, sy + yy, "FRAME", L)
        self.line(R, sy + 15, sx + 185, sy + 15, "FRAME", L)
        self.line(sx + 135, sy, sx + 135, sy + 30, "FRAME", L)
        self.line(sx + 150, sy + 15, sx + 150, sy + 30, "FRAME", L)
        self.line(sx + 165, sy + 15, sx + 165, sy + 30, "FRAME", L)
        self.line(sx + 135, sy + 25, sx + 185, sy + 25, "FRAME", 0)
        # содержимое
        c = (R, sy + 45, sx + 185, sy + 55)
        self.text((c[0] + c[2]) / 2, (c[1] + c[3]) / 2, self._sheet_code(), 5, halign="center", valign="middle", cell=c)
        self.cell_text((R, sy + 30, sx + 185, sy + 45), self.album.obj, 3.5)
        self.cell_text((R, sy + 15, sx + 135, sy + 30), self.building or self.album.building, 3.5)
        self.cell_text((R, sy, sx + 135, sy + 15), self.title, 3.5)
        for x0, x1, hd, val in ((135, 150, "Стадия", self.album.stage), (150, 165, "Лист", str(self.num or "")),
                                (165, 185, "Листов", str(self.total or ""))):
            hc = (sx + x0, sy + 25, sx + x1, sy + 30)
            self.text((hc[0] + hc[2]) / 2, sy + 27.5, hd, 2.5, halign="center", valign="middle", cell=hc)
            vc = (sx + x0, sy + 15, sx + x1, sy + 25)
            if val:
                self.text((vc[0] + vc[2]) / 2, sy + 20, val, 3.5, halign="center", valign="middle", cell=vc)
        self._org_cell(sx, sy)

    def _stamp6(self):
        """Форма 6 (ГОСТ Р 21.101): последующие листы текстовых документов, 185×15."""
        sx, sy = self.fx1 - 185, self.fy0
        L = LW_MAIN
        cols = [0, 10, 20, 30, 40, 55, 65]
        self.rect(sx, sy, sx + 185, sy + 15, "FRAME", L)
        for c in cols[1:]:
            self.line(sx + c, sy, sx + c, sy + 15, "FRAME", L)
        self.line(sx, sy + 5, sx + 65, sy + 5, "FRAME", L)
        self.line(sx, sy + 10, sx + 65, sy + 10, "FRAME", 0)
        for i, hd in enumerate(["Изм.", "Кол.уч.", "Лист", "№ док.", "Подп.", "Дата"]):
            cell = (sx + cols[i], sy, sx + cols[i + 1], sy + 5)
            self.text((cell[0] + cell[2]) / 2, sy + 2.5, hd, 2.5, halign="center", valign="middle", cell=cell)
        self.line(sx + 175, sy, sx + 175, sy + 15, "FRAME", L)
        self.line(sx + 175, sy + 8, sx + 185, sy + 8, "FRAME", L)
        c = (sx + 65, sy, sx + 175, sy + 15)
        self.text((c[0] + c[2]) / 2, sy + 7.5, self._sheet_code(), 5, halign="center", valign="middle", cell=c)
        hc = (sx + 175, sy + 8, sx + 185, sy + 15)
        self.text(sx + 180, sy + 11.5, "Лист", 2.5, halign="center", valign="middle", cell=hc)
        vc = (sx + 175, sy, sx + 185, sy + 8)
        if self.num:
            self.text(sx + 180, sy + 4, str(self.num), 3.5, halign="center", valign="middle", cell=vc)

    def _stamp5(self):
        sx, sy = self.fx1 - 185, self.fy0
        top = self._stamp_left(sx, sy, 25)
        R = sx + 65
        L = LW_MAIN
        self.rect(sx, sy, sx + 185, sy + top, "FRAME", L)
        self.line(R, sy, R, sy + top, "FRAME", L)
        self.line(R, sy + 25, sx + 185, sy + 25, "FRAME", L)
        self.line(sx + 135, sy, sx + 135, sy + 25, "FRAME", L)
        self.line(sx + 135, sy + 15, sx + 185, sy + 15, "FRAME", L)
        self.line(sx + 150, sy + 15, sx + 150, sy + 25, "FRAME", L)
        self.line(sx + 165, sy + 15, sx + 165, sy + 25, "FRAME", L)
        self.line(sx + 135, sy + 20, sx + 185, sy + 20, "FRAME", 0)
        c = (R, sy + 25, sx + 185, sy + 40)
        self.text((c[0] + c[2]) / 2, sy + 32.5, self._sheet_code(), 5, halign="center", valign="middle", cell=c)
        self.cell_text((R, sy, sx + 135, sy + 25), self.title, 3.5)
        for x0, x1, hd, val in ((135, 150, "Стадия", self.album.stage), (150, 165, "Лист", str(self.num or "")),
                                (165, 185, "Листов", str(self.total or ""))):
            hc = (sx + x0, sy + 20, sx + x1, sy + 25)
            self.text((hc[0] + hc[2]) / 2, sy + 22.5, hd, 2.5, halign="center", valign="middle", cell=hc)
            vc = (sx + x0, sy + 15, sx + x1, sy + 20)
            if val:
                self.text((vc[0] + vc[2]) / 2, sy + 17.5, val, 2.5, halign="center", valign="middle", cell=vc)
        self._org_cell(sx, sy)

    # ---- проверка ----------------------------------------------------------
    def segments(self):
        for l in self.lines:
            yield (l.x1, l.y1, l.x2, l.y2)
        for p in self.polys:
            if not p.edge:
                continue
            pts = p.pts + ([p.pts[0]] if p.closed else [])
            for a, b in zip(pts, pts[1:]):
                yield (a[0], a[1], b[0], b[1])

    # ---- перескоки (мостики) на пересечениях линий связи -------------------
    def apply_hops(self, r: float = 1.2, layers: set | None = None, segs_n: int = 10):
        """Непересекающиеся линии связи на истинном пересечении рисуются
        полукруглым перескоком (мостиком), а не крест-накрест (ГОСТ 2.721).
        Обрабатываются только сигнальные слои (WIRE_LAYERS). «Перепрыгивает»
        более горизонтальная линия. Узлы-соединения не трогаются: точки, где
        отрезки лишь касаются концами (T/Г-узлы), и точки с кружком-соединителем."""
        lay = layers or WIRE_LAYERS
        eps = 1e-6
        raw, srcs, gid = [], [], 0
        for l in self.lines:
            if l.layer in lay:
                raw.append([l.x1, l.y1, l.x2, l.y2, l.w, l.layer, gid]); gid += 1
                srcs.append(("line", l))
        for p in self.polys:
            if p.layer in lay and p.edge and not p.closed and not p.fill:
                for a, b in zip(p.pts, p.pts[1:]):
                    raw.append([a[0], a[1], b[0], b[1], p.w, p.layer, gid])
                gid += 1
                srcs.append(("poly", p))
        if len(raw) < 2:
            return
        dots = [(c.x, c.y, c.r) for c in self.circles]

        def near_dot(px, py):
            return any((px - dx) ** 2 + (py - dy) ** 2 <= (dr + r) ** 2 for dx, dy, dr in dots)

        hops = {i: [] for i in range(len(raw))}
        m = 0.02  # отступ от концов (доля длины): T/Г-узлы не считаем пересечением
        for i in range(len(raw)):
            ax1, ay1, ax2, ay2 = raw[i][:4]
            adx, ady = ax2 - ax1, ay2 - ay1
            la = math.hypot(adx, ady)
            for j in range(i + 1, len(raw)):
                if raw[i][6] == raw[j][6]:
                    continue
                bx1, by1, bx2, by2 = raw[j][:4]
                bdx, bdy = bx2 - bx1, by2 - by1
                den = adx * bdy - ady * bdx
                if abs(den) < eps:
                    continue
                t = ((bx1 - ax1) * bdy - (by1 - ay1) * bdx) / den
                u = ((bx1 - ax1) * ady - (by1 - ay1) * adx) / den
                if not (m < t < 1 - m and m < u < 1 - m):
                    continue
                px, py = ax1 + adx * t, ay1 + ady * t
                if near_dot(px, py):
                    continue
                lb = math.hypot(bdx, bdy)
                if la < 3 * r or lb < 3 * r:
                    continue
                sa, sb = abs(ady) / la, abs(bdy) / lb  # 0 = горизонталь
                if sa < sb - 1e-9 or (abs(sa - sb) <= 1e-9 and raw[i][6] < raw[j][6]):
                    hops[i].append(t * la)
                else:
                    hops[j].append(u * lb)
        if not any(hops.values()):
            return
        for kind, obj in srcs:
            (self.lines if kind == "line" else self.polys).remove(obj)
        for i, seg in enumerate(raw):
            x1, y1, x2, y2, w, layer, _ = seg
            L = math.hypot(x2 - x1, y2 - y1)
            ux, uy = (x2 - x1) / L, (y2 - y1) / L
            ds, prev = [], -1e9
            for d in sorted(h for h in hops[i] if r < h < L - r):
                if d - prev > 2 * r:
                    ds.append(d); prev = d
            if not ds:
                self.line(x1, y1, x2, y2, layer, w)
                continue
            nx, ny = -uy, ux
            if ny < 0:
                nx, ny = -nx, -ny
            cur = 0.0
            for d in ds:
                self.line(x1 + ux * cur, y1 + uy * cur,
                          x1 + ux * (d - r), y1 + uy * (d - r), layer, w)
                cx, cy = x1 + ux * d, y1 + uy * d
                arc = []
                for k in range(segs_n + 1):
                    phi = math.pi * k / segs_n
                    cph, sph = math.cos(phi), math.sin(phi)
                    arc.append((cx + r * (-ux * cph + nx * sph),
                                cy + r * (-uy * cph + ny * sph)))
                self.poly(arc, layer, w)
                cur = d + r
            self.line(x1 + ux * cur, y1 + uy * cur, x2, y2, layer, w)

    def check(self) -> list[str]:
        probs = list(self.problems)
        eps = 0.15
        segs = list(self.segments())
        frame = (self.fx0, self.fy0, self.fx1, self.fy1)
        for t in self.texts:
            if not t.s.strip():
                continue
            bx0, by0, bx1, by1 = t.bbox
            region = t.cell or frame
            tol = 0.05
            if bx0 < region[0] - tol or by0 < region[1] - tol or bx1 > region[2] + tol or by1 > region[3] + tol:
                probs.append(f"выход за {'графу' if t.cell else 'рамку'}: «{t.s}»")
            r = (bx0 + eps, by0 + eps, bx1 - eps, by1 - eps)
            if r[0] >= r[2] or r[1] >= r[3]:
                continue
            for s in segs:
                if _seg_hits_rect(s, r):
                    probs.append(f"пересечение с линией: «{t.s}»")
                    break
        # графика (кроме рамки и боковых граф) не должна выходить за рамку
        for l in [*self.lines, *self.polys]:
            if l.layer == "FRAME":
                continue
            pts = [(l.x1, l.y1), (l.x2, l.y2)] if isinstance(l, Line) else l.pts
            if any(x < frame[0] - 0.05 or x > frame[2] + 0.05 or y < frame[1] - 0.05 or y > frame[3] + 0.05
                   for x, y in pts):
                probs.append(f"линия слоя {l.layer} выходит за рамку")
                break
        ts = [t for t in self.texts if t.s.strip()]
        ts.sort(key=lambda t: t.bbox[0])
        for i, a in enumerate(ts):
            for b in ts[i + 1:]:
                if b.bbox[0] >= a.bbox[2] - eps:
                    break
                if (a.bbox[0] < b.bbox[2] - eps and b.bbox[0] < a.bbox[2] - eps and
                        a.bbox[1] < b.bbox[3] - eps and b.bbox[1] < a.bbox[3] - eps):
                    probs.append(f"наложение: «{a.s}» / «{b.s}»")
        return probs


def _seg_hits_rect(s, r):
    """Пересекает ли отрезок прямоугольник (Liang–Barsky)."""
    x1, y1, x2, y2 = s
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - r[0]), (dx, r[2] - x1), (-dy, y1 - r[1]), (dy, r[3] - y1)):
        if p == 0:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                if t > t1:
                    return False
                t0 = max(t0, t)
            else:
                if t < t0:
                    return False
                t1 = min(t1, t)
    return t0 <= t1


# --------------------------------------------------------------------------
# Альбом (комплект)
# --------------------------------------------------------------------------
class Album:
    def __init__(self, code: str, obj: str, building: str = "", org: str = "IT-эксперт",
                 stage: str = "Р", font: str | None = None, people: dict | None = None,
                 logo: str | None = None, signs: dict | None = None):
        """people: {"Разраб.": "Иванов И.И.", "Утв.": ...} — фамилии в штампе; logo — PNG в графе организации;
        signs: {"Разраб.": "подпись.png"} — PNG подписи (прозрачный фон) в графу «Подп.», только в PDF."""
        self.code, self.obj, self.building, self.org, self.stage = code, obj, building, org, stage
        self.people, self.logo, self.signs = people or {}, logo, signs or {}
        self.font = Font(font)
        self.sheets: list[Sheet] = []

    def add_sheet(self, fmt="A3", title="", kind="drawing", landscape=None, form=3,
                  numbered=True, building=None) -> Sheet:
        s = Sheet(self, fmt, landscape, title, kind, form, building)
        s.numbered = numbered and kind != "title"
        self.sheets.append(s)
        return s

    # ---- нумерация --------------------------------------------------------
    def number(self):
        main = [s for s in self.sheets if s.numbered and s.code is None]
        for i, s in enumerate(main, 1):
            s.num = i
            s.total = len(main) if i == 1 else None
        for s in self.sheets:  # отдельные документы (.СО) — свои 1/1
            if s.code is not None:
                same = [x for x in self.sheets if x.code == s.code]
                s.num = same.index(s) + 1
                s.total = len(same) if s.num == 1 else None

    def sheet_list(self):
        """[(номер, наименование)] для ведомости рабочих чертежей."""
        self.number()
        return [(s.num, s.title) for s in self.sheets if s.numbered and s.code is None]

    # ---- сборка -----------------------------------------------------------
    def build(self, base: str, previews: bool = True, dpi: int = 110) -> list[str]:
        """Рисует рамки, проверяет, пишет base.pdf, base.dxf, превью. Возвращает список проблем."""
        os.makedirs(os.path.dirname(os.path.abspath(base)), exist_ok=True)
        self.number()
        for s in self.sheets:
            if not getattr(s, "_framed", False):
                s.draw_frame()
                s._framed = True
            if getattr(s, "hops", True) and not getattr(s, "_hopped", False):
                s.apply_hops()
                s._hopped = True
        problems = []
        for i, s in enumerate(self.sheets, 1):
            for p in s.check():
                problems.append(f"лист {i} ({s.title or s.kind}): {p}")
        self.write_pdf(base + ".pdf")
        self.write_dxf(base + ".dxf")
        if previews:
            d = base + "_превью"
            os.makedirs(d, exist_ok=True)
            for old in glob.glob(os.path.join(d, "лист_*.png")):  # убрать превью прежней сборки
                os.remove(old)
            for i, s in enumerate(self.sheets, 1):
                fig = self._render(s)
                fig.savefig(os.path.join(d, f"лист_{i:02d}.png"), dpi=dpi)
                plt.close(fig)
        if not self.font.is_gost:
            problems.append("ШРИФТ: ISOCPEUR.TTF не найден — PDF черновой (DXF в порядке)")
        return problems

    # ---- PDF --------------------------------------------------------------
    def _render(self, s: Sheet):
        fig = plt.figure(figsize=(s.W / 25.4, s.H / 25.4))
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0, s.W)
        ax.set_ylim(0, s.H)
        ax.set_aspect("equal")
        ax.axis("off")
        pt = 72 / 25.4

        def col(layer):
            return ACI_RGB.get(LAYERS.get(layer, 7), "#000000")

        for l in s.lines:
            ax.plot([l.x1, l.x2], [l.y1, l.y2], color=col(l.layer),
                    lw=(l.w or LW_THIN_PDF) * pt, solid_capstyle="projecting" if l.w else "butt")
        for p in s.polys:
            pts = p.pts + ([p.pts[0]] if p.closed else [])
            if p.fill:
                ax.fill([q[0] for q in p.pts], [q[1] for q in p.pts], facecolor=p.fill, edgecolor="none", lw=0)
            if not p.edge:
                continue
            ax.plot([q[0] for q in pts], [q[1] for q in pts], color=col(p.layer),
                    lw=(p.w or LW_THIN_PDF) * pt, solid_joinstyle="miter")
        for c in s.circles:
            ax.add_artist(plt.Circle((c.x, c.y), c.r, fill=False, color=col(c.layer), lw=LW_THIN_PDF * pt))
        for (ipath, x0, y0, x1, y1) in getattr(s, "images", []):
            ax.imshow(plt.imread(ipath), extent=(x0, x1, y0, y1), interpolation="lanczos", zorder=0)
        ax.set_xlim(0, s.W)
        ax.set_ylim(0, s.H)
        for t in s.texts:
            if not t.s.strip():
                continue
            path = s.font.outline(t.s, t.h)
            tr = s._transform(t)
            ax.add_artist(PathPatch(tr.transform_path(path), facecolor=col(t.layer), edgecolor="none", lw=0))
        return fig

    def write_pdf(self, path):
        with PdfPages(path) as pdf:
            for s in self.sheets:
                fig = self._render(s)
                pdf.savefig(fig)
                plt.close(fig)

    # ---- DXF (R2010, каждый лист — своя вкладка-лист пространства листа) --
    def write_dxf(self, path, gap: float = 60.0):
        """Каждый лист альбома — отдельный лист (Layout) AutoCAD в масштабе 1:1 мм,
        имя вкладки «NN Наименование». Пространство модели пустое. gap не используется
        (оставлен для совместимости вызовов)."""
        import re
        import ezdxf
        from ezdxf.enums import TextEntityAlignment
        doc = ezdxf.new("R2010", setup=False)
        doc.header["$INSUNITS"] = 4          # мм
        doc.header["$MEASUREMENT"] = 1
        doc.header["$LUNITS"] = 2
        st = doc.styles.get("Standard")
        st.dxf.font = "isocpeur.ttf"; st.dxf.width = 1.0
        used = {e.layer for sh in self.sheets for e in (*sh.lines, *sh.polys, *sh.circles, *sh.texts)}
        for ln in sorted(used - {"0"}):
            doc.layers.add(ln, color=LAYERS.get(ln, 7))
        HA = {"left": TextEntityAlignment.LEFT, "center": TextEntityAlignment.CENTER,
              "right": TextEntityAlignment.RIGHT}
        self.number()
        names, first = set(), None
        for i, sh in enumerate(self.sheets, 1):
            num = sh.num
            base = re.sub(r'[<>/\\":;?*|=`,]', " ", (f"{sh.code.split('.')[-1]} " if sh.code else "") + (f"{num:02d} " if isinstance(num, int) else "") + (sh.title or sh.kind))
            base = re.sub(r"\s+", " ", base).strip()[:200]
            name, k = base, 2
            while name.lower() in names:
                name = f"{base} ({k})"; k += 1
            names.add(name.lower())
            lay = doc.layouts.new(name)
            lay.page_setup(size=(sh.W, sh.H), margins=(0, 0, 0, 0), units="mm", offset=(0, 0), rotation=0, scale=16)  # 16 = станд. масштаб 1:1 (int 1 = 1/128"=1'!)
            _fix_layout_view(lay, sh.W, sh.H)
            first = first or lay
            for l in sh.lines:
                if l.w:
                    lay.add_lwpolyline([(l.x1, l.y1), (l.x2, l.y2)], dxfattribs={"layer": l.layer, "const_width": float(l.w)})
                else:
                    lay.add_line((l.x1, l.y1), (l.x2, l.y2), dxfattribs={"layer": l.layer})
            for pl in sh.polys:
                if not pl.edge:
                    continue
                att = {"layer": pl.layer}
                if pl.w:
                    att["const_width"] = float(pl.w)
                lay.add_lwpolyline([(x, y) for x, y in pl.pts], close=pl.closed, dxfattribs=att)
            for c in sh.circles:
                lay.add_circle((c.x, c.y), c.r, dxfattribs={"layer": c.layer})
            for t in sh.texts:
                if not t.s.strip():
                    continue
                att = {"layer": t.layer, "height": float(t.h), "style": "Standard"}
                if t.rot:
                    att["rotation"] = float(t.rot)
                if t.wf != 1.0:
                    att["width"] = float(t.wf)
                lay.add_text(t.s, dxfattribs=att).set_placement((t.x, t.y), align=HA[t.halign])
        if "Layout1" in doc.layouts and len(doc.layouts) > 2:
            doc.layouts.delete("Layout1")
        if first is not None:
            doc.layouts.set_active_layout(first.name)
        doc.saveas(path)


def _fix_layout_view(lay, W, H):
    """page_setup ezdxf ставит главный видовой экран в неверных единицах (центр ~160 м),
    из-за чего в AutoCAD вкладка выглядит пустой. Ставим вид точно на лист W×H мм, масштаб печати 1:1."""
    m = 1.05
    for e in lay:
        if e.dxftype() == "VIEWPORT" and e.dxf.get("id") == 1:
            e.dxf.center = (W / 2, H / 2, 0)
            e.dxf.width, e.dxf.height = W * m, H * m
            e.dxf.view_center_point = (W / 2, H / 2, 0)
            e.dxf.view_height = H * m
    dl = lay.dxf_layout.dxf
    dl.limmin, dl.limmax = (0, 0), (W, H)
    dl.extmin, dl.extmax = (0, 0, 0), (W, H, 0)
    dl.insert_base = (0, 0, 0)


def _dxf_poly(g, pts, layer, w, closed):
    g(0, "POLYLINE"); g(8, layer); g(66, 1); g(10, 0.0); g(20, 0.0); g(30, 0.0)
    g(70, 1 if closed else 0)
    if w:
        g(40, float(w)); g(41, float(w))
    for x, y in pts:
        g(0, "VERTEX"); g(8, layer); g(10, float(x)); g(20, float(y)); g(30, 0.0)
    g(0, "SEQEND"); g(8, layer)


def _dxf_str(s: str) -> str:
    return "".join(ch if 32 <= ord(ch) < 127 else f"\\U+{ord(ch):04X}" for ch in s)


if __name__ == "__main__":
    f = Font()
    print("Шрифт:", f.path, "(ГОСТ)" if f.is_gost else "(ЧЕРНОВИК — ISOCPEUR не найден)")
    print("Python", sys.version.split()[0], "| matplotlib", matplotlib.__version__)
