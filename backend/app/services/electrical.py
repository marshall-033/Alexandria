"""Расчёт нагрузки, щитка и кабельного журнала."""

import re
from dataclasses import dataclass

from app.models.models import Consumer, ConsumerType, Project, Room, Tier

# Мощность по умолчанию (Вт)
DEFAULT_POWER = {
    ConsumerType.outlet: 350,
    ConsumerType.switch: 0,
    ConsumerType.light: 60,
    ConsumerType.appliance: 2000,
    ConsumerType.breaker: 0,
    ConsumerType.lan: 0,
    ConsumerType.camera: 7,  # питание по PoE
    ConsumerType.wifi: 12,  # питание по PoE
    ConsumerType.access: 30,  # замок и считыватель от блока питания 12 В
}

# Слаботочные точки: кабель — витая пара, в силовой щит не идут
WEAK_TYPES = frozenset({ConsumerType.lan, ConsumerType.camera, ConsumerType.wifi, ConsumerType.access})
# обозначение слаботочной линии в журнале — по системе (вместо силового «QS»)
WEAK_SYSTEM = {
    ConsumerType.lan: "ЛВС",
    ConsumerType.wifi: "ЛВС",
    ConsumerType.camera: "ВН",
    ConsumerType.access: "СКУД",
}

# Коэффициент одновременности
DIVERSITY = {
    ConsumerType.outlet: 0.7,
    ConsumerType.light: 0.8,
    ConsumerType.appliance: 1.0,
    ConsumerType.switch: 0,
    ConsumerType.breaker: 0,
    ConsumerType.lan: 0,
    ConsumerType.camera: 0,
    ConsumerType.wifi: 0,
    ConsumerType.access: 0,
}

# Шаблоны комнат
ROOM_TEMPLATES = {
    "studio": [
        ("Прихожая", 8),
        ("Комната", 25),
        ("Кухня", 12),
        ("С/у", 4),
    ],
    "1room": [
        ("Прихожая", 6),
        ("Комната", 18),
        ("Кухня", 10),
        ("С/у", 4),
        ("Балкон", 5),
    ],
    "2room": [
        ("Прихожая", 8),
        ("Гостиная", 20),
        ("Спальня", 14),
        ("Кухня", 12),
        ("С/у", 5),
        ("Балкон", 5),
    ],
    "3room": [
        ("Прихожая", 10),
        ("Гостиная", 22),
        ("Спальня 1", 16),
        ("Спальня 2", 12),
        ("Кухня", 14),
        ("С/у", 5),
        ("Балкон", 6),
    ],
    "house": [
        ("Прихожая", 12),
        ("Гостиная", 30),
        ("Кухня", 18),
        ("Спальня 1", 18),
        ("Спальня 2", 14),
        ("Спальня 3", 12),
        ("С/у 1", 6),
        ("С/у 2", 4),
        ("Котельная", 8),
        ("Гараж", 20),
    ],
    # Коммерческие объекты
    "office": [
        ("Приёмная", 15),
        ("Кабинет 1", 18),
        ("Кабинет 2", 18),
        ("Переговорная", 20),
        ("Кухня персонала", 8),
        ("Серверная", 6),
        ("С/у", 4),
    ],
    "shop": [
        ("Торговый зал", 80),
        ("Склад", 25),
        ("Подсобное помещение", 8),
        ("С/у", 4),
    ],
    "cafe": [
        ("Зал", 60),
        ("Горячий цех", 25),
        ("Моечная", 8),
        ("Склад", 10),
        ("С/у 1", 4),
        ("С/у 2", 4),
    ],
    "warehouse": [
        ("Складское помещение", 300),
        ("Офис склада", 20),
        ("Бытовая", 12),
        ("С/у", 4),
    ],
}

# Точки по умолчанию для комнаты
DEFAULT_CONSUMERS = {
    "Прихожая": [
        (ConsumerType.light, "Освещение", 60, 1),
        (ConsumerType.outlet, "Розетки", 350, 2),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Комната": [
        (ConsumerType.light, "Освещение", 60, 2),
        (ConsumerType.outlet, "Розетки", 350, 4),
        (ConsumerType.switch, "Выключатель", 0, 2),
    ],
    "Гостиная": [
        (ConsumerType.light, "Освещение", 60, 3),
        (ConsumerType.outlet, "Розетки", 350, 6),
        (ConsumerType.switch, "Выключатель", 0, 2),
    ],
    "Спальня": [
        (ConsumerType.light, "Освещение", 60, 2),
        (ConsumerType.outlet, "Розетки", 350, 4),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Спальня 1": [
        (ConsumerType.light, "Освещение", 60, 2),
        (ConsumerType.outlet, "Розетки", 350, 4),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Спальня 2": [
        (ConsumerType.light, "Освещение", 60, 2),
        (ConsumerType.outlet, "Розетки", 350, 3),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Спальня 3": [
        (ConsumerType.light, "Освещение", 60, 1),
        (ConsumerType.outlet, "Розетки", 350, 3),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Кухня": [
        (ConsumerType.light, "Освещение", 60, 2),
        (ConsumerType.outlet, "Розетки", 350, 6),
        (ConsumerType.appliance, "Плита", 7000, 1),
        (ConsumerType.appliance, "Вытяжка", 200, 1),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "С/у": [
        (ConsumerType.light, "Освещение", 60, 1),
        (ConsumerType.outlet, "Розетка", 350, 1),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "С/у 1": [
        (ConsumerType.light, "Освещение", 60, 1),
        (ConsumerType.outlet, "Розетка", 350, 1),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "С/у 2": [
        (ConsumerType.light, "Освещение", 60, 1),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Балкон": [
        (ConsumerType.light, "Освещение", 60, 1),
        (ConsumerType.outlet, "Розетка", 350, 1),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Котельная": [
        (ConsumerType.light, "Освещение", 60, 1),
        (ConsumerType.outlet, "Розетки", 350, 2),
        (ConsumerType.appliance, "Котёл", 1500, 1),
    ],
    "Гараж": [
        (ConsumerType.light, "Освещение", 60, 2),
        (ConsumerType.outlet, "Розетки", 350, 4),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    # Коммерческие помещения
    "Приёмная": [
        (ConsumerType.light, "Освещение", 40, 4),
        (ConsumerType.outlet, "Розетки", 350, 4),
        (ConsumerType.lan, "Розетка RJ-45", 0, 2),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Кабинет 1": [
        (ConsumerType.light, "Освещение", 40, 4),
        (ConsumerType.outlet, "Розетки рабочих мест", 350, 6),
        (ConsumerType.lan, "Розетка RJ-45", 0, 4),
        (ConsumerType.appliance, "Кондиционер", 1500, 1),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Кабинет 2": [
        (ConsumerType.light, "Освещение", 40, 4),
        (ConsumerType.outlet, "Розетки рабочих мест", 350, 6),
        (ConsumerType.lan, "Розетка RJ-45", 0, 4),
        (ConsumerType.appliance, "Кондиционер", 1500, 1),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Переговорная": [
        (ConsumerType.light, "Освещение", 40, 6),
        (ConsumerType.outlet, "Розетки", 350, 4),
        (ConsumerType.lan, "Розетка RJ-45", 0, 2),
        (ConsumerType.appliance, "Кондиционер", 1500, 1),
        (ConsumerType.switch, "Выключатель", 0, 2),
    ],
    "Кухня персонала": [
        (ConsumerType.light, "Освещение", 40, 2),
        (ConsumerType.outlet, "Розетки", 350, 4),
        (ConsumerType.appliance, "Чайник / микроволновка", 2000, 1),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Серверная": [
        (ConsumerType.light, "Освещение", 40, 1),
        (ConsumerType.outlet, "Розетки 19\" стойки", 350, 4),
        (ConsumerType.appliance, "ИБП", 3000, 1),
        (ConsumerType.appliance, "Кондиционер", 1500, 1),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Торговый зал": [
        (ConsumerType.light, "Освещение", 40, 16),
        (ConsumerType.outlet, "Розетки", 350, 8),
        (ConsumerType.appliance, "Холодильная витрина", 1500, 2),
        (ConsumerType.appliance, "Кассовое место", 500, 2),
        (ConsumerType.appliance, "Кондиционер", 2500, 2),
        (ConsumerType.lan, "Розетка RJ-45", 0, 4),
        (ConsumerType.switch, "Выключатель", 0, 3),
    ],
    "Склад": [
        (ConsumerType.light, "Освещение", 40, 4),
        (ConsumerType.outlet, "Розетки", 350, 2),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Подсобное помещение": [
        (ConsumerType.light, "Освещение", 40, 1),
        (ConsumerType.outlet, "Розетки", 350, 2),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Зал": [
        (ConsumerType.light, "Освещение", 40, 12),
        (ConsumerType.outlet, "Розетки", 350, 6),
        (ConsumerType.appliance, "Кондиционер", 2500, 2),
        (ConsumerType.appliance, "Барная стойка", 3000, 1),
        (ConsumerType.switch, "Выключатель", 0, 3),
    ],
    "Горячий цех": [
        (ConsumerType.light, "Освещение", 40, 6),
        (ConsumerType.outlet, "Розетки", 350, 6),
        (ConsumerType.appliance, "Электроплита 380 В", 12000, 1),
        (ConsumerType.appliance, "Пароконвектомат", 9000, 1),
        (ConsumerType.appliance, "Вытяжной зонт", 1500, 1),
        (ConsumerType.appliance, "Холодильный шкаф", 800, 2),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Моечная": [
        (ConsumerType.light, "Освещение", 40, 2),
        (ConsumerType.outlet, "Розетки", 350, 2),
        (ConsumerType.appliance, "Посудомоечная машина", 7000, 1),
        (ConsumerType.appliance, "Водонагреватель", 3000, 1),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Складское помещение": [
        (ConsumerType.light, "Освещение", 150, 20),
        (ConsumerType.outlet, "Розетки", 350, 6),
        (ConsumerType.appliance, "Ворота", 750, 1),
        (ConsumerType.appliance, "Зарядка погрузчика", 3000, 1),
        (ConsumerType.switch, "Выключатель", 0, 2),
    ],
    "Офис склада": [
        (ConsumerType.light, "Освещение", 40, 4),
        (ConsumerType.outlet, "Розетки", 350, 4),
        (ConsumerType.lan, "Розетка RJ-45", 0, 2),
        (ConsumerType.appliance, "Кондиционер", 1500, 1),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
    "Бытовая": [
        (ConsumerType.light, "Освещение", 40, 2),
        (ConsumerType.outlet, "Розетки", 350, 3),
        (ConsumerType.appliance, "Водонагреватель", 2000, 1),
        (ConsumerType.switch, "Выключатель", 0, 1),
    ],
}


WEAK_POINT_LABELS = {
    ConsumerType.lan: "Розетка RJ-45",
    ConsumerType.camera: "IP-камера",
    ConsumerType.wifi: "Точка доступа Wi-Fi",
    ConsumerType.access: "Дверь СКУД",
}

L, CAM, WIFI, ACS = ConsumerType.lan, ConsumerType.camera, ConsumerType.wifi, ConsumerType.access

# Шаблоны направления «Сетевая инфраструктура»: (помещение, площадь, точки)
NETWORK_TEMPLATES: dict[str, list[tuple[str, float, list[tuple[ConsumerType, str, int, int]]]]] = {
    "net_office": [
        ("Open space", 60, [(L, "Розетка RJ-45 (рабочие места)", 0, 12), (WIFI, "Точка доступа Wi-Fi", 12, 2), (CAM, "IP-камера купольная", 7, 2)]),
        ("Кабинет руководителя", 18, [(L, "Розетка RJ-45", 0, 4), (WIFI, "Точка доступа Wi-Fi", 12, 1)]),
        ("Переговорная", 20, [(L, "Розетка RJ-45", 0, 4), (L, "Розетка RJ-45 (ТВ / проектор)", 0, 2)]),
        ("Приёмная и вход", 12, [(L, "Розетка RJ-45", 0, 2), (CAM, "IP-камера купольная", 7, 1), (ACS, "Входная дверь", 30, 1)]),
        ("Коридор", 15, [(CAM, "IP-камера купольная", 7, 2)]),
        ("Серверная", 6, [(L, "Розетка RJ-45 (ввод провайдера)", 0, 2), (ACS, "Дверь серверной", 30, 1)]),
    ],
    "net_shop": [
        ("Торговый зал", 80, [(L, "Розетка RJ-45 (кассы, терминалы)", 0, 4), (WIFI, "Точка доступа Wi-Fi", 12, 1), (CAM, "IP-камера купольная", 7, 6)]),
        ("Кассовая зона", 10, [(CAM, "IP-камера над кассой", 7, 2), (L, "Розетка RJ-45", 0, 2)]),
        ("Склад", 25, [(L, "Розетка RJ-45", 0, 1), (CAM, "IP-камера купольная", 7, 2)]),
        ("Вход и фасад (улица)", 6, [(CAM, "IP-камера уличная", 7, 2), (ACS, "Служебный вход", 30, 1)]),
        ("Подсобка (шкаф)", 6, [(L, "Розетка RJ-45 (ввод провайдера)", 0, 2)]),
    ],
    "net_warehouse": [
        ("Складское помещение", 300, [(WIFI, "Точка доступа Wi-Fi (ТСД)", 12, 3), (CAM, "IP-камера купольная", 7, 8), (L, "Розетка RJ-45", 0, 2)]),
        ("Офис склада", 20, [(L, "Розетка RJ-45", 0, 4), (CAM, "IP-камера купольная", 7, 1)]),
        ("Периметр (улица)", 0, [(CAM, "IP-камера уличная", 7, 6)]),
        ("КПП и ворота", 10, [(ACS, "Калитка КПП", 30, 1), (CAM, "IP-камера уличная", 7, 1), (L, "Розетка RJ-45", 0, 1)]),
        ("Серверная", 6, [(L, "Розетка RJ-45 (ввод провайдера)", 0, 2)]),
    ],
    "net_apartment": [
        ("Прихожая (слаботочный щит)", 8, [(L, "Розетка RJ-45 (роутер)", 0, 1), (WIFI, "Точка доступа Wi-Fi", 12, 1), (CAM, "IP-камера у входной двери", 7, 1)]),
        ("Гостиная", 22, [(L, "Розетка RJ-45 (ТВ)", 0, 2), (WIFI, "Точка доступа Wi-Fi", 12, 1)]),
        ("Спальня", 16, [(L, "Розетка RJ-45", 0, 1)]),
        ("Кабинет", 12, [(L, "Розетка RJ-45", 0, 2)]),
    ],
    "net_house": [
        ("Техпомещение (шкаф)", 8, [(L, "Розетка RJ-45 (ввод провайдера)", 0, 2)]),
        ("Жилые комнаты", 120, [(L, "Розетка RJ-45", 0, 6), (WIFI, "Точка доступа Wi-Fi", 12, 2)]),
        ("Периметр (улица)", 0, [(CAM, "IP-камера уличная", 7, 4), (WIFI, "Уличная точка Wi-Fi", 12, 1)]),
        ("Калитка и ворота (улица)", 0, [(ACS, "Калитка", 30, 1), (CAM, "IP-камера уличная", 7, 1)]),
        ("Гараж", 20, [(L, "Розетка RJ-45", 0, 1), (CAM, "IP-камера купольная", 7, 1)]),
    ],
    "net_server": [
        ("Серверная", 20, [(L, "Линия СКС до рабочего места (порт кросс-панели)", 0, 24), (CAM, "IP-камера купольная", 7, 1), (ACS, "Дверь серверной", 30, 1)]),
        ("Кроссовая этажа", 6, [(L, "Розетка RJ-45 (магистраль)", 0, 4), (ACS, "Дверь кроссовой", 30, 1)]),
    ],
}


@dataclass
class CableLineSpec:
    name: str
    room_id: int | None
    cable_type: str
    length_m: float
    current_a: float
    breaker_a: int
    mark_no: int = 1
    designation: str = "QF1"
    line_group: str = "power"
    routing: str = "ceiling"
    junction_refs: str | None = None
    terminal: str | None = None
    points_count: int = 1
    room_name: str = ""
    plan_line: str | None = None
    power_w: float = 0.0
    point_kind: str | None = None  # слаботочка: lan | camera | wifi | access — для шкафа и кроссировки


@dataclass
class PanelItemSpec:
    category: str
    name: str
    brand: str
    modules: int
    quantity: int
    unit_price: float
    designation: str | None = None


def calc_load_kw(rooms: list[Room]) -> float:
    total_w = 0.0
    for room in rooms:
        for c in room.consumers:
            power = c.power_w or DEFAULT_POWER.get(c.type, 0)
            div = DIVERSITY.get(c.type, 1.0)
            total_w += power * c.quantity * div
    return round(total_w / 1000, 2)


def select_main_breaker(load_kw: float) -> int:
    if load_kw <= 5:
        return 25
    if load_kw <= 7:
        return 32
    if load_kw <= 10:
        return 40
    if load_kw <= 15:
        return 50
    return 63


RCD_RATINGS = (25, 32, 40, 63, 80, 100)


def select_input_rcd(main_a: int) -> int:
    """УЗО ввода не защищено от перегрузки — его номинал не меньше вводного автомата."""
    return next((r for r in RCD_RATINGS if r >= main_a), RCD_RATINGS[-1])


def select_cable(current_a: float) -> str:
    if current_a <= 10:
        return "ВВГнг 3×1.5"
    if current_a <= 16:
        return "ВВГнг 3×2.5"
    if current_a <= 25:
        return "ВВГнг 3×4"
    return "ВВГнг 3×6"


# Ориентир допустимого длительного тока Cu (А) по сечению — для подсказки перегруза
_SECTION_AMPACITY = {
    1.5: 19,
    2.5: 27,
    4.0: 38,
    6.0: 50,
    10.0: 70,
    16.0: 95,
}

# Слаботочка / не силовой — ampacity N/A
_WEAK_CABLE_RE = re.compile(
    r"utp|s?ftp|cat\s*\.?\s*\d|cat\d|вит(?:ая|ой)?\s*пар|twisted\s*pair|\blan\b|"
    r"rj[\s\-]?45|patch[\s\-]?cord|патч[\s\-]?корд|опт(?:ик|овол)?|fiber|fibre|"
    r"sc\s*/|lc\s*/|\bdrop\b|pigtail|пигтейл",
    re.I,
)
_TRIPLE_CROSS_RE = re.compile(
    r"\d+(?:\.\d+)?\s*[x×]\s*\d+(?:\.\d+)?\s*[x×]\s*\d+",
    re.I,
)


def is_weak_or_non_power_cable(cable_type: str) -> bool:
    """UTP / витая пара / оптика / парная маркировка 4×2×0.52 — не силовые."""
    raw = cable_type or ""
    if not raw.strip():
        return False
    if len(raw) > 200:
        return True
    if _WEAK_CABLE_RE.search(raw):
        return True
    t = raw.replace(",", ".")
    if _TRIPLE_CROSS_RE.search(t):
        return True
    return False


def cable_ampacity_a(cable_type: str) -> float | None:
    """Допустимый ток по сечению из строки кабеля (ВВГнг 3×2.5 и т.п.)."""
    raw = cable_type or ""
    if not raw.strip() or len(raw) > 200:
        return None
    if is_weak_or_non_power_cable(raw):
        return None
    t = raw.replace(",", ".")
    m = re.search(r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)", t, re.I)
    if not m:
        return None
    try:
        a, b = float(m.group(1)), float(m.group(2))
    except ValueError:
        return None
    if not (a == a and b == b):  # NaN
        return None
    if a > 100 or b > 100:
        return None
    # жилы × мм² — сечение обычно второе число
    section = b if a <= 10 and 1 <= b <= 50 else (a if 1 <= a <= 50 else None)
    if section is None:
        return None
    for key, amp in _SECTION_AMPACITY.items():
        if abs(key - section) < 0.05:
            return float(amp)
    return None


def cable_load_level(cable_type: str, current_a: float, breaker_a: int = 0) -> str | None:
    """warn / danger или None, если запас в норме / слаботочка / неизвестное сечение."""
    try:
        current = float(current_a)
    except (TypeError, ValueError):
        return None
    if current != current or current <= 0:  # NaN or non-positive
        return None
    if is_weak_or_non_power_cable(cable_type):
        return None
    cap = cable_ampacity_a(cable_type)
    if not cap or cap <= 0:
        return None
    ratio = current / cap
    if ratio != ratio:  # NaN
        return None
    if ratio >= 1 or (breaker_a > 0 and breaker_a > cap):
        return "danger"
    if ratio >= 0.85:
        return "warn"
    return None


def select_breaker(consumer_type: ConsumerType, power_w: int) -> int:
    if consumer_type == ConsumerType.light:
        return 10
    if consumer_type == ConsumerType.appliance and power_w >= 5000:
        return 32
    if consumer_type == ConsumerType.appliance and power_w >= 2000:
        return 16
    return 16


def estimate_cable_length(room_area: float, routing: str = "ceiling") -> float:
    base = max(room_area * 2.5, 8)
    return round(base * (1.15 if routing == "ceiling" else 1.25), 1)


DEFAULT_CABLE_LENGTH = {
    ConsumerType.outlet: 8.0,
    ConsumerType.light: 6.0,
    ConsumerType.switch: 3.0,
    ConsumerType.appliance: 12.0,
    ConsumerType.breaker: 0.0,
    ConsumerType.lan: 25.0,
    ConsumerType.camera: 30.0,
    ConsumerType.wifi: 25.0,
    ConsumerType.access: 20.0,
}


def terminal_from_cable(cable_type: str) -> str:
    t = (cable_type or "").replace(",", ".").lower()
    if is_weak_or_non_power_cable(cable_type) or "utp" in t or "ftp" in t or "cat" in t or "вит" in t:
        if "опт" in t or "fiber" in t or "fibre" in t or "sc/" in t or "lc/" in t or "drop" in t:
            return "SC/LC"
        return "RJ-45"
    if "опт" in t or "fiber" in t or "sc/" in t or "lc/" in t or "drop" in t:
        return "SC/LC"
    if "3×1.5" in t or "3x1.5" in t:
        return "1р 1,5мм"
    if "3×4" in t or "3x4" in t or "5×4" in t:
        return "1р 4мм"
    if "3×6" in t or "3x6" in t or "5×6" in t:
        return "1р 6мм"
    if "×10" in t or "x10" in t:
        return "1р 10мм"
    return "1р 2,5мм"


def _needs_dif(room_name: str, consumer_name: str) -> bool:
    blob = f"{room_name} {consumer_name}".lower()
    if any(k in blob for k in ("санузел", "ванн", "душ")):
        return True
    return any(k in blob for k in ("стирал", "посудо", "водонагрев", "тёплый", "теплый", "ip44", "вароч"))


_CABLE_ORDER = ["ВВГнг 3×1.5", "ВВГнг 3×2.5", "ВВГнг 3×4", "ВВГнг 3×6"]
_CABLE_FOR_BREAKER = {10: "ВВГнг 3×1.5", 16: "ВВГнг 3×2.5", 20: "ВВГнг 3×2.5", 25: "ВВГнг 3×4", 32: "ВВГнг 3×6"}


def _thicker(a: str, b: str) -> str:
    ia = _CABLE_ORDER.index(a) if a in _CABLE_ORDER else 0
    ib = _CABLE_ORDER.index(b) if b in _CABLE_ORDER else 0
    return _CABLE_ORDER[max(ia, ib)]


def _plan_line_spec(line_key: str, members: list, mark: int) -> CableLineSpec | None:
    """Строка журнала для линии, проложенной по плану: длина — сумма трасс точек линии
    (включая выключатели), нагрузка — сумма точек, сечение и автомат — по линии целиком."""
    room = members[0][0]
    cons = [c for _, c in members]
    length = round(sum((c.cable_length_m or 0) * max(c.quantity, 1) for c in cons), 1)
    if length <= 0:
        return None
    loads = [c for c in cons if c.type != ConsumerType.switch]
    if not loads:
        return None
    kind = line_key.split(":", 2)[1] if ":" in line_key else ""
    main_type = (
        ConsumerType.light if kind == "light"
        else ConsumerType.appliance if kind == "appl"
        else ConsumerType.outlet
    )
    power = sum((c.power_w or DEFAULT_POWER.get(c.type, 0)) * max(c.quantity, 1) for c in loads)
    # расчётный ток линии — с коэффициентом одновременности (розетки 0,7, свет 0,8)
    current = round(max(power * DIVERSITY.get(main_type, 1.0), 60) / 220, 1)
    breaker = select_breaker(main_type, power)
    manual_cable = next((c.cable_type for c in loads if c.cable_type), None)
    # сечение — по току, но не меньше, чем требует автомат линии
    cable = manual_cable or _thicker(select_cable(current), _CABLE_FOR_BREAKER.get(breaker, "ВВГнг 3×2.5"))
    dif = any(_needs_dif(r.name, c.name or "") for r, c in members if c.type != ConsumerType.switch)
    room_names = list(dict.fromkeys(r.name for r, _ in members))
    if main_type == ConsumerType.appliance:
        title = f"{loads[0].name or 'Силовая'} — {room.name}"
    elif main_type == ConsumerType.light and len(room_names) > 1:
        # свет — одна линия на этаж; помещения линии видны на плане и в журнале по коробкам
        title = f"Освещение ({len(room_names)} пом.)"
    else:
        title = f"{'Освещение' if main_type == ConsumerType.light else 'Розетки'} — {room.name}"
    boxes: list[str] = []
    for c in cons:
        if c.junction_box and c.junction_box not in boxes:
            boxes.append(c.junction_box)
    return CableLineSpec(
        name=title,
        room_id=room.id,
        cable_type=cable,
        length_m=length,
        current_a=current,
        breaker_a=breaker,
        mark_no=mark,
        designation=f"QD{mark}" if dif else f"QF{mark}",
        line_group="lighting" if main_type == ConsumerType.light else "power",
        routing="ceiling",
        junction_refs=", ".join(sorted(boxes, key=lambda b: int(b.rsplit("-", 1)[-1]) if b.rsplit("-", 1)[-1].isdigit() else 0)) or None,
        terminal=terminal_from_cable(cable),
        points_count=sum(max(c.quantity, 1) for c in loads),
        room_name=room.name,
        plan_line=line_key,
        power_w=float(power),
    )


def build_cable_journal(project: Project, rooms: list[Room]) -> list[CableLineSpec]:
    """Линии со сквозной маркировкой (mark_no = бирка в журнале и на схеме)."""
    lines: list[CableLineSpec] = []
    mark = 1
    # коробки по плану («РК-n» у точек) — свои номера; прочие точки нумеруются после них
    plan_nums = [
        int(c.junction_box.split("-")[-1])
        for room in rooms for c in room.consumers
        if c.junction_box and c.junction_box.split("-")[-1].isdigit()
    ]
    rk_counter = max(plan_nums, default=0) + 1
    room_rk: dict[int, list[str]] = {}

    for room in sorted(rooms, key=lambda r: r.sort_order):
        points = [
            c for c in room.consumers
            # точки плана: коробки (или их отсутствие — техника, слаботочка) задаёт трасса
            if c.type not in (ConsumerType.switch, ConsumerType.breaker) and not c.plan_id
        ]
        n_boxes = max(1, (sum(c.quantity for c in points) + 3) // 4) if points else 0
        refs = [f"РК-{rk_counter + i}" for i in range(n_boxes)]
        rk_counter += n_boxes
        if room.id is not None:
            room_rk[room.id] = refs

    # линии по плану: все точки линии (вкл. выключатели) — одна строка журнала
    plan_lines: dict[str, list[tuple[Room, Consumer]]] = {}
    for room in sorted(rooms, key=lambda r: r.sort_order):
        for c in room.consumers:
            if c.plan_line and c.type != ConsumerType.breaker:
                plan_lines.setdefault(c.plan_line, []).append((room, c))
    emitted: set[str] = set()
    qf = 1  # номер аппарата в силовом щите (QF/QD) — отдельно от бирки: слаботочка его не занимает
    weak_no: dict[str, int] = {}  # сквозная нумерация слаботочных линий по системам: ЛВС-1, ВН-1, СКУД-1

    for room in sorted(rooms, key=lambda r: r.sort_order):
        for c in room.consumers:
            if c.plan_line and c.plan_line in plan_lines and not c.plan_line.startswith("net:"):
                if c.plan_line in emitted:
                    continue
                emitted.add(c.plan_line)
                spec = _plan_line_spec(c.plan_line, plan_lines[c.plan_line], mark)
                if spec is not None:
                    spec.designation = f"{spec.designation[:2]}{qf}"
                    lines.append(spec)
                    mark += 1
                    qf += 1
                continue
            if c.type in (ConsumerType.switch, ConsumerType.breaker):
                continue
            length_one = (
                c.cable_length_m
                if c.cable_length_m and c.cable_length_m > 0
                else DEFAULT_CABLE_LENGTH.get(c.type, 8.0)
            )
            length = round(length_one * max(c.quantity, 1), 1)
            if length <= 0:
                continue
            if c.type in WEAK_TYPES:
                # СКС — «звезда»: у каждой розетки / камеры / точки свой кабель, своя бирка и свой порт в шкафу
                outdoor = any(k in f"{c.name} {room.name}".lower() for k in ("улич", "наруж", "периметр"))
                cable = c.cable_type or ("UTP Cat5e наружный" if outdoor else "UTP Cat5e 4×2×0,52")
                weak_sys = WEAK_SYSTEM.get(c.type, "ЛВС")
                qty = max(c.quantity, 1)
                base = c.name or WEAK_POINT_LABELS.get(c.type, "Слаботочка")
                for k in range(qty):
                    weak_no[weak_sys] = weak_no.get(weak_sys, 0) + 1
                    lines.append(
                        CableLineSpec(
                            name=f"{base} — {room.name}" + (f" ({k + 1} из {qty})" if qty > 1 else ""),
                            room_id=room.id,
                            cable_type=cable,
                            length_m=round(length_one, 1),
                            current_a=0.0,
                            breaker_a=0,
                            mark_no=mark,
                            designation=f"{weak_sys}-{weak_no[weak_sys]}",
                            line_group="weak",
                            routing="ceiling",
                            junction_refs=None,
                            terminal=terminal_from_cable(cable),
                            points_count=1,
                            room_name=room.name,
                            plan_line=c.plan_line if c.plan_id else None,
                            power_w=0.0,
                            point_kind=c.type.value,
                        )
                    )
                    mark += 1
                continue
            power = (c.power_w or DEFAULT_POWER.get(c.type, 0)) * c.quantity
            current = round(max(power, 60) / 220, 1)
            breaker = select_breaker(c.type, power or DEFAULT_POWER.get(c.type, 0))
            cable = c.cable_type or select_cable(current)
            line_group = "lighting" if c.type == ConsumerType.light else "power"
            designation = f"QD{qf}" if _needs_dif(room.name, c.name or "") else f"QF{qf}"
            qf += 1
            type_label = {
                ConsumerType.outlet: "Розетки",
                ConsumerType.light: "Освещение",
                ConsumerType.appliance: "Силовая",
            }.get(c.type, "Линия")
            title = f"{c.name or type_label} — {room.name}"
            refs = room_rk.get(room.id or -1) or []
            jref = None
            if c.plan_id:
                jref = c.junction_box
            elif c.type in (ConsumerType.outlet, ConsumerType.light) and refs:
                jref = f"{refs[0]}…{refs[-1]}" if len(refs) > 1 else refs[0]
            elif c.quantity > 1 and refs:
                jref = refs[0]

            lines.append(
                CableLineSpec(
                    name=title,
                    room_id=room.id,
                    cable_type=cable,
                    length_m=length,
                    current_a=current,
                    breaker_a=breaker,
                    mark_no=mark,
                    designation=designation,
                    line_group=line_group,
                    routing="ceiling",
                    junction_refs=jref,
                    terminal=terminal_from_cable(cable),
                    points_count=max(c.quantity, 1),
                    room_name=room.name,
                    plan_line=c.plan_line if c.plan_id else None,
                    power_w=float((c.power_w or DEFAULT_POWER.get(c.type, 0)) * max(c.quantity, 1)),
                )
            )
            mark += 1

    return lines


def build_panel(project: Project, rooms: list[Room], lines: list[CableLineSpec]) -> list[PanelItemSpec]:
    load_kw = calc_load_kw(rooms)
    # силовая автоматика — без слаботочки
    power_lines = [ln for ln in lines if (ln.line_group or "power") != "weak"]
    tier_prices = {
        Tier.budget: {
            "main": 850, "rcd": 1200, "relay": 900, "breaker": 280, "dif": 900,
            "panel": {12: 1500, 18: 2200, 24: 2800, 36: 4200, 48: 5500},
        },
        Tier.standard: {
            "main": 1400, "rcd": 2200, "relay": 1500, "breaker": 450, "dif": 1600,
            "panel": {12: 2800, 18: 3500, 24: 4200, 36: 6500, 48: 8200},
        },
        Tier.premium: {
            "main": 2800, "rcd": 4500, "relay": 3200, "breaker": 850, "dif": 3200,
            "panel": {12: 5500, 18: 7200, 24: 8000, 36: 12000, 48: 15000},
        },
    }
    p = tier_prices.get(project.tier, tier_prices[Tier.standard])

    dif_count = sum(1 for ln in power_lines if (ln.designation or "").startswith("QD"))
    qf_count = len(power_lines)

    if getattr(project, "panel_auto", True):
        main_a = select_main_breaker(load_kw)
        breaker_count = max(qf_count, 1)
        rcd_count = 1
        relay_count = 1
        modules_needed = 2 + rcd_count * 2 + relay_count * 2 + (qf_count - dif_count) + dif_count * 2
        panel_modules = 48
        for size in (12, 18, 24, 36, 48):
            if modules_needed <= size:
                panel_modules = size
                break
        project.main_breaker_a = main_a
        project.breaker_count = breaker_count
        project.rcd_count = rcd_count
        project.relay_count = relay_count
        project.panel_modules = panel_modules
    else:
        main_a = project.main_breaker_a or select_main_breaker(load_kw)
        breaker_count = project.breaker_count if project.breaker_count is not None else max(qf_count, 1)
        rcd_count = project.rcd_count if project.rcd_count is not None else 1
        relay_count = project.relay_count if project.relay_count is not None else 1
        panel_modules = project.panel_modules or 18

    panel_price = p["panel"].get(panel_modules, p["panel"].get(24, 4200))

    items = [
        PanelItemSpec("Корпус", f"Щит {panel_modules} мод.", "IEK", panel_modules, 1, panel_price),
        PanelItemSpec("Ввод", f"QF0 Ввод {main_a}А C", "ABB", 2, 1, p["main"], designation="QF0"),
    ]
    if rcd_count > 0:
        items.append(
            # на вводе — противопожарное 100 мА: линии с 30 мА стоят ниже, иначе ввод выбивает вместе с ними
            PanelItemSpec(
                "УЗО", f"QD0 УЗО ввода {select_input_rcd(main_a)}А 100мА (противопожарное)", "ABB", 2, rcd_count,
                p["rcd"], designation="QD0",
            )
        )
    if relay_count > 0:
        items.append(
            PanelItemSpec("Защита", "KV1 Реле напряжения", "Digitop", 2, relay_count, p["relay"], designation="KV1")
        )

    for ln in power_lines:
        is_dif = (ln.designation or "").startswith("QD")
        cat = "Дифавтомат" if is_dif else "Автомат"
        mods = 2 if is_dif else 1
        price = p["dif"] if is_dif else p["breaker"]
        label = f"{ln.designation} {ln.breaker_a}А" + (" 30мА" if is_dif else " C")
        short = ln.name.split(" — ", 1)[0] if " — " in ln.name else ln.name
        items.append(
            PanelItemSpec(cat, f"{label} — {short}", "ABB", mods, 1, price, designation=ln.designation)
        )
    return items


TIER_COEF = {Tier.budget: 1.0, Tier.standard: 1.4, Tier.premium: 2.1}

