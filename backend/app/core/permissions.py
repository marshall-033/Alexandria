"""Роли из галочек: список прав, готовые роли и проверки.

У каждой роли есть «база» (admin / manager / employee) — по ней работают чаты, задачи
и списки сотрудников, как раньше. Что именно разрешено, решают галочки роли.
"""
import json

# (раздел, [(право, подпись)])
PERMISSION_GROUPS: list[tuple[str, list[tuple[str, str]]]] = [
    ("Объекты", [
        ("projects.view_all", "Видеть все объекты (без галочки — только свои и назначенные)"),
        ("projects.create", "Создавать объекты"),
        ("projects.edit", "Изменять расчёт: помещения, точки, кабели, смету"),
        ("projects.delete", "Удалять объекты"),
        ("projects.prices", "Видеть цены и суммы"),
        ("projects.documents", "Формировать КП, смету, договор, акт"),
        ("projects.assign", "Назначать бригаду и ответственного"),
    ]),
    ("Клиенты", [
        ("clients.view_all", "Видеть всех клиентов (без галочки — только клиентов своих объектов)"),
        ("clients.edit", "Добавлять и изменять клиентов"),
        ("clients.delete", "Удалять клиентов"),
    ]),
    ("Каталог и прайс работ", [
        ("catalog.view", "Видеть каталог и прайс работ с ценами"),
        ("catalog.edit", "Изменять каталог и прайс работ"),
    ]),
    ("Покрытие", [
        ("coverage.view_all", "Видеть все дома, контакты и документы (без галочки — только свои объекты)"),
        ("coverage.edit", "Добавлять и изменять дома, файлы, контуры"),
        ("coverage.delete", "Удалять дома"),
        ("coverage.regions", "Загружать регионы и добавлять города"),
    ]),
    ("Задачи", [
        ("tasks.manage", "Создавать и назначать задачи"),
    ]),
    ("Администрирование", [
        ("users.manage", "Сотрудники: добавлять, изменять, блокировать, сбрасывать пароль"),
        ("roles.manage", "Роли и права"),
        ("settings.company", "Настройки компании: реквизиты, логотип, НДС, сроки"),
        ("system.updates", "Обновления портала и лицензия"),
    ]),
]

ALL_PERMISSIONS: frozenset[str] = frozenset(p for _, items in PERMISSION_GROUPS for p, _ in items)

DISCIPLINES = ("power", "network")

# Готовые роли: key → (название, база, описание, права)
DEFAULT_ROLES: dict[str, tuple[str, str, str, frozenset[str]]] = {
    "director": ("Директор", "admin", "Всё без ограничений", ALL_PERMISSIONS),
    "sysadmin": (
        "Системный администратор",
        "manager",
        "Сотрудники, роли, обновления и лицензия; без денег и коммерческих данных",
        frozenset({"users.manage", "roles.manage", "system.updates", "projects.view_all"}),
    ),
    "manager": (
        "Менеджер",
        "manager",
        "Объекты, клиенты, документы, бригады; без удаления и правки цен каталога",
        frozenset({
            "projects.view_all", "projects.create", "projects.edit", "projects.prices",
            "projects.documents", "projects.assign", "clients.view_all", "clients.edit",
            "catalog.view", "coverage.view_all", "coverage.edit", "tasks.manage",
        }),
    ),
    "estimator": (
        "Сметчик / инженер",
        "manager",
        "Расчёт, смета, схемы; каталог только на просмотр",
        frozenset({
            "projects.view_all", "projects.edit", "projects.prices", "projects.documents",
            "catalog.view", "coverage.view_all",
        }),
    ),
    "installer": (
        "Монтажник",
        "employee",
        "Свои объекты: схемы, фото, сдача на проверку; без цен",
        frozenset(),
    ),
    "accountant": (
        "Бухгалтер",
        "manager",
        "Сметы, договоры, акты и цены; без правки расчёта",
        frozenset({
            "projects.view_all", "projects.prices", "projects.documents",
            "clients.view_all", "clients.edit", "catalog.view",
        }),
    ),
    "viewer": (
        "Наблюдатель",
        "manager",
        "Всё только на просмотр",
        frozenset({"projects.view_all", "projects.prices", "clients.view_all", "catalog.view", "coverage.view_all"}),
    ),
}

# Пользователи без роли (старые записи): права по прежней роли
LEGACY_ROLE_KEY = {"admin": "director", "manager": "manager", "employee": "installer"}


def parse_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    return [str(x) for x in data] if isinstance(data, list) else []


def user_permissions(user) -> frozenset[str]:
    cached = getattr(user, "_perm_cache", None)
    if cached is not None:
        return cached
    role = getattr(user, "role_ref", None)
    if role is not None:
        perms = frozenset(p for p in parse_list(role.permissions) if p in ALL_PERMISSIONS)
        if role.key == "director":
            perms = ALL_PERMISSIONS  # директор всегда всё — даже если галочки кто-то снял
    else:
        base = getattr(user.role, "value", user.role)
        perms = DEFAULT_ROLES[LEGACY_ROLE_KEY.get(base, "installer")][3]
    try:
        user._perm_cache = perms
    except AttributeError:
        pass
    return perms


def has_perm(user, perm: str) -> bool:
    return perm in user_permissions(user)


def user_disciplines(user) -> set[str] | None:
    """Ограничение по направлению работ; None — без ограничения."""
    role = getattr(user, "role_ref", None)
    if role is None:
        return None
    allowed = {d for d in parse_list(role.disciplines) if d in DISCIPLINES}
    return allowed or None
