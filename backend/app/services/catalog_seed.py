"""Стартовый каталог по структуре ЭТМ (электрика и свет). Цены ориентировочные."""

from app.models.models import Material, MaterialCategory, ProductType

# (категория, product_type, name, brand, unit, budget, standard, premium, sku)
ETM_SEED = [
    # Розетки — как в ЭТМ: Atlas Design, Blanca, Этюд
    ("Розетки", ProductType.outlet, "Розетка AtlasDesign с з/к 16А карбон", "Schneider", "шт", 280, 420, 650, "ATN001041"),
    ("Розетки", ProductType.outlet, "Розетка AtlasDesign с з/к 16А белая", "Schneider", "шт", 220, 350, 520, "ATN000041"),
    ("Розетки", ProductType.outlet, "Розетка BLANCA с з/к 16А белая", "Schneider", "шт", 180, 280, 420, "BLNRA11011"),
    ("Розетки", ProductType.outlet, "Розетка ЭТЮД с з/к 16А белая", "Schneider", "шт", 120, 190, 280, "PA16-003B"),
    ("Розетки", ProductType.outlet, "Розетка двойная с з/к 16А белая", "IEK", "шт", 150, 230, 350, "ERK10-K01"),
    # Выключатели
    ("Выключатели", ProductType.switch, "Выключатель 1-кл AtlasDesign белый", "Schneider", "шт", 200, 320, 480, "ATN000011"),
    ("Выключатели", ProductType.switch, "Выключатель 2-кл AtlasDesign белый", "Schneider", "шт", 260, 400, 580, "ATN000012"),
    ("Выключатели", ProductType.switch, "Выключатель 1-кл BLANCA белый", "Schneider", "шт", 140, 220, 340, "BLNVS01011"),
    ("Выключатели", ProductType.switch, "Выключатель проходной 1-кл", "IEK", "шт", 110, 180, 270, "EVK10-K01"),
    # Свет / лампы / патроны
    ("Свет и лампы", ProductType.light, "Лампа LED E27 10Вт 4000К", "Gauss", "шт", 90, 140, 220, "LED1027"),
    ("Свет и лампы", ProductType.light, "Лампа LED E27 15Вт 3000К", "Navigator", "шт", 110, 170, 260, "NLL15"),
    ("Свет и лампы", ProductType.light, "Светильник точечный GX53", "IEK", "шт", 180, 280, 450, "LDVO0"),
    ("Свет и лампы", ProductType.lamp_holder, "Патрон E27 керамический", "IEK", "шт", 35, 55, 90, "E27-CER"),
    ("Свет и лампы", ProductType.lamp_holder, "Патрон E14 пластиковый", "IEK", "шт", 25, 40, 65, "E14-PL"),
    # Кабель
    ("Кабель и провод", ProductType.cable, "ВВГнг(А)-LS 3×1.5", "Камкабель", "м", 42, 55, 78, "VVG15"),
    ("Кабель и провод", ProductType.cable, "ВВГнг(А)-LS 3×2.5", "Камкабель", "м", 62, 78, 110, "VVG25"),
    ("Кабель и провод", ProductType.cable, "ВВГнг(А)-LS 3×4", "Камкабель", "м", 95, 120, 165, "VVG40"),
    ("Кабель и провод", ProductType.cable, "ВВГнг(А)-LS 3×6", "Камкабель", "м", 140, 175, 240, "VVG60"),
    ("Кабель и провод", ProductType.cable, "ПВС 3×1.5", "Конкорд", "м", 38, 48, 70, "PVS15"),
    # Автоматика щита
    ("Автоматика", ProductType.breaker, "Автомат 1P 10А C ВА47-63", "IEK", "шт", 180, 280, 420, "MVA41-1-010"),
    ("Автоматика", ProductType.breaker, "Автомат 1P 16А C ВА47-63", "IEK", "шт", 190, 290, 440, "MVA41-1-016"),
    ("Автоматика", ProductType.breaker, "Автомат 1P 25А C ВА47-63", "IEK", "шт", 220, 340, 500, "MVA41-1-025"),
    ("Автоматика", ProductType.breaker, "Автомат 1P 32А C ВА47-63", "IEK", "шт", 250, 380, 560, "MVA41-1-032"),
    ("Автоматика", ProductType.breaker, "Автомат 1P 16А C S201", "ABB", "шт", 450, 720, 1100, "S201-C16"),
    ("Автоматика", ProductType.rcd, "УЗО 2P 40А 30мА тип AC", "IEK", "шт", 900, 1400, 2200, "MDV10-2"),
    ("Автоматика", ProductType.rcd, "УЗО 2P 40А 30мА тип A City9", "Schneider", "шт", 1800, 2800, 4200, "A9Z21440"),
    ("Автоматика", ProductType.relay, "Реле напряжения РН-113", "Digitop", "шт", 1200, 1800, 2800, "RN113"),
    ("Автоматика", ProductType.relay, "Реле напряжения VP-63A", "ZUBR", "шт", 2200, 3400, 4800, "VP63"),
    # Щиты
    ("Щиты", ProductType.panel, "Щит ЩРн-П 12 мод. IP41", "IEK", "шт", 1200, 1900, 3200, "MKP12"),
    ("Щиты", ProductType.panel, "Щит ЩРн-П 18 мод. IP41", "IEK", "шт", 1600, 2500, 4000, "MKP18"),
    ("Щиты", ProductType.panel, "Щит ЩРн-П 24 мод. IP41", "IEK", "шт", 2100, 3400, 5200, "MKP24"),
    ("Щиты", ProductType.panel, "Щит ЩРн-П 36 мод. IP41", "IEK", "шт", 3200, 4900, 7500, "MKP36"),
    # Расходники
    ("Расходники", ProductType.conduit, "Гофра ПВХ d16 легкая", "ДКС", "м", 12, 18, 28, "G16"),
    ("Расходники", ProductType.conduit, "Гофра ПВХ d20 легкая", "ДКС", "м", 15, 25, 38, "G20"),
    ("Расходники", ProductType.conduit, "Гофра ПВХ d25 легкая", "ДКС", "м", 22, 35, 52, "G25"),
    ("Расходники", ProductType.junction_box, "Распредкоробка 80×80×40", "IEK", "шт", 28, 42, 65, "UKF08"),
    ("Расходники", ProductType.junction_box, "Распредкоробка 100×100×50", "IEK", "шт", 45, 68, 95, "UKF10"),
    ("Расходники", ProductType.consumable, "Изолента ПВХ 15м", "3M", "шт", 40, 70, 110, "ISO15"),
    # Клеммы (щит + распредкоробки / розетки)
    ("Клеммы и оконечивание", ProductType.terminal, "Клемма WAGO 221-413 (3 пр.)", "WAGO", "шт", 25, 40, 65, "221413"),
    ("Клеммы и оконечивание", ProductType.terminal, "Клемма WAGO 221-415 (5 пр.)", "WAGO", "шт", 35, 55, 85, "221415"),
    ("Клеммы и оконечивание", ProductType.terminal, "Клемма WAGO 221-412 (2 пр.)", "WAGO", "шт", 18, 30, 48, "221412"),
    ("Клеммы и оконечивание", ProductType.terminal, "Клемма винтовая на DIN 2,5 мм²", "IEK", "шт", 45, 70, 110, "YND25"),
    ("Клеммы и оконечивание", ProductType.terminal, "Клемма винтовая на DIN 4 мм²", "IEK", "шт", 55, 85, 130, "YND40"),
    ("Клеммы и оконечивание", ProductType.terminal, "Шина N на DIN 8 отв.", "IEK", "шт", 80, 120, 180, "YNN10"),
    ("Клеммы и оконечивание", ProductType.terminal, "Шина PE на DIN 8 отв.", "IEK", "шт", 80, 120, 180, "YNN10-PE"),
    ("Клеммы и оконечивание", ProductType.terminal, "Клеммник в подрозетник 3×2,5", "WAGO", "шт", 22, 35, 55, "2773-403"),
    # Оконечивание
    ("Клеммы и оконечивание", ProductType.ferrule, "НШВИ 0,75-8 (оранж.)", "КВТ", "шт", 1.2, 2.0, 3.5, "NSHVI075"),
    ("Клеммы и оконечивание", ProductType.ferrule, "НШВИ 1,0-8 (красный)", "КВТ", "шт", 1.3, 2.2, 3.8, "NSHVI10"),
    ("Клеммы и оконечивание", ProductType.ferrule, "НШВИ 1,5-8 (чёрный)", "КВТ", "шт", 1.5, 2.5, 4.2, "NSHVI15"),
    ("Клеммы и оконечивание", ProductType.ferrule, "НШВИ 2,5-8 (синий)", "КВТ", "шт", 1.8, 3.0, 5.0, "NSHVI25"),
    ("Клеммы и оконечивание", ProductType.ferrule, "НШВИ 4,0-10 (серый)", "КВТ", "шт", 2.5, 4.0, 6.5, "NSHVI40"),
    ("Клеммы и оконечивание", ProductType.ferrule, "НШВИ 6,0-12 (жёлтый)", "КВТ", "шт", 3.5, 5.5, 9.0, "NSHVI60"),
    ("Клеммы и оконечивание", ProductType.ferrule, "Наконечник кольцевой М4 1,5", "КВТ", "шт", 2.0, 3.5, 5.5, "NKI15-M4"),
    ("Клеммы и оконечивание", ProductType.ferrule, "Наконечник кольцевой М5 2,5", "КВТ", "шт", 2.5, 4.0, 6.5, "NKI25-M5"),
    # ── Слаботочка (цены ориентир ЭТМ) ──────────────────────────────────────
    # Витая пара
    ("Слаботочка · кабель", ProductType.lan_cable, "Кабель UTP Cat5e 4×2×0,52 PVC серый", "Hyperline", "м", 12, 18, 28, "UTP5E-C"),
    ("Слаботочка · кабель", ProductType.lan_cable, "Кабель UTP Cat5e 4×2×0,51 PVC", "LANMASTER", "м", 10, 15, 24, "TWT-5EUTP"),
    ("Слаботочка · кабель", ProductType.lan_cable, "Кабель UTP Cat6 4×2×0,57 PVC", "Hyperline", "м", 22, 32, 48, "UTP6-C"),
    ("Слаботочка · кабель", ProductType.lan_cable, "Кабель FTP Cat5e 4×2×0,51 PVC экранир.", "LANMASTER", "м", 18, 28, 42, "TWT-5EFTP"),
    ("Слаботочка · кабель", ProductType.lan_cable, "Кабель FTP Cat6 4×2×0,57 PVC", "Hyperline", "м", 35, 52, 78, "FTP6-C"),
    ("Слаботочка · кабель", ProductType.lan_cable, "Кабель UTP Cat5e наружный с тросом", "Hyperline", "м", 28, 42, 65, "UTP5E-OUT"),
    ("Слаботочка · кабель", ProductType.lan_cable, "Патч-корд UTP Cat5e 1 м серый", "Hyperline", "шт", 45, 70, 110, "PC5E-1M"),
    ("Слаботочка · кабель", ProductType.lan_cable, "Патч-корд UTP Cat5e 3 м серый", "Hyperline", "шт", 80, 120, 180, "PC5E-3M"),
    ("Слаботочка · кабель", ProductType.lan_cable, "Патч-корд UTP Cat6 1 м", "LANMASTER", "шт", 70, 110, 165, "PC6-1M"),
    ("Слаботочка · кабель", ProductType.lan_cable, "Патч-корд UTP Cat6 3 м", "LANMASTER", "шт", 120, 180, 270, "PC6-3M"),
    # Оптика
    ("Слаботочка · оптика", ProductType.fiber, "Кабель оптический DROP 1 волокно G.657A1", "Hyperline", "м", 8, 12, 20, "DROP-1F"),
    ("Слаботочка · оптика", ProductType.fiber, "Кабель оптический DROP 2 волокна", "Hyperline", "м", 12, 18, 28, "DROP-2F"),
    ("Слаботочка · оптика", ProductType.fiber, "Кабель оптический ДПС 4 волокна", "Инкотекс", "м", 18, 28, 45, "DPS-4F"),
    ("Слаботочка · оптика", ProductType.fiber, "Патч-корд оптический SC/UPC–SC/UPC SM 3 м", "Hyperline", "шт", 180, 280, 420, "PC-SCSC-3"),
    ("Слаботочка · оптика", ProductType.fiber, "Патч-корд оптический LC/UPC–LC/UPC SM 3 м", "Hyperline", "шт", 220, 340, 520, "PC-LCLC-3"),
    ("Слаботочка · оптика", ProductType.fiber, "Пигтейл SC/UPC SM 1,5 м", "Hyperline", "шт", 90, 140, 220, "PT-SC-15"),
    ("Слаботочка · оптика", ProductType.fiber, "Пигтейл LC/UPC SM 1,5 м", "Hyperline", "шт", 110, 170, 260, "PT-LC-15"),
    ("Слаботочка · оптика", ProductType.fiber, "Муфта оптическая тупиковая 24 волокна", "Связьстройдеталь", "шт", 2800, 4200, 6500, "MOG-24"),
    ("Слаботочка · оптика", ProductType.fiber, "Кросс оптический настенный 8 портов SC", "Hyperline", "шт", 1200, 1900, 2900, "FOC-8SC"),
    ("Слаботочка · оптика", ProductType.fiber, "Сплиттер PLC 1×8 SC/APC", "Hyperline", "шт", 450, 700, 1100, "SPL-1x8"),
    # Коннекторы
    ("Слаботочка · коннекторы", ProductType.connector, "Коннектор RJ-45 Cat5e (уп. 100 шт)", "Hyperline", "уп", 280, 420, 650, "RJ45-5E-100"),
    ("Слаботочка · коннекторы", ProductType.connector, "Коннектор RJ-45 Cat6 экранир. (уп. 50 шт)", "Hyperline", "уп", 350, 520, 800, "RJ45-6S-50"),
    ("Слаботочка · коннекторы", ProductType.connector, "Коннектор RJ-45 Cat5e (1 шт)", "LANMASTER", "шт", 4, 7, 12, "RJ45-5E-1"),
    ("Слаботочка · коннекторы", ProductType.connector, "Колпачок для RJ-45 серый (уп. 100)", "Hyperline", "уп", 120, 180, 280, "BOOT-GY-100"),
    ("Слаботочка · коннекторы", ProductType.connector, "Коннектор SC/UPC SM", "Hyperline", "шт", 35, 55, 85, "CON-SC-UPC"),
    ("Слаботочка · коннекторы", ProductType.connector, "Коннектор LC/UPC SM", "Hyperline", "шт", 45, 70, 110, "CON-LC-UPC"),
    ("Слаботочка · коннекторы", ProductType.connector, "Адаптер SC/SC SM simplex", "Hyperline", "шт", 40, 65, 100, "ADP-SCSC"),
    ("Слаботочка · коннекторы", ProductType.connector, "Адаптер LC/LC SM duplex", "Hyperline", "шт", 70, 110, 170, "ADP-LCLC"),
    ("Слаботочка · коннекторы", ProductType.connector, "Кримпер RJ-45 HT-568R", "Hyperline", "шт", 900, 1400, 2200, "HT568R"),
    ("Слаботочка · коннекторы", ProductType.connector, "Тестер кабельный RJ-45/RJ-11", "LANMASTER", "шт", 450, 700, 1100, "CT-NET"),
    # Патч-панели и keystone
    ("Слаботочка · панели", ProductType.patch_panel, "Патч-панель 19\" 24 порта Cat5e UTP 1U", "Hyperline", "шт", 2200, 3400, 5200, "PP24-5E"),
    ("Слаботочка · панели", ProductType.patch_panel, "Патч-панель 19\" 24 порта Cat6 UTP 1U", "Hyperline", "шт", 3200, 4900, 7500, "PP24-6"),
    ("Слаботочка · панели", ProductType.patch_panel, "Патч-панель 19\" 48 портов Cat5e UTP 2U", "LANMASTER", "шт", 4500, 6800, 9800, "PP48-5E"),
    ("Слаботочка · панели", ProductType.patch_panel, "Патч-панель наборная 24 порта 1U", "Hyperline", "шт", 1800, 2800, 4200, "PP24-EMPTY"),
    ("Слаботочка · панели", ProductType.patch_panel, "Органайзер кабельный 19\" 1U с крышкой", "Hyperline", "шт", 700, 1100, 1700, "CM-1U"),
    ("Слаботочка · панели", ProductType.keystone, "Модуль Keystone RJ-45 Cat5e UTP", "Hyperline", "шт", 55, 85, 130, "KJ-5E"),
    ("Слаботочка · панели", ProductType.keystone, "Модуль Keystone RJ-45 Cat6 UTP", "Hyperline", "шт", 80, 120, 190, "KJ-6"),
    ("Слаботочка · панели", ProductType.keystone, "Модуль Keystone RJ-45 Cat6 FTP", "Hyperline", "шт", 120, 180, 280, "KJ-6F"),
    ("Слаботочка · панели", ProductType.keystone, "Розетка настенная 1×RJ-45 Cat5e", "Hyperline", "шт", 140, 220, 340, "WR-1X5E"),
    ("Слаботочка · панели", ProductType.keystone, "Розетка настенная 2×RJ-45 Cat5e", "Hyperline", "шт", 220, 340, 520, "WR-2X5E"),
    ("Слаботочка · панели", ProductType.keystone, "Рамка 2 модуля AtlasDesign (для Keystone)", "Schneider", "шт", 180, 280, 420, "ATN000202"),
    # Шкафы / стойки
    ("Слаботочка · шкафы", ProductType.rack, "Шкаф телеком. настенный 6U 600×450", "ЦМО", "шт", 6500, 9800, 14500, "ШРН-6"),
    ("Слаботочка · шкафы", ProductType.rack, "Шкаф телеком. настенный 9U 600×450", "ЦМО", "шт", 8200, 12500, 18500, "ШРН-9"),
    ("Слаботочка · шкафы", ProductType.rack, "Шкаф телеком. напольный 22U 600×600", "ЦМО", "шт", 22000, 34000, 52000, "ШТК-22"),
    ("Слаботочка · шкафы", ProductType.rack, "Шкаф телеком. напольный 42U 600×800", "ЦМО", "шт", 38000, 58000, 85000, "ШТК-42"),
    ("Слаботочка · шкафы", ProductType.rack, "Полка 19\" 1U перфорированная", "ЦМО", "шт", 900, 1400, 2200, "ПФ-1U"),
    ("Слаботочка · шкафы", ProductType.rack, "Блок розеток 19\" 8×Schuko с выключателем", "ЦМО", "шт", 1800, 2800, 4200, "БР-8"),
    ("Слаботочка · шкафы", ProductType.rack, "Вентиляторный блок 19\" 2 вентилятора", "ЦМО", "шт", 2200, 3400, 5200, "ВБ-2"),
    ("Слаботочка · шкафы", ProductType.rack, "Шкаф телеком. настенный 12U 600×450", "ЦМО", "шт", 9800, 15000, 22000, "ШРН-12"),
    ("Слаботочка · шкафы", ProductType.rack, "Шкаф телеком. настенный 15U 600×450", "ЦМО", "шт", 11500, 17500, 26000, "ШРН-15"),
    ("Слаботочка · оптика", ProductType.fiber, "Кросс оптический 19\" 1U на 8 портов SC", "Hyperline", "шт", 1700, 2600, 3900, "ODF-8"),
    # Активное сетевое оборудование: характеристики (порты, PoE, высота) — в app/services/racks.EQUIP
    ("Слаботочка · активное", ProductType.net_switch, "Коммутатор неуправляемый 8×1G", "TP-Link", "шт", 1900, 2400, 3300, "TL-SG108"),
    ("Слаботочка · активное", ProductType.net_switch, "Коммутатор управляемый 24×1G + 4×SFP 1U", "TP-Link", "шт", 17000, 21000, 28000, "TL-SG3428"),
    ("Слаботочка · активное", ProductType.net_switch, "Коммутатор управляемый 48×1G + 4×SFP+ 1U", "TP-Link", "шт", 39000, 48000, 64000, "TL-SG3452X"),
    ("Слаботочка · активное", ProductType.net_switch, "Коммутатор PoE+ 8×1G PoE + 1×1G + 1×SFP", "TP-Link", "шт", 7900, 9800, 13000, "TL-SG1210P"),
    ("Слаботочка · активное", ProductType.net_switch, "Коммутатор PoE+ 16×1G PoE + 2×SFP 1U", "TP-Link", "шт", 22000, 27000, 36000, "TL-SG2218P"),
    ("Слаботочка · активное", ProductType.net_switch, "Коммутатор PoE+ 24×1G PoE + 4×SFP 1U", "TP-Link", "шт", 34000, 42000, 56000, "TL-SG3428MP"),
    ("Слаботочка · активное", ProductType.router, "Роутер Wi-Fi для квартиры / дома", "Keenetic", "шт", 7900, 9800, 13000, "KN-1812"),
    ("Слаботочка · активное", ProductType.router, "Маршрутизатор 7×1G + 1×2,5G + 1×SFP+ 1U", "MikroTik", "шт", 11000, 13500, 18000, "RB5009"),
    ("Слаботочка · активное", ProductType.router, "Контроллер точек доступа", "TP-Link", "шт", 11000, 13500, 18000, "OC200"),
    ("Слаботочка · активное", ProductType.nvr, "Видеорегистратор IP 8 каналов", "Hikvision", "шт", 11000, 13500, 18000, "DS-7608NI"),
    ("Слаботочка · активное", ProductType.nvr, "Видеорегистратор IP 16 каналов", "Hikvision", "шт", 19500, 24000, 32000, "DS-7616NI"),
    ("Слаботочка · активное", ProductType.nvr, "Видеорегистратор IP 32 канала", "Hikvision", "шт", 39000, 48000, 64000, "DS-7732NI"),
    ("Слаботочка · активное", ProductType.ups, "ИБП 650 ВА", "", "шт", 5500, 6800, 9000, "BACK-650"),
    ("Слаботочка · активное", ProductType.ups, "ИБП 1000 ВА для шкафа 2U", "", "шт", 17000, 21000, 28000, "SMART-1000R"),
    ("Слаботочка · активное", ProductType.ups, "ИБП 2000 ВА для шкафа 2U", "", "шт", 34000, 42000, 56000, "SMART-2000R"),
]


def seed_etm_catalog(db) -> int:
    """Добавляет позиции ЭТМ-стиля и проставляет product_type.

    Идемпотентно: при каждом старте досоздаёт категорию «Клеммы и оконечивание»
    и недостающие позиции (клеммы / НШВИ).
    """
    cat_map: dict[str, int] = {}
    for name, order in [
        ("Розетки", 1),
        ("Выключатели", 2),
        ("Свет и лампы", 3),
        ("Кабель и провод", 4),
        ("Автоматика", 5),
        ("Щиты", 6),
        ("Расходники", 7),
        ("Клеммы и оконечивание", 8),
        ("Слаботочка · кабель", 9),
        ("Слаботочка · оптика", 10),
        ("Слаботочка · коннекторы", 11),
        ("Слаботочка · панели", 12),
        ("Слаботочка · шкафы", 13),
        ("Слаботочка · активное", 14),
        ("Слаботочка · коммутаторы", 15),
    ]:
        c = db.query(MaterialCategory).filter(MaterialCategory.name == name).first()
        if not c:
            c = MaterialCategory(name=name, sort_order=order)
            db.add(c)
            db.flush()
        elif c.sort_order != order:
            c.sort_order = order
        cat_map[name] = c.id

    terminals_cat = cat_map["Клеммы и оконечивание"]

    # Старые WAGO / клеммы / НШВИ из «расходников» → раздел клемм
    legacy = (
        db.query(Material)
        .filter(
            (Material.name.ilike("%WAGO%"))
            | (Material.name.ilike("%клемм%"))
            | (Material.name.ilike("%НШВИ%"))
            | (Material.name.ilike("%наконечник%"))
            | (Material.product_type.in_(["terminal", "ferrule"]))
        )
        .all()
    )
    for m in legacy:
        name_l = (m.name or "").lower()
        if "ншви" in name_l or "наконечник" in name_l or m.product_type == ProductType.ferrule.value:
            m.product_type = ProductType.ferrule.value
        else:
            m.product_type = ProductType.terminal.value
        m.category_id = terminals_cat
        if m.name == "Клеммы WAGO 221-413":
            m.name = "Клемма WAGO 221-413 (3 пр.)"

    added = 0
    from app.services.catalog_seed_lanset import LANSET
    from app.services.catalog_seed_net import seed_rows

    lanset = [(folder, ProductType(pt), name, brand or None, unit, price, price, price, None)
              for folder, pt, name, brand, unit, price, _url, _pack in LANSET]
    for cat_name, ptype, name, brand, unit, pb, ps, pp, sku in [*ETM_SEED, *seed_rows(), *lanset]:
        exists = (
            db.query(Material)
            .filter(Material.name == name, Material.brand == brand)
            .first()
        )
        if not exists and sku:
            # позиция с этим артикулом уже есть (переименована пользователем) — не дублируем
            if db.query(Material).filter(Material.sku == sku).first():
                continue
        if exists:
            exists.product_type = ptype.value
            exists.sku = exists.sku or sku
            exists.category_id = cat_map[cat_name]
            continue
        db.add(
            Material(
                category_id=cat_map[cat_name],
                product_type=ptype.value,
                name=name,
                brand=brand,
                unit=unit,
                price_budget=pb,
                price_standard=ps,
                price_premium=pp,
                sku=sku,
            )
        )
        added += 1
    return added
