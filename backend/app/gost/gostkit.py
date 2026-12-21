"""
gostkit — единое оформление комплекта поверх gostlib (одинаково для всех объектов).

Что делает:
  * реквизиты организаций (ORGS) и подписантов (PEOPLE);
  * титульный лист с логотипом (если у организации он есть) и фамилиями;
  * «Общие данные»: лист 1 — ведомость рабочих чертежей, далее ведомость ссылочных
    и прилагаемых документов + общие указания с переносом на нужное число листов;
  * таблицы на A4 с переносом «(начало)/(продолжение)/(окончание)», «Продолжение таблицы N»;
  * спецификация <ШИФР>.СО по ГОСТ 21.110 (ф.5);
  * мелкие помощники для схем: abzac/notes/legend/box/label.

Порядок в генераторе объекта:
    kit = Kit(code, obj, building, org="POST", city="г. Ессентуки", year="2026")
    kit.title()
    kit.general(GENERAL, REFS)          # резервирует листы «Общих данных»
    ... листы схем: s = kit.sheet("A3", "Схема ...") ...
    kit.tables("Кабельный журнал", [blocks])
    kit.spec(rows)
    kit.build(out_dir)                  # заполнит ведомость, соберёт PDF+DXF, вернёт проблемы
"""
from __future__ import annotations

import re
import os

from .gostlib import Album, LW_MAIN
TITLE_ROLES = (("Разработал", "Разраб."), ("Утвердил", "Утв."))

H35 = 3.5
STEP = 1.6
SPEC_W = [10, 55, 27, 12, 22, 10, 10, 12, 27]
SPEC_HEAD = ["Поз.", "Наименование и техническая характеристика", "Тип, марка, обозначение", "Код продукции",
             "Завод-изготовитель", "Ед. изм.", "Кол.", "Масса ед., кг", "Примечание"]
SPEC_AL = ["center", "left", "left", "center", "left", "center", "center", "center", "left"]

REF_SPDS = [
    ["ГОСТ Р 21.101-2020", "СПДС. Основные требования к проектной и рабочей документации", ""],
    ["ГОСТ 21.110-2013", "СПДС. Спецификация оборудования, изделий и материалов", ""],
    ["ГОСТ 2.702-2011", "ЕСКД. Правила выполнения электрических схем", ""],
    ["ГОСТ 2.710-81", "ЕСКД. Обозначения буквенно-цифровые в электрических схемах", ""],
]


# ------------------------------------------------------------------ помощники для схем
def abzac(s, x, ytop, w, text, h=H35, layer="TEXT"):
    """Абзац по реальной ширине шрифта; возвращает y следующей строки."""
    y = ytop
    for ln in s.font.wrap(text, h, w):
        s.text(x, y, ln, h, layer=layer, cell=(x - 0.8, y - h * 0.6, x + w + 0.8, y + h * 1.3))
        y -= h * STEP
    return y


def notes(s, x, ytop, w, items, h=3.5, title="Примечания"):
    """Заголовок h5 + нумерованные пункты. Возвращает y под блоком."""
    s.text(x, ytop, title, 5, cell=(x - 0.8, ytop - 2, x + w, ytop + 6.5))
    y = ytop - 7
    for i, it in enumerate(items, 1):
        y = abzac(s, x, y, w, f"{i}. {it}", h) - 0.8
    return y


def legend(s, x, ytop, items, w=110, title="Условные обозначения"):
    """items: [(слой, толщина, подпись)] либо [("box", слой, подпись)]."""
    s.text(x, ytop, title, 5, cell=(x - 0.8, ytop - 2, x + w, ytop + 6.5))
    y = ytop - 8
    for it in items:
        if it[0] == "box":
            _, layer, txt = it
            s.rect(x, y - 1.5, x + 14, y + 3.5, layer, LW_MAIN)
        else:
            layer, lw, txt = it
            s.line(x, y + 1, x + 14, y + 1, layer, lw)
        abzac(s, x + 18, y, w - 18, txt, 2.5)
        y -= 6.5
    return y


def box(s, x0, y0, x1, y1, txt, layer="EQ", h=2.5, w=LW_MAIN, tlayer="TEXT"):
    s.rect(x0, y0, x1, y1, layer, w)
    if txt:
        s.cell_text((x0, y0, x1, y1), txt, h, layer=tlayer)


def label(s, x, y, txt, h=2.5, halign="left", layer="TEXT", valign="baseline", rot=0.0):
    return s.text(x, y, txt, h, layer=layer, halign=halign, valign=valign, rot=rot)


def rng(nums):
    """[1,2,3,5] -> '1–3, 5'."""
    nums = sorted(nums)
    out, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(f"{nums[i]}–{nums[j]}" if j > i else str(nums[i]))
        i = j + 1
    return ", ".join(out)


# ------------------------------------------------------------------ комплект
class Kit:
    def __init__(self, code, obj, building, org="", logo=None, city="", year="", people=None, signs=None,
                 font=None):
        """org — наименование организации (графа штампа, титул); logo — PNG или None;
        people — {"Разраб.": "Иванов И.И.", "Утв.": ...}; font — путь к ISOCPEUR.TTF."""
        self.code, self.obj, self.building, self.city, self.year = code, obj, building, city, year
        self.people = dict(people or {})
        self.alb = Album(code=code, obj=obj, building=building, org=org, people=self.people,
                         logo=logo, signs=signs, font=font)
        self.org, self.logo = org, logo
        self.font = self.alb.font
        self._od = None

    # ---- листы
    def sheet(self, fmt, title, **kw):
        if fmt == "A4":
            kw.setdefault("landscape", False)
        return self.alb.add_sheet(fmt, title=title, **kw)

    # ---- титульный лист
    def title(self, doc_kind="Рабочая документация"):
        t = self.alb.add_sheet("A4", kind="title", title="Титульный лист")
        x0, x1 = t.fx0 + 10, t.fx1 - 10
        cx = (t.fx0 + t.fx1) / 2
        if self.logo:
            t.image(self.logo, cx - 14, 250, cx + 14, 278)
            t.cell_text((x0, 230, x1, 246), self.org, 7)
        else:
            t.cell_text((x0, 238, x1, 262), self.org, 7)
        t.cell_text((x0, 172, x1, 218), self.obj, 5)
        t.cell_text((x0, 150, x1, 168), self.building, 5)
        if doc_kind and doc_kind not in self.building:  # не дублировать вид документации
            t.cell_text((x0, 132, x1, 146), doc_kind, 5)
        t.text(cx, 116, self.code, 7, halign="center", cell=(x0, 110, x1, 128))
        for i, (role, key) in enumerate(TITLE_ROLES):
            y = 82 - i * 26
            t.text(t.fx0 + 12, y, role, 3.5, cell=(t.fx0 + 10, y - 2, t.fx0 + 55, y + 6))
            for xa, lbl in ((t.fx0 + 60, "подпись"), (t.fx0 + 115, "Ф.И.О.")):
                t.line(xa, y - 1, xa + 50, y - 1, "TEXT")
                t.text(xa + 25, y - 5.5, lbl, 2.5, halign="center", cell=(xa, y - 8, xa + 50, y - 2))
            name = self.people.get(key, "")
            if self.alb.signs.get(key):
                t.sign_image(self.alb.signs[key], t.fx0 + 85, y + 3, 30)
            if name:
                t.text(t.fx0 + 140, y + 0.5, name, 3.5, halign="center", cell=(t.fx0 + 115, y - 0.6, t.fx0 + 165, y + 6))
            t.text(t.fx0 + 60, y - 13, "«___» __________ 20__ г.", 3.5, cell=(t.fx0 + 55, y - 16, x1, y - 9))
        t.text(cx, 15, f"{self.city}  {self.year}".strip(), 3.5, halign="center", cell=(x0, 10, x1, 22))
        return t

    # ---- общие данные
    def general(self, items, refs, attached=None):
        """items: [("h", заголовок) | ("p", абзац)]; refs — строки ссылочных документов.
        attached — прилагаемые (по умолчанию <ШИФР>.СО)."""
        attached = attached if attached is not None else [[self.code + ".СО",
                                                           "Спецификация оборудования, изделий и материалов", ""]]
        self.refs = ([["", "Ссылочные документы", ""]] + refs + [["", "Прилагаемые документы", ""]] + attached)
        TW = 177
        # блоки: заголовок держится со следующим абзацем, абзац не разрывается между листами
        units = [[("Общие указания", 5.0, 0, "title")]]
        pend = []
        for kind, txt in items:
            if kind == "h":
                pend.append((txt, H35, 3, "h"))
            else:
                lines = [(ln, H35, 1 if i == 0 else 0, "p") for i, ln in enumerate(self.font.wrap(txt, H35, TW))]
                units.append(pend + lines)
                pend = []
        units.append(pend + [("Главный инженер проекта", H35, 8, "sign")])
        probe = self.alb.add_sheet("A4", landscape=False)
        self.alb.sheets.remove(probe)
        self.REFS_W = [52, 108, 25]
        refs_h = 12 + sum(probe.row_height(self.REFS_W, r, 3.5, 8)
                          for r in [["Обозначение", "Наименование", "Примечание"]] + self.refs)
        avail = (292 - 8) - (5 + 55 + 6)
        pages, used, cur = [], refs_h + 8, []
        for unit in units:
            uneed = sum(it[1] * STEP + it[2] for it in unit)
            if cur and used + uneed > avail and uneed <= avail:
                pages.append(cur)
                cur, used = [], 0.0
            for it in unit:
                need = it[1] * STEP + it[2]
                if used + need > avail:
                    pages.append(cur)
                    cur, used = [], 0.0
                cur.append(it)
                used += need
        pages.append(cur)
        n = 1 + len(pages)
        od = [self.sheet("A4", "Общие данные (начало)")]
        for j in range(len(pages)):
            last = j == len(pages) - 1
            od.append(self.sheet("A4", "Общие данные " + ("(окончание)" if last else "(продолжение)")))
        self._od = (od, pages)
        return od

    def _fill_general(self):
        od, pages = self._od
        s = od[0]
        y = s.fy1 - 8
        s.text((s.fx0 + s.fx1) / 2, y, "Ведомость рабочих чертежей основного комплекта", 3.5, halign="center",
               cell=(s.fx0, y - 3, s.fx1, y + 6))
        fmt = {sh.num: ("А3" if sh.fmt == "A3" else "А4") for sh in self.alb.sheets if sh.numbered and sh.code is None}
        rows = [["Лист", "Наименование", "Примечание"]] + [[str(n), tl, fmt.get(int(str(n).split("–")[0]), "")]
                                                          for n, tl in self.alb.sheet_list()]
        s.table(s.fx0, y - 4, [15, 140, 30], rows, h=3.5, row_h=8, halign=["center", "left", "center"])
        for j, (sh, items) in enumerate(zip(od[1:], pages)):
            y = sh.fy1 - 8
            if j == 0:
                sh.text((sh.fx0 + sh.fx1) / 2, y, "Ведомость ссылочных и прилагаемых документов", 3.5,
                        halign="center", cell=(sh.fx0, y - 3, sh.fx1, y + 6))
                y = sh.table(sh.fx0, y - 4, self.REFS_W, [["Обозначение", "Наименование", "Примечание"]] + self.refs,
                             h=3.5, row_h=8, halign=["left", "left", "left"]) - 10
            for txt, h, gap, kind in items:
                y -= gap
                x = sh.fx0 + 4
                if kind == "title":
                    sh.text((sh.fx0 + sh.fx1) / 2, y, txt, h, halign="center", cell=(sh.fx0, y - 3, sh.fx1, y + 7))
                else:
                    sh.text(x, y, txt, h, cell=(sh.fx0, y - h * 0.6, sh.fx1, y + h * 1.3))
                if kind == "sign":
                    sh.line(x + 70, y - 1, x + 110, y - 1, "TEXT")
                    sh.text(x + 90, y - 5.5, "подпись", 2.5, halign="center", cell=(x + 70, y - 8, x + 110, y - 2))
                    who = self.people.get("Разраб.", "")
                    if self.alb.signs.get("Разраб."):
                        sh.sign_image(self.alb.signs["Разраб."], x + 90, y + 2, 26)
                    if who:
                        sh.text(x + 115, y, who, h, cell=(x + 112, y - 2, sh.fx1, y + 6))
                y -= h * STEP

    # ---- таблицы на A4 с переносом
    def tables(self, base_title, blocks, footnotes=(), row_h=8, h=2.5, keep=False, per_sheet=True):
        """blocks: [(«Таблица N. Заголовок», ширины, шапка, строки[, выравнивание])].
        per_sheet=True (по умолчанию) — «таблица — лист»: каждая таблица начинается с нового листа,
        две таблицы на одном листе не размещаются; наименование листа — по своей таблице.
        keep=True — таблицу, которая целиком помещается на чистый лист, не разрывать: переносить на новый лист."""
        sheets, st = [], {"s": None, "y": 0}
        groups = []  # [(наименование, [листы])] — для per_sheet
        bottom = 5 + 55 + 4

        def new():
            st["s"] = self.sheet("A4", base_title)
            sheets.append(st["s"])
            if groups and groups[-1]:
                groups[-1][1].append(st["s"])
            st["y"] = st["s"].fy1 - 6
        new()
        for bi, blk in enumerate(blocks):
            title, widths, head, rows = blk[:4]
            if per_sheet:
                if bi:
                    groups.append(None)  # новый лист не относится к предыдущей таблице
                    new()
                    groups.pop()
                name = base_title if len(blocks) == 1 else \
                    re.sub(r"^\s*Таблица\s+\d+(?:\.\d+)*\.?\s*", "", title) or base_title
                groups.append((name, [st["s"]]))
                st["s"].title = name
            hal = blk[4] if len(blk) > 4 else ["center"] + ["left"] * (len(widths) - 1)
            rest, first = list(rows), True
            while rest:
                s = st["s"]
                hh = s.row_height(widths, head, h, row_h)
                n = s.split_rows(widths, rest, st["y"] - 8 - bottom, h, row_h, hh)
                if keep and first and n < len(rest) and st["y"] < s.fy1 - 6.5:
                    if s.split_rows(widths, rest, s.fy1 - 6 - 8 - bottom, h, row_h, hh) == len(rest):
                        new()
                        continue
                if n == 0:
                    new()
                    continue
                mnum = re.match(r"\s*Таблица\s+(\d+(?:\.\d+)*)", title)
                num = mnum.group(1) if mnum else title.split(".")[0].split()[-1]
                ttl = title if first else f"Продолжение таблицы {num}"
                s.text(s.fx0 + 2, st["y"] - 4, ttl, 3.5, cell=(s.fx0, st["y"] - 6, s.fx1, st["y"] + 1))
                st["y"] = s.table(s.fx0, st["y"] - 7, widths, [head] + rest[:n], h=h, row_h=row_h, halign=hal) - 6
                rest, first = rest[n:], False
                if rest:
                    new()
        for fn in footnotes:
            if st["y"] - 10 < bottom:
                new()
            st["y"] = abzac(st["s"], st["s"].fx0 + 2, st["y"] - 2, 181, fn, 2.5) - 1
        for name, grp in (groups if per_sheet else [(base_title, sheets)]):
            for j, sh in enumerate(grp):
                part = "начало" if j == 0 else "окончание" if j == len(grp) - 1 else "продолжение"
                sh.title = f"{name} ({part})" if len(grp) > 1 else name
        return sheets

    # ---- спецификация .СО
    def spec(self, rows, footer="«—» — модель уточнить по месту; длины кабелей — по месту."):
        rest = list(rows)
        out = []
        while rest:
            so = self.alb.add_sheet("A4", title="Спецификация оборудования, изделий и материалов", form=5,
                                    landscape=False)
            so.code = self.code + ".СО"
            out.append(so)
            hh = so.row_height(SPEC_W, SPEC_HEAD, 2.5, 8)
            n = so.split_rows(SPEC_W, rest, so.fy1 - (so.fy0 + 40 + 12), 2.5, 8, hh)
            # заголовок раздела не оставлять последней строкой листа (висячая строка)
            while 1 < n < len(rest) and not rest[n - 1][0] and not any(rest[n - 1][2:]):
                n -= 1
            y = so.table(so.fx0, so.fy1, SPEC_W, [SPEC_HEAD] + rest[:n], h=2.5, row_h=8, halign=SPEC_AL)
            rest = rest[n:]
            if not rest and footer:
                abzac(so, so.fx0 + 2, y - 5, 181, footer, 2.5)
        return out

    # ---- сборка
    def build(self, base, previews=False):
        """base — путь без расширения; пишет base.pdf и base.dxf, возвращает список проблем проверки."""
        self.alb.number()
        if self._od:
            self._fill_general()
        return self.alb.build(base, previews=previews)


# ------------------------------------------------------------------ типовые листы
U_MM = 44.45 / 4      # 1U в масштабе 1:4
RACK_W = 482.6 / 4    # 19" в масштабе 1:4


def cabinet_sheet(s, n_units, items, rack_name, notes_list, side=None, x0=40, ytop=272, scale=4):
    """Фасад шкафа (М 1:scale, по умолчанию 1:4) + таблица размещения.
    items: [(u_низ, u_верх, поз., наименование, слой)], юниты считаются снизу.
    side: необязательная функция side(s, x, ytop) — что рисовать справа под таблицей."""
    U_MM, RACK_W = 44.45 / scale, 482.6 / scale        # высокие шкафы (> 24U) — М 1:5 / 1:6
    s.text(25, ytop + 7, f"Вид спереди (дверь условно не показана)   М 1:{scale}", 5,
           cell=(24, ytop + 4, 215, ytop + 13))
    hgt = n_units * U_MM
    yb = ytop - 8 - hgt
    # корпус шкафа и направляющие
    s.rect(x0 - 10, yb - 8, x0 + RACK_W + 10, ytop + 2, "EQ", LW_MAIN)
    s.line(x0, yb, x0, ytop - 8, "EQ", 0.35)
    s.line(x0 + RACK_W, yb, x0 + RACK_W, ytop - 8, "EQ", 0.35)
    for u in range(n_units + 1):
        y = yb + u * U_MM
        s.line(x0 - 10, y, x0 - 6, y, "EQ")
    for u in range(1, n_units + 1):
        y = yb + (u - 0.5) * U_MM
        s.text(x0 - 13, y, str(u), 2.5, halign="right", valign="middle", cell=(x0 - 20, y - 4, x0 - 10.5, y + 4))
    used = set()
    for ua, ub, pos, name, layer in items:
        y0, y1 = yb + (ua - 1) * U_MM + 0.6, yb + ub * U_MM - 0.6
        s.rect(x0 + 2, y0, x0 + RACK_W - 2, y1, layer, LW_MAIN if pos else 0)
        txt = (f"Поз. {pos}  " if pos else "") + name
        s.cell_text((x0 + 2, y0, x0 + RACK_W - 2, y1), txt, 2.5, layer="TEXT")
        used.update(range(ua, ub + 1))
    s.cell_text((x0 - 10, yb - 22, x0 + RACK_W + 10, yb - 10), rack_name, 2.5)
    # таблица размещения
    tx = 228
    s.text(tx, ytop + 7, "Размещение оборудования в шкафу", 3.5, cell=(tx - 1, ytop + 4, 410, ytop + 13))
    rows = [["Юнит", "Поз.", "Оборудование", "Высота"]]
    for ua, ub, pos, name, layer in sorted(items, key=lambda r: -r[1]):
        rows.append([f"{ua}–{ub}" if ub > ua else str(ua), str(pos) if pos else "—", name, f"{ub - ua + 1}U"])
    free = [u for u in range(1, n_units + 1) if u not in used]
    if free:
        rows.append([rng(free), "—", "Свободно", f"{len(free)}U"])
    yb_t = s.table(tx, ytop + 2, [18, 14, 120, 25], rows, h=2.5, row_h=8,
                   halign=["center", "center", "left", "center"])
    y = yb_t - 10
    if side:
        y = side(s, tx, y)
    notes(s, tx, y, 177, notes_list, h=2.5)
    return yb


def ground(s, x, y, layer="PWR"):
    """Знак заземления под точкой (x, y)."""
    s.line(x, y, x, y - 5, layer, 0.35)
    for j, w in enumerate((5, 3.4, 1.8)):
        s.line(x - w / 2, y - 5 - j * 1.2, x + w / 2, y - 5 - j * 1.2, layer, 0.35)


def power_sheet(s, source, ups, pdu, outlets, notes_list, ups_note=""):
    """Сеть → (ИБП) → блок розеток Р1…Рn → потребители + таблица потребителей.
    outlets: [(поз., потребитель, слой, мощность, примечание)] по порядку розеток; None — резерв."""
    s.text(25, 279, "Схема электропитания оборудования шкафа", 5, cell=(24, 276, 300, 286))
    n = len(outlets)
    ytop = 250
    step = 9
    ybot = ytop - (n - 1) * step
    ymid = (ytop + ybot) / 2
    box(s, 25, ymid - 12, 75, ymid + 12, source, "PWR", 2.5)
    x = 75
    if ups:
        s.line(x, ymid, 105, ymid, "PWR", 0.35)
        label(s, 90, ymid + 1.5, "~230 В", halign="center", layer="PWR")
        box(s, 105, ymid - 14, 160, ymid + 14, ups, "EQ", 2.5)
        x = 160
    s.line(x, ymid, x + 25, ymid, "PWR", 0.35)
    label(s, x + 12.5, ymid + 1.5, "~230 В", halign="center", layer="PWR")
    px0 = x + 25
    s.rect(px0, ybot - 7, px0 + 30, ytop + 7, "EQ", LW_MAIN)
    s.cell_text((px0 - 15, ytop + 8, px0 + 45, ytop + 19), pdu, 2.5)
    for i, o in enumerate(outlets):
        y = ytop - i * step
        box(s, px0 + 4, y - 3, px0 + 26, y + 3, f"Р{i + 1}", "EQ", 2.5, w=0)
        if o:
            pos, name, layer, _p, _n = o
            s.line(px0 + 26, y, px0 + 60, y, "PWR", 0.35)
            box(s, px0 + 60, y - 3.5, px0 + 175, y + 3.5, (f"Поз. {pos}  " if pos else "") + name, layer, 2.5, w=0.35)
        else:
            s.line(px0 + 26, y, px0 + 40, y, "FREE")
            label(s, px0 + 42, y, "резерв", valign="middle", layer="FREE")
    ground(s, px0 + 15, ybot - 7)
    label(s, px0 + 20, ybot - 15, "PE — шина заземления шкафа", layer="PWR")
    # таблица потребителей
    y0 = min(ybot - 26, 150)
    s.text(25, y0, "Перечень потребителей", 3.5, cell=(24, y0 - 2, 200, y0 + 6))
    rows = [["Розетка", "Поз.", "Потребитель", "Мощность, Вт", "Примечание"]]
    res = [i + 1 for i, o in enumerate(outlets) if not o]
    for i, o in enumerate(outlets):
        if o:
            pos, name, layer, pw, nt = o
            rows.append([f"Р{i + 1}", str(pos or "—"), name, pw, nt])
    if res:
        rows.append(["Р" + rng(res).replace(", ", ", Р").replace("–", "–Р"), "—", "Резерв", "—", ""])
    s.table(25, y0 - 4, [18, 12, 80, 22, 50], rows, h=2.5, row_h=7,
            halign=["center", "center", "left", "center", "left"])
    notes(s, 228, y0, 180, notes_list, h=2.5)
