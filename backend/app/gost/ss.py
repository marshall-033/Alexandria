"""Комплект рабочей документации сетей связи (СС) по ГОСТ — как альбом серверной Конгресс-центра.

Вход — данные из app/services/gost_docs.collect_ss (без ORM): реквизиты, план и трассы, шкафы
(app/services/racks.RackPlan), спецификация. Выход — PDF и DXF (каждый лист на своей вкладке).

Состав:
  титульный лист; общие данные (ведомости, общие указания);
  схема структурная сети (А3, при необходимости — несколько листов);
  планы расположения оборудования и прокладки сетей связи — по этажам (А3);
  по каждому шкафу: схема расположения оборудования (фасад, А3) и схема электропитания (А3);
  таблицы (А4, таблица — лист): кроссировка шкафов, соединения оборудования, кабельный журнал;
  спецификация <ШИФР>.СО (ГОСТ 21.110).
"""
from __future__ import annotations

import re
from collections import OrderedDict

from .eom import NET_TYPES, floor_bbox, pick_scale, plan_sheet
from .gostkit import REF_SPDS, Kit, box, cabinet_sheet, label, legend, notes, power_sheet

LW_WIRE = 0.35
KIND_RU = {"lan": "Розетка RJ-45", "access": "Контроллер СКУД", "wifi": "Точка доступа Wi-Fi",
           "camera": "IP-камера"}
KIND_PL = {"lan": "розеток RJ-45", "access": "контроллеров СКУД", "wifi": "точек доступа Wi-Fi",
           "camera": "IP-камер"}

REFS = REF_SPDS + [
    ["ГОСТ Р 53246-2008", "Системы кабельные структурированные. Проектирование основных узлов системы", ""],
    ["ГОСТ Р 53245-2008", "Системы кабельные структурированные. Монтаж основных узлов системы. Методы испытания", ""],
    ["СП 134.13330.2022", "Системы электросвязи зданий и сооружений. Основные положения проектирования", ""],
    ["ГОСТ Р 51558-2014", "Средства и системы охранные телевизионные. Классификация. Общие технические требования", ""],
    ["СП 76.13330.2016", "Электротехнические устройства", ""],
]


def _rng(des: list[str]) -> str:
    """['ЛВС-1', 'ЛВС-2', 'ЛВС-3'] → 'ЛВС-1…3'."""
    groups: "OrderedDict[str, list[int]]" = OrderedDict()
    for d in des:
        m = re.match(r"^(.*?)(\d+)$", d)
        if m:
            groups.setdefault(m.group(1), []).append(int(m.group(2)))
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
    return ", ".join(parts)


def _num(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".").replace(".", ",") if v else "—"


def _dash_rect(s, x0, y0, x1, y1, layer="FREE", dash=4.0, gap=2.0):
    """Штриховая рамка (граница шкафа на структурной схеме): отрезки по периметру."""
    for (ax, ay), (bx, by) in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        length = abs(bx - ax) + abs(by - ay)
        t = 0.0
        while t < length:
            t1 = min(t + dash, length)
            k0, k1 = t / length, t1 / length
            s.line(ax + (bx - ax) * k0, ay + (by - ay) * k0, ax + (bx - ax) * k1, ay + (by - ay) * k1, layer, 0.25)
            t = t1 + gap


# ---------------------------------------------------------------- общие указания
def general_items(data: dict) -> list[tuple[str, str]]:
    plan = data["racks"]
    racks = plan.racks
    lines = [p for r in racks for p in r.ports]
    kinds = OrderedDict((k, sum(1 for p in lines if p.kind == k)) for k in ("lan", "wifi", "camera", "access"))
    kinds_txt = ", ".join(f"{KIND_PL[k]} — {n}" for k, n in kinds.items() if n)
    cables = sorted({p.cable for p in lines})
    out: list[tuple[str, str]] = [
        ("h", "1. Общая часть"),
        ("p", f"Рабочая документация сетей связи объекта «{data['obj_short']}» разработана на основании задания "
              "заказчика и плана помещений."),
        ("p", "В объём документации входят: структурированная кабельная система (СКС), локальная вычислительная "
              "сеть (ЛВС), беспроводная сеть Wi-Fi, система охранного телевидения (видеонаблюдение) и сетевая "
              "часть системы контроля и управления доступом (СКУД)."),
        ("p", f"Количество точек: {kinds_txt}." if kinds_txt else "Точки подключения на плане не заданы."),
        ("h", "2. Структурированная кабельная система"),
        ("p", "СКС выполняется по топологии «звезда»: каждая точка подключается отдельным кабелем "
              + (", ".join(cables) if cables else "UTP Cat5e") + " к порту патч-панели слаботочного шкафа "
              "(для щита квартиры / дома — напрямую к коммутатору, с вилкой RJ-45)."),
        ("p", "Длина постоянной линии — не более 90 м (ГОСТ Р 53246-2008). Длины кабелей определены по трассам "
              "плана с запасом 0,5 м в шкафу и 0,3 м у точки; уточнить по месту."),
        ("p", "Маркировка: бирка с обозначением линии (ЛВС-n, ВН-n, СКУД-n) на обоих концах кабеля; "
              "на патч-панели — номер порта по таблице кроссировки."),
    ]
    if len(racks) > 1:
        tr = [r for r in racks if r.trunk]
        out.append(("p", "Шкафы связаны магистралями от главного шкафа " + racks[0].name + ": "
                    + "; ".join(f"{r.name} — {'оптический кабель' if r.trunk['medium'] == 'ОВ' else 'кабель UTP'}"
                                f"{', ' + _num(r.trunk['length']) + ' м' if r.trunk['length'] else ''}" for r in tr)
                    + ". При длине магистрали более 90 м применяется одномодовый оптический кабель с "
                      "модулями SFP."))
    out += [
        ("h", "3. Активное оборудование"),
        ("p", "Коммутаторы с питанием PoE+ (IEEE 802.3at) — для IP-камер и точек доступа Wi-Fi; остальные точки "
              "подключаются к коммутаторам без PoE. Распределение линий по портам — по таблицам кроссировки."),
        ("p", "Маршрутизатор главного шкафа обеспечивает доступ в интернет (порт ether1 — ввод провайдера по его "
              "техническим условиям) и связь с коммутаторами."),
    ]
    if plan.nvr_sku:
        out.append(("p", f"Запись видеоархива — сетевой видеорегистратор в шкафу {racks[0].name}, "
                         f"{plan.disks} жёсткий(х) диск(а) 4 ТБ; глубину архива уточнить у заказчика."))
    out += [
        ("h", "4. Электропитание и заземление"),
        ("p", "Оборудование каждого шкафа питается от отдельной линии ~230 В, 50 Гц силового щита через ИБП и "
              "блок розеток шкафа (см. схемы электропитания). Линия питания шкафа — в документации ЭОМ."),
        ("p", "Корпус шкафа, патч-панели и экраны кабелей (при их наличии) присоединяются к шине заземления "
              "шкафа проводом ПуГВ 1×6 мм² (СП 76.13330.2016)."),
        ("h", "5. Указания по монтажу"),
        ("p", "Кабели связи прокладываются отдельно от силовых: расстояние при параллельной прокладке — не менее "
              "100 мм, пересечения — под прямым углом. Радиус изгиба витой пары — не менее 4 наружных диаметров."),
        ("p", "После монтажа выполнить тестирование каждой линии СКС (схема разводки, длина, затухание) и "
              "оформить протоколы; проверить работу PoE, видеозаписи и доступа в интернет."),
    ]
    return out


# ---------------------------------------------------------------- структурная схема
def _groups(r, sw_des: str) -> list[tuple[str, list[str]]]:
    """Точки, подключённые к коммутатору: по помещению и типу (или только по типу, если групп много)."""
    ports = [p for p in r.ports if p.switch == sw_des]
    by: "OrderedDict[tuple[str, str], list]" = OrderedDict()
    for p in ports:
        by.setdefault((p.kind, p.room), []).append(p)
    if len(by) > 8:
        by2: "OrderedDict[tuple[str, str], list]" = OrderedDict()
        for (k, _room), ps in by.items():
            by2.setdefault((k, ""), []).extend(ps)
        by = by2
    out = []
    for (kind, room), ps in by.items():
        head = f"{room}: " if room else ""
        out.append((f"{head}{KIND_RU.get(kind, kind)} × {len(ps)}" if len(ps) > 1 else f"{head}{KIND_RU.get(kind, kind)}",
                    [p.line for p in ps]))
    return out


def structural_sheets(kit: Kit, data: dict) -> None:
    plan = data["racks"]
    racks = plan.racks
    X_PROV, X_R0, X_R1 = 26, 62, 104       # ввод провайдера, маршрутизатор
    X_S0, X_S1 = 126, 176                   # коммутаторы
    X_G0, X_G1 = 204, 310                   # группы точек
    X_SIDE = 322                            # легенда и примечания
    Y_TOP, Y_MIN = 272, 66                  # ниже — штамп (справа) и примечания

    # блоки: (шкаф, коммутатор, группы, высота)
    blocks = []
    for r in racks:
        sws = [e for e in r.equipment if e.kind == "switch"]
        for sw in sws:
            g = _groups(r, sw.des)
            extra = []
            for lk in r.links:
                if lk.b == sw.des and lk.a not in ("Провайдер",) and not lk.a.startswith("X"):
                    dev = next((e for e in r.equipment if e.des == lk.a), None)
                    if dev is not None and dev.kind in ("nvr", "wlc"):
                        extra.append((f"{dev.des} {dev.name}", []))
            g = g + extra
            h = max(14.0, len(g) * 10.0)
            blocks.append((r, sw, g, h))

    page: list = []
    pages: list[list] = []
    y = Y_TOP
    for b in blocks:
        r = b[0]
        first_in_rack = not page or page[-1][0] is not r
        need = b[3] + 8 + (14 if first_in_rack else 0) + (26 if first_in_rack and r.main else 0)
        if page and y - need < Y_MIN:
            pages.append(page)
            page, y = [], Y_TOP
        page.append(b)
        y -= need
    if page:
        pages.append(page)
    if not pages:
        s = kit.sheet("A3", "Схема структурная сетей связи")
        s.text(X_PROV, Y_TOP, "Слаботочные точки на объекте не заданы.", 3.5, cell=(X_PROV - 1, Y_TOP - 2, 300, Y_TOP + 6))
        return

    for pi, page in enumerate(pages):
        title = "Схема структурная сетей связи" + (f" (лист {pi + 1})" if len(pages) > 1 else "")
        s = kit.sheet("A3", title)
        y = Y_TOP
        router_pt = None
        trunk_x = X_R1 + 9
        i = 0
        while i < len(page):
            r = page[i][0]
            rack_blocks = []
            while i < len(page) and page[i][0] is r:
                rack_blocks.append(page[i])
                i += 1
            top = y
            y -= 12
            router = next((e for e in r.equipment if e.kind == "router"), None) if r.main else None
            sw_mid: dict[str, float] = {}
            yy = y
            for _r, sw, g, h in rack_blocks:
                y0, y1 = yy - h, yy
                box(s, X_S0, y0, X_S1, y1, f"{sw.des}\n{sw.sku or sw.name}\n{'PoE+' if sw.poe_ports else 'без PoE'}", "EQ", 2.5)
                sw_mid[sw.des] = (y0 + y1) / 2
                # группы точек + шина
                if g:
                    ys = []
                    for k, (txt, des) in enumerate(g):
                        gy1 = yy - k * 10
                        gy0 = gy1 - 8
                        box(s, X_G0, gy0, X_G1, gy1, txt + (f"\n{_rng(des)}" if des else ""), "EQ", 2.5, w=0.35)
                        ys.append((gy0 + gy1) / 2)
                    bus_x = X_S1 + 12
                    s.line(X_S1, sw_mid[sw.des], bus_x, sw_mid[sw.des], "NET", LW_WIRE)
                    lo, hi = min(ys + [sw_mid[sw.des]]), max(ys + [sw_mid[sw.des]])
                    if hi > lo:
                        s.line(bus_x, lo, bus_x, hi, "NET", LW_WIRE)
                    for gy in ys:
                        s.line(bus_x, gy, X_G0, gy, "NET", LW_WIRE)
                yy = y0 - 8
            bottom = yy + 2
            if router is not None:
                ry1 = y
                ry0 = ry1 - 18
                box(s, X_R0, ry0, X_R1, ry1, f"{router.des}\n{router.sku or router.name}\nмаршрутизатор", "EQ", 2.5)
                rmid = (ry0 + ry1) / 2
                router_pt = (X_R1, rmid)
                box(s, X_PROV - 4, rmid - 7, X_R0 - 20, rmid + 7, "Ввод\nпровайдера", "EQ", 2.5, w=0.35)
                s.line(X_R0 - 20, rmid, X_R0, rmid, "NET", LW_WIRE)
                label(s, X_R0 - 13.5, rmid + 2.8, "ether1", 2.5, halign="center")  # левее рамки шкафа
                # маршрутизатор → коммутаторы шкафа (по связям «uplink»)
                bus = X_R1 + 4
                ups = [sw_mid[lk.b] for lk in r.links if lk.a == router.des and lk.b in sw_mid]
                if ups:
                    s.line(X_R1, rmid, bus, rmid, "NET", LW_WIRE)
                    s.line(bus, min(ups + [rmid]), bus, max(ups + [rmid]), "NET", LW_WIRE)
                    for ym in ups:
                        s.line(bus, ym, X_S0, ym, "NET", LW_WIRE)
                bottom = min(bottom, ry0 - 4)
            elif r.trunk:
                # магистраль от главного шкафа — в головной коммутатор
                head = next((lk for lk in r.links if lk.b.startswith("ШТ") or lk.b == r.trunk["to"]), None)
                hm = sw_mid.get(head.a) if head else next(iter(sw_mid.values()), None)
                layer = "GRP2" if r.trunk["medium"] == "ОВ" else "NET"
                txt = (("ОВ" if r.trunk["medium"] == "ОВ" else "UTP")
                       + (f", {_num(r.trunk['length'])} м" if r.trunk["length"] else ""))
                if hm is not None:
                    if router_pt is not None:
                        s.line(router_pt[0], router_pt[1] - 4, trunk_x, router_pt[1] - 4, layer, LW_WIRE)
                        s.line(trunk_x, router_pt[1] - 4, trunk_x, hm, layer, LW_WIRE)
                        s.line(trunk_x, hm, X_S0, hm, layer, LW_WIRE)
                        label(s, trunk_x - 1.5, hm + 2.8, txt, 2.5, halign="right")
                        trunk_x -= 3
                    else:
                        s.line(X_R0, hm, X_S0, hm, layer, LW_WIRE)
                        label(s, X_R0, hm + 2.8, f"от {r.trunk['to']}: {txt}", 2.5)
            # каскад внутри шкафа (не через маршрутизатор)
            for lk in r.links:
                if lk.note == "каскад" and lk.a in sw_mid and lk.b in sw_mid:
                    xm = (X_S0 + X_S1) / 2 - 8
                    s.line(xm, sw_mid[lk.a] - 5, xm, sw_mid[lk.b] + 5, "NET", LW_WIRE)
            # рамка шкафа
            _dash_rect(s, X_R0 - 6 if r.main else X_S0 - 8, bottom, X_S1 + 6, top - 2)
            s.text(X_S0 - 6 if not r.main else X_R0 - 4, top - 7, f"{r.name} — {r.place}", 2.5,
                   cell=(X_R0 - 6, top - 9, X_S1 + 6, top - 3))
            y = bottom - 8

        items = [("NET", LW_WIRE, "Витая пара UTP Cat5e"),
                 ("box", "EQ", "Активное оборудование"),
                 ("box", "FREE", "Граница шкафа")]
        if any(r.trunk and r.trunk["medium"] == "ОВ" for r in racks):
            items.insert(1, ("GRP2", LW_WIRE, "Оптический кабель (магистраль)"))
        ly = legend(s, X_SIDE, Y_TOP + 4, items, w=88)
        notes(s, X_SIDE, ly - 6, 88, [
            "Обозначения линий ЛВС-n, ВН-n, СКУД-n — по кабельному журналу; порты — по таблицам кроссировки.",
            "Модели оборудования — по спецификации; допускается замена на аналоги с не худшими характеристиками.",
            "Шкафы и состав оборудования — см. схемы расположения оборудования в шкафах.",
        ], h=2.5)


# ---------------------------------------------------------------- шкафы
def rack_sheets(kit: Kit, data: dict, pos: dict[str, str]) -> None:
    plan = data["racks"]
    for r in plan.racks:
        if r.kind != "rack":
            continue
        s = kit.sheet("A3", f"Шкаф {r.name}. Схема расположения оборудования")
        items = []
        for e in r.equipment:
            if not e.u_from:
                continue
            ua, ub = e.u_from, e.u_from + max(e.units, 1) - 1
            short = e.sku if e.sku and e.kind in ("switch", "router", "nvr", "ups") else e.name
            name = (f"{e.des} " if e.des else "") + short + (" (заказчик)" if e.customer else "")
            if e.hosts:
                name = e.name + ": " + ", ".join(f"{h.des} {h.sku or h.name}" for h in e.hosts)
            items.append((ua, ub, pos.get(f"eq:{id(e)}", pos.get(e.sku, "")), name, "EQ"))
        n = r.size_u
        scale = 4 if n <= 15 else 5 if n <= 22 else 6 if n <= 28 else 8
        nts = [
            f"{r.model} ({r.sku}); место установки — {r.place}.",
            "Патч-панели и коммутаторы — по порядку юнитов; между ними кабельные организаторы.",
            "Шина заземления шкафа соединяется с главной заземляющей шиной (ГЗШ) проводом 1×6 мм².",
            "Свободные юниты — резерв для развития сети.",
        ]
        if r.trunk:
            nts.insert(1, f"Магистраль до {r.trunk['to']}: {r.trunk['cable']}"
                          + (f", ≈{_num(r.trunk['length'])} м" if r.trunk['length'] else "") + ".")
        cabinet_sheet(s, n, items, f"{r.name} — {r.model}", nts, scale=scale)

        s = kit.sheet("A3", f"Шкаф {r.name}. Схема электропитания")
        ups = next((e for e in r.equipment if e.kind == "ups"), None)
        pdu = next((e for e in r.equipment if e.kind == "pdu"), None)
        by_des = {e.des: e for e in r.equipment if e.des}
        outs: list = [(pos.get(f"eq:{id(by_des[d])}", "") if d in by_des else "", f"{d} {n_}", "EQ",
                       str(w), "") for d, n_, w in r.outlets][:8]
        outs += [None] * (8 - len(outs))
        total = sum(w for _d, _n, w in r.outlets)
        power_sheet(
            s, "Щит силовой\n~230 В, 50 Гц\n(линия по ЭОМ)",
            f"{ups.des} {ups.sku}\nИБП" if ups else None,
            f"{pdu.des} блок розеток 8×" if pdu else "Блок розеток",
            outs,
            [f"Суммарная мощность потребителей — около {total} Вт (с учётом PoE).",
             "Линия питания шкафа — отдельная, автомат 16 А, УЗО 30 мА; в документации ЭОМ.",
             "Время автономной работы от ИБП уточнить у заказчика; при необходимости — внешние батареи."],
        )


# ---------------------------------------------------------------- таблицы
def table_blocks(data: dict) -> list:
    plan = data["racks"]
    blocks = []
    n = 0
    for r in plan.racks:
        n += 1
        rows = []
        for p in r.ports:
            rows.append([f"{p.panel}:{p.panel_port}" if p.panel else "—", p.line, p.room or "—",
                         KIND_RU.get(p.kind, p.kind), f"{p.switch}:{p.switch_port}" if p.switch else "—",
                         _num(p.length)])
        blocks.append((f"Таблица {n}. Кроссировка {'шкафа' if r.kind == 'rack' else 'щита'} {r.name} ({r.place})",
                       [22, 22, 46, 45, 26, 24],
                       ["Патч-панель: порт", "Линия", "Помещение", "Точка", "Коммутатор: порт", "Длина, м"], rows,
                       ["center", "center", "left", "left", "center", "center"]))
        other = [lk for lk in r.links if not lk.a.startswith("X")]
        if other:
            n += 1
            rows = [[f"{lk.a}:{lk.a_port}", f"{lk.b}:{lk.b_port}" if lk.b_port not in ("—",) else lk.b,
                     lk.medium, lk.note] for lk in other]
            blocks.append((f"Таблица {n}. Соединения оборудования {r.name}", [32, 38, 50, 65],
                           ["Откуда", "Куда", "Среда / шнур", "Назначение"], rows,
                           ["center", "center", "left", "left"]))
    n += 1
    rows = []
    for r in plan.racks:
        for p in sorted(r.ports, key=lambda p: p.mark):
            src = f"{r.name}, {p.panel}:{p.panel_port}" if p.panel else r.name
            rows.append([str(p.mark or "—"), p.line, src, f"{p.room}, {KIND_RU.get(p.kind, p.kind).lower()}",
                         p.cable.replace(".", ","), _num(p.length)])
        if r.trunk:
            rows.append(["—", f"М-{r.name}", r.trunk["to"], r.name, r.trunk["cable"],
                         _num(r.trunk["length"]) if r.trunk["length"] else "по месту"])
    rows.sort(key=lambda x: (x[0] == "—", int(x[0]) if x[0].isdigit() else 0))
    blocks.append((f"Таблица {n}. Кабельный журнал сетей связи", [14, 20, 36, 55, 40, 20],
                   ["Бирка", "Линия", "Откуда", "Куда", "Марка кабеля", "Длина, м"], rows,
                   ["center", "center", "left", "left", "left", "center"]))
    return blocks


# ---------------------------------------------------------------- сборка
def build_ss(data: dict, base: str) -> list[str]:
    kit = Kit(data["code"], data["obj"], data["building"], org=data["org"], logo=data.get("logo"),
              city=data.get("city", ""), year=data.get("year", ""), people=data.get("people"),
              font=data.get("font"))
    kit.title()
    kit.general(general_items(data), REFS)
    structural_sheets(kit, data)

    doc = data.get("plan")
    if doc and doc.get("rooms"):
        floors = [f for f in sorted(doc["floors"], key=lambda f: f.get("elevation", 0))
                  if any(r["floor"] == f["id"] for r in doc["rooms"])]
        den = pick_scale([floor_bbox(doc, f["id"]) for f in floors])
        room_no = {r["id"]: i for i, r in enumerate(doc["rooms"], 1)}
        for f in floors:
            if any(p["type"] in NET_TYPES - {"panel_weak"}
                   and next((r for r in doc["rooms"] if r["id"] == p["room"]), {}).get("floor") == f["id"]
                   for p in doc["points"]):
                plan_sheet(kit, data, f, "net", den, room_no, data.get("line_of_point", {}))

    rack_sheets(kit, data, data["spec_pos"])
    kit.tables("Таблицы", table_blocks(data), row_h=7)
    kit.spec(data["spec"], "Длины кабелей — по трассам плана с запасом; модели оборудования допускается "
                           "заменять аналогами с не худшими характеристиками.")
    return kit.build(base)
