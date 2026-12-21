"""Автосмета направления «Сетевая инфраструктура»: СКС, Wi-Fi, видеонаблюдение, СКУД.

Из точек объекта считаются кабель, порты коммутаторов (с PoE для камер и точек Wi-Fi),
патч-панели, шкаф, регистратор и диски, оборудование СКУД, ИБП и работы.
Цены оборудования — из каталога по артикулу (по уровню комплектации), работы — из прайса работ.
"""

import math

from sqlalchemy.orm import Session

from app.models.models import ConsumerType, EstimateItem, Material, Project, Tier, WorkPrice

_OUTDOOR = ("улич", "наруж", "периметр", "фасад")

# Цена, если позиции нет в каталоге (стандартная комплектация)
_FALLBACK = {
    "TL-SG108": 2400, "TL-SG3428": 21000, "TL-SG3452X": 48000,
    "TL-SG1210P": 9800, "TL-SG2218P": 27000, "TL-SG3428MP": 42000,
    "KN-1812": 9800, "RB5009": 13500, "EAP650": 9800, "EAP650-OUT": 16500, "OC200": 13500,
    "DS-2CD1143": 6800, "DS-2CD1043": 7800, "DS-7608NI": 13500, "DS-7616NI": 24000, "DS-7732NI": 48000,
    "WD43PURZ": 12500, "DS-1280ZJ": 700,
    "IR18": 2700, "CL15": 14000, "ML-280": 2700, "AT-H805": 550, "TS-68": 2700, "CARD-10": 700,
    "SKAT-1200": 2400, "DT-1207": 1600,
    "SMART-1000R": 21000, "SMART-2000R": 42000, "BACK-650": 6800,
    "PP24-5E": 3400, "CM-1U": 1100, "WR-1X5E": 220, "RJ45-5E-1": 7, "PC5E-1M": 70,
    "ШРН-6": 9800, "ШРН-9": 12500, "ШРН-12": 15000, "ШРН-15": 17500,
    "ODF-8": 2600, "SFP-LX": 1300, "PC-SC-LC": 350, "OKL-4": 38, "ШТК-22": 34000, "ШТК-42": 58000, "ПФ-1U": 1400, "БР-8": 2800,
    "UTP5E-C": 18, "UTP5E-OUT": 42,
}

# Названия позиций, пока их нет в каталоге
_FALLBACK_NAMES = {
    "TL-SG108": "Коммутатор неуправляемый 8 портов",
    "TL-SG3428": "Коммутатор управляемый 24 порта",
    "TL-SG3452X": "Коммутатор управляемый 48 портов",
    "TL-SG1210P": "Коммутатор PoE 8 портов",
    "TL-SG2218P": "Коммутатор PoE 16 портов",
    "TL-SG3428MP": "Коммутатор PoE 24 порта",
    "KN-1812": "Роутер Wi-Fi для квартиры / дома",
    "RB5009": "Маршрутизатор офисный",
    "EAP650": "Точка доступа Wi-Fi потолочная PoE",
    "EAP650-OUT": "Точка доступа Wi-Fi уличная PoE",
    "OC200": "Контроллер точек доступа",
    "DS-2CD1143": "IP-камера купольная PoE",
    "DS-2CD1043": "IP-камера уличная PoE",
    "DS-7608NI": "Видеорегистратор IP 8 каналов",
    "DS-7616NI": "Видеорегистратор IP 16 каналов",
    "DS-7732NI": "Видеорегистратор IP 32 канала",
    "WD43PURZ": "Жёсткий диск для видеонаблюдения 4 ТБ",
    "DS-1280ZJ": "Монтажная коробка для камеры",
    "IR18": "Считыватель карт доступа",
    "CL15": "Контроллер СКУД на 2 двери",
    "ML-280": "Электромагнитный замок",
    "AT-H805": "Кнопка выхода",
    "TS-68": "Доводчик дверной",
    "CARD-10": "Карты доступа (10 шт)",
    "SKAT-1200": "Блок питания 12 В с местом под АКБ",
    "DT-1207": "Аккумулятор 12 В 7 Ач",
    "SMART-1000R": "ИБП 1000 ВА для шкафа",
    "SMART-2000R": "ИБП 2000 ВА для шкафа",
    "BACK-650": "ИБП 650 ВА",
    "PP24-5E": "Патч-панель 24 порта Cat5e",
    "CM-1U": "Органайзер кабельный 1U",
    "WR-1X5E": "Розетка RJ-45 Cat5e",
    "RJ45-5E-1": "Коннектор RJ-45 Cat5e",
    "PC5E-1M": "Патч-корд Cat5e 1 м",
    "ШРН-6": "Шкаф телекоммуникационный настенный 6U",
    "ШРН-9": "Шкаф телекоммуникационный настенный 9U",
    "ШРН-12": "Шкаф телекоммуникационный настенный 12U",
    "ШРН-15": "Шкаф телекоммуникационный настенный 15U",
    "ODF-8": "Кросс оптический 19\" 1U на 8 портов SC",
    "SFP-LX": "Модуль SFP 1000BASE-LX одномодовый",
    "PC-SC-LC": "Шнур оптический SC–LC одномодовый 2 м",
    "OKL-4": "Кабель оптический 4 волокна одномодовый",
    "ШТК-22": "Шкаф телекоммуникационный напольный 22U",
    "ШТК-42": "Шкаф телекоммуникационный напольный 42U",
    "ПФ-1U": "Полка 19\" 1U",
    "БР-8": "Блок розеток 19\" 8 шт",
    "UTP5E-C": "Кабель UTP Cat5e",
    "UTP5E-OUT": "Кабель UTP Cat5e наружный",
}

_WORK_FALLBACK = {
    "Прокладка витой пары в гофре / кабель-канале": 70,
    "Монтаж розетки RJ-45 с разделкой": 500,
    "Разделка порта патч-панели": 150,
    "Обжим коннектора RJ-45": 80,
    "Тестирование и маркировка линии": 100,
    "Монтаж телекоммуникационного шкафа настенного": 3500,
    "Монтаж телекоммуникационного шкафа напольного": 6500,
    "Установка патч-панели / органайзера в шкаф": 600,
    "Установка коммутатора в шкаф": 800,
    "Настройка управляемого коммутатора (VLAN, PoE)": 2500,
    "Настройка роутера / межсетевого экрана": 3500,
    "Установка и настройка ИБП": 1500,
    "Прокладка оптического кабеля": 60,
    "Оконцевание оптического кабеля (сварка в кроссе)": 4500,
    "Монтаж точки доступа Wi-Fi": 1200,
    "Настройка Wi-Fi сети (контроллер, роуминг)": 2000,
    "Монтаж IP-камеры внутренней": 1500,
    "Монтаж IP-камеры уличной (с коробкой)": 2200,
    "Установка и настройка видеорегистратора": 3500,
    "Установка жёсткого диска": 400,
    "Настройка удалённого доступа к видео": 1500,
    "Монтаж точки доступа СКУД (считыватель, замок, кнопка)": 4500,
    "Монтаж контроллера СКУД": 2000,
    "Монтаж блока питания с АКБ": 900,
    "Программирование СКУД и карт доступа": 2500,
}


def network_estimate_items(db: Session, project: Project, include_works: bool = True) -> list[EstimateItem]:
    pid = project.id
    items: list[EstimateItem] = []
    materials = {m.sku: m for m in db.query(Material).filter(Material.sku.in_(list(_FALLBACK))).all()}
    works = {w.name: w for w in db.query(WorkPrice).filter(WorkPrice.name.in_(list(_WORK_FALLBACK))).all()}

    def mat(sku: str, qty: float, category: str, name: str | None = None) -> None:
        if qty <= 0:
            return
        m = materials.get(sku)
        if m:
            price = {Tier.budget: m.price_budget, Tier.premium: m.price_premium}.get(project.tier, m.price_standard)
            title, unit = m.name, m.unit or "шт"
        else:
            price, title, unit = _FALLBACK[sku], name or _FALLBACK_NAMES.get(sku, sku), "м" if sku.startswith(("UTP", "OKL")) else "шт"
        items.append(
            EstimateItem(project_id=pid, category=category, name=title, unit=unit,
                         quantity=round(qty, 1), unit_price=price, is_auto=True)
        )

    def work(name: str, qty: float) -> None:
        if not include_works or qty <= 0:
            return
        w = works.get(name)
        items.append(
            EstimateItem(project_id=pid, category="work", name=name, unit=w.unit if w else "шт",
                         quantity=round(qty, 1), unit_price=w.price if w else _WORK_FALLBACK[name], is_auto=True)
        )

    lan = cam_in = cam_out = wifi_in = wifi_out = doors = 0
    for room in project.rooms or []:
        for c in room.consumers:
            outdoor = any(k in f"{c.name} {room.name}".lower() for k in _OUTDOOR)
            q = max(c.quantity or 0, 0)
            if c.type == ConsumerType.lan:
                lan += q
            elif c.type == ConsumerType.camera:
                cam_out, cam_in = (cam_out + q, cam_in) if outdoor else (cam_out, cam_in + q)
            elif c.type == ConsumerType.wifi:
                wifi_out, wifi_in = (wifi_out + q, wifi_in) if outdoor else (wifi_out, wifi_in + q)
            elif c.type == ConsumerType.access:
                doors += q
    cams, wifis = cam_in + cam_out, wifi_in + wifi_out
    lines = lan + cams + wifis
    if lines == 0 and doors == 0:
        return []  # точек нет — нет ни оборудования, ни работ

    # Кабель — из кабельного журнала (слаботочные линии)
    utp_in = utp_out = 0.0
    for ln in project.cable_lines or []:
        if (ln.line_group or "") != "weak":
            continue
        if "наруж" in (ln.cable_type or "").lower():
            utp_out += ln.length_m
        else:
            utp_in += ln.length_m
    mat("UTP5E-C", utp_in * 1.1, "material_cable")
    mat("UTP5E-OUT", utp_out * 1.1, "material_cable")

    # Шкафы, коммутация, ядро — из того же расчёта, что и схемы шкафов (app/services/racks.py)
    from app.services.racks import build_racks

    plan = build_racks(db, project)
    eq_count: dict[str, int] = {}
    by_material: dict[int, int] = {}
    for r in plan.racks:
        if r.sku:
            eq_count[r.sku] = eq_count.get(r.sku, 0) + 1
        for e in r.equipment:
            if e.customer:
                continue  # оборудование заказчика — на схемах есть, в смете нет
            if e.material_id:
                by_material[e.material_id] = by_material.get(e.material_id, 0) + 1
            else:
                eq_count[e.sku] = eq_count.get(e.sku, 0) + 1
    security = {"DS-7608NI", "DS-7616NI", "DS-7732NI"}
    for sku, n in eq_count.items():
        if sku in _FALLBACK:
            mat(sku, n, "material_security" if sku in security else "material_network")
    if by_material:
        for m in db.query(Material).filter(Material.id.in_(list(by_material))).all():
            price = {Tier.budget: m.price_budget, Tier.premium: m.price_premium}.get(project.tier, m.price_standard)
            cat = "material_security" if str(m.product_type) in ("nvr", "camera", "hdd") else "material_network"
            items.append(EstimateItem(project_id=pid, category=cat, name=m.name, unit=m.unit or "шт",
                                      quantity=by_material[m.id], unit_price=price, is_auto=True))
    panels = sum(1 for r in plan.racks for e in r.equipment if e.kind == "patch")
    switches = sum(1 for r in plan.racks for e in r.equipment if e.kind == "switch")
    managed = sum(1 for r in plan.racks for e in r.equipment
                  if e.kind == "switch" and e.sku not in ("TL-SG108", "TL-SG1210P"))
    racks_19 = [r for r in plan.racks if r.kind == "rack"]
    cords = sum(1 for r in plan.racks for lk in r.links if "патч-корд" in lk.medium)
    mat("WR-1X5E", lan, "material_network")
    mat("RJ45-5E-1", (cams + wifis) * 2 + (0 if panels else lan * 2), "material_network")
    mat("PC5E-1M", cords, "material_network")
    fiber = [r for r in plan.racks if r.trunk and r.trunk["medium"] == "ОВ"]
    mat("UTP5E-C", plan.trunks_utp_m * 1.1, "material_cable")
    mat("OKL-4", plan.trunks_fiber_m * 1.1, "material_cable")
    mat("SFP-LX", 2 * len(fiber), "material_network")
    mat("PC-SC-LC", 2 * len(fiber), "material_network")
    has_nvr = bool(plan.nvr_sku)
    mat("EAP650", wifi_in, "material_network")
    mat("EAP650-OUT", wifi_out, "material_network")
    if wifis >= 3:
        mat("OC200", 1, "material_network")

    # Видеонаблюдение
    mat("DS-2CD1143", cam_in, "material_security")
    mat("DS-2CD1043", cam_out, "material_security")
    mat("DS-1280ZJ", cam_out, "material_security")
    if has_nvr:  # регистратор уже в составе шкафа — здесь диски
        mat("WD43PURZ", plan.disks, "material_security")

    # СКУД
    controllers = math.ceil(doors / 2)
    mat("IR18", doors, "material_security")
    mat("CL15", controllers, "material_security")
    mat("ML-280", doors, "material_security")
    mat("AT-H805", doors, "material_security")
    mat("TS-68", doors, "material_security")
    mat("SKAT-1200", doors, "material_security")
    mat("DT-1207", doors, "material_security")
    mat("CARD-10", doors, "material_security")

    # Работы
    work("Прокладка витой пары в гофре / кабель-канале", utp_in + utp_out)
    work("Монтаж розетки RJ-45 с разделкой", lan)
    work("Разделка порта патч-панели", sum(len(r.ports) for r in racks_19) if panels else 0)
    work("Обжим коннектора RJ-45", (cams + wifis) * 2 + (0 if panels else lan * 2))
    work("Тестирование и маркировка линии", sum(len(r.ports) for r in plan.racks))
    for r in racks_19:
        work("Монтаж телекоммуникационного шкафа " + ("напольного" if r.mount == "floor" else "настенного"), 1)
    work("Установка патч-панели / органайзера в шкаф", panels * 2)
    work("Установка коммутатора в шкаф", switches)
    work("Настройка управляемого коммутатора (VLAN, PoE)", managed)
    work("Настройка роутера / межсетевого экрана", 1)
    work("Установка и настройка ИБП", len(plan.racks))
    work("Прокладка оптического кабеля", plan.trunks_fiber_m * 1.1)
    work("Оконцевание оптического кабеля (сварка в кроссе)", 2 * len(fiber))
    work("Монтаж точки доступа Wi-Fi", wifis)
    work("Настройка Wi-Fi сети (контроллер, роуминг)", 1 if wifis else 0)
    work("Монтаж IP-камеры внутренней", cam_in)
    work("Монтаж IP-камеры уличной (с коробкой)", cam_out)
    if has_nvr:
        work("Установка и настройка видеорегистратора", 1)
        work("Установка жёсткого диска", max(1, math.ceil(cams / 8)))
        work("Настройка удалённого доступа к видео", 1)
    work("Монтаж точки доступа СКУД (считыватель, замок, кнопка)", doors)
    work("Монтаж контроллера СКУД", controllers)
    work("Монтаж блока питания с АКБ", doors)
    work("Программирование СКУД и карт доступа", 1 if doors else 0)
    return items


def poe_budget_kw(project: Project) -> float:
    """Нагрузка сетевого объекта: PoE-устройства, замки и активное оборудование (ориентир)."""
    from app.services.electrical import DEFAULT_POWER

    w = 0.0
    for room in project.rooms or []:
        for c in room.consumers:
            if c.type in (ConsumerType.camera, ConsumerType.wifi, ConsumerType.access):
                # на плане у слаботочных точек мощность обычно 0 — берём типовую (PoE камеры, точки, замок)
                w += (c.power_w or DEFAULT_POWER.get(c.type, 0)) * max(c.quantity or 0, 0)
    return round((w + 150) / 1000, 2)  # +150 Вт на коммутатор, роутер, регистратор
