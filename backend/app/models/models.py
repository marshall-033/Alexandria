import enum
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB

from app.core.database import Base


class ProjectStatus(str, enum.Enum):
    draft = "draft"
    estimate = "estimate"
    docs_prep = "docs_prep"  # подготовка / подписание документов
    waiting = "waiting"  # подписано, старт работ позже
    in_progress = "in_progress"
    review = "review"  # монтаж сдан — на проверке у менеджера
    completed = "completed"
    archived = "archived"


class Tier(str, enum.Enum):
    budget = "budget"
    standard = "standard"
    premium = "premium"


class ConsumerType(str, enum.Enum):
    outlet = "outlet"
    switch = "switch"
    light = "light"
    appliance = "appliance"
    breaker = "breaker"
    lan = "lan"  # точка слаботочки (RJ-45 / TV / домофон…)
    # сетевая инфраструктура и безопасность
    camera = "camera"  # IP-камера видеонаблюдения
    wifi = "wifi"  # точка доступа Wi-Fi
    access = "access"  # точка СКУД: дверь (считыватель, замок, кнопка выхода)


class DocumentType(str, enum.Enum):
    estimate = "estimate"
    proposal = "proposal"
    contract = "contract"
    act = "act"
    invoice = "invoice"
    panel_scheme = "panel_scheme"
    panel_scheme_weak = "panel_scheme_weak"  # схема слаботочного щита / кросса
    junction_scheme = "junction_scheme"
    cable_journal = "cable_journal"
    gost_set = "gost_set"  # комплект рабочей документации по ГОСТ (PDF + DXF)
    gost_set_ss = "gost_set_ss"  # комплект РД сетей связи: шкафы, кроссировка, структурная схема
    photo_report = "photo_report"  # фотоотчёт монтажа по точкам плана (PDF в архив)


class UserRole(str, enum.Enum):
    admin = "admin"  # директор
    manager = "manager"
    employee = "employee"  # сотрудник — только просмотр назначенных объектов


class ProductType(str, enum.Enum):
    outlet = "outlet"
    switch = "switch"
    light = "light"
    lamp_holder = "lamp_holder"
    cable = "cable"
    conduit = "conduit"
    junction_box = "junction_box"
    breaker = "breaker"
    rcd = "rcd"
    panel = "panel"
    relay = "relay"
    terminal = "terminal"
    ferrule = "ferrule"
    consumable = "consumable"
    # слаботочка
    lan_cable = "lan_cable"
    fiber = "fiber"
    connector = "connector"
    patch_panel = "patch_panel"
    keystone = "keystone"
    rack = "rack"
    # сетевая инфраструктура и безопасность
    net_switch = "net_switch"
    router = "router"
    wifi_ap = "wifi_ap"
    camera = "camera"
    nvr = "nvr"
    hdd = "hdd"
    access_reader = "access_reader"
    access_controller = "access_controller"
    access_lock = "access_lock"
    access_misc = "access_misc"
    power_supply = "power_supply"
    ups = "ups"
    other = "other"


class Role(Base):
    """Роль из галочек: набор прав и ограничения (см. app.core.permissions)."""

    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str | None] = mapped_column(String(50), unique=True)  # у готовых ролей: director, sysadmin…
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255))
    base: Mapped[str] = mapped_column(String(20), default="manager")  # admin | manager | employee
    permissions: Mapped[str] = mapped_column(Text, default="[]")  # JSON-список прав
    disciplines: Mapped[str] = mapped_column(Text, default="[]")  # JSON: power / network; пусто — все
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    avatar_filename: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.manager)
    # роль из галочек; поле role выше — её «база» (admin / manager / employee)
    role_id: Mapped[int | None] = mapped_column(ForeignKey("roles.id", ondelete="SET NULL"), nullable=True)
    role_ref: Mapped["Role | None"] = relationship(lazy="joined")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # 152-ФЗ: согласия (регистрация ≠ маркетинг)
    pdn_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    pdn_consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    marketing_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    marketing_consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    tour_completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    @property
    def tour_completed(self) -> bool:
        return self.tour_completed_at is not None

    @property
    def avatar_url(self) -> str | None:
        if not self.avatar_filename:
            return None
        return f"/api/files/avatars/{self.id}/{self.avatar_filename}"

    @property
    def role_name(self) -> str:
        if self.role_ref:
            return self.role_ref.name
        return {"admin": "Директор", "manager": "Менеджер", "employee": "Монтажник"}.get(
            getattr(self.role, "value", self.role), ""
        )

    @property
    def permissions(self) -> list[str]:
        from app.core.permissions import user_permissions

        return sorted(user_permissions(self))

    @property
    def disciplines(self) -> list[str]:
        from app.core.permissions import user_disciplines

        return sorted(user_disciplines(self) or [])


class UserQrToken(Base):
    __tablename__ = "user_qr_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ProjectAccess(Base):
    """Доступ сотрудника к объекту (выдаёт менеджер/директор)."""
    __tablename__ = "project_access"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    granted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    address: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    # person — физлицо, company — организация / ИП (для договора, акта и счёта)
    kind: Mapped[str] = mapped_column(String(20), default="person", server_default="person")
    inn: Mapped[str | None] = mapped_column(String(20))
    kpp: Mapped[str | None] = mapped_column(String(20))
    signer: Mapped[str | None] = mapped_column(String(255))  # представитель организации: должность и ФИО
    # 152-ФЗ
    pdn_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    pdn_consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    marketing_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    marketing_consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    publish_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    publish_consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    projects: Mapped[list["Project"]] = relationship(back_populates="client")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    client_id: Mapped[int | None] = mapped_column(ForeignKey("clients.id", ondelete="SET NULL"))
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    status: Mapped[ProjectStatus] = mapped_column(
        Enum(ProjectStatus), default=ProjectStatus.draft
    )
    tier: Mapped[Tier] = mapped_column(Enum(Tier), default=Tier.standard)
    template: Mapped[str | None] = mapped_column(String(100))
    # направление работ: power — электромонтаж силовых сетей, network — сетевая инфраструктура и слаботочка
    discipline: Mapped[str] = mapped_column(String(20), default="power")
    include_amortization: Mapped[bool] = mapped_column(Boolean, default=False)
    panel_auto: Mapped[bool] = mapped_column(Boolean, default=True)
    works_auto: Mapped[bool] = mapped_column(Boolean, default=True)
    consumables_auto: Mapped[bool] = mapped_column(Boolean, default=False)
    panel_modules: Mapped[int] = mapped_column(Integer, default=18)
    main_breaker_a: Mapped[int] = mapped_column(Integer, default=40)
    breaker_count: Mapped[int] = mapped_column(Integer, default=0)
    rcd_count: Mapped[int] = mapped_column(Integer, default=1)
    relay_count: Mapped[int] = mapped_column(Integer, default=1)
    doc_code: Mapped[str | None] = mapped_column(String(60))  # шифр комплекта РД (ГОСТ), напр. «АБВ.123.ЭОМ»
    junction_box_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # True — количество коробок задано руками в «Параметрах»; иначе считается по плану/точкам при каждом пересчёте
    junction_box_manual: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # правки шкафов слаботочки поверх автосостава: {"racks": {"<id>": {"size_u", "units": [...]}}}
    racks_doc: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    total_load_kw: Mapped[float] = mapped_column(Float, default=0)
    notes: Mapped[str | None] = mapped_column(Text)
    docs_signed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    client: Mapped["Client | None"] = relationship(back_populates="projects")
    rooms: Mapped[list["Room"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    cable_lines: Mapped[list["CableLine"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    panel_items: Mapped[list["PanelItem"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    consumables: Mapped[list["ProjectConsumable"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    estimate_items: Mapped[list["EstimateItem"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    documents: Mapped[list["Document"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    photos: Mapped[list["Photo"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class Room(Base):
    __tablename__ = "rooms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    area_m2: Mapped[float | None] = mapped_column(Float)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    # id помещения на плане объекта (NULL — комната заведена вручную в таблице)
    plan_id: Mapped[str | None] = mapped_column(String(40), nullable=True)

    project: Mapped["Project"] = relationship(back_populates="rooms")
    consumers: Mapped[list["Consumer"]] = relationship(
        back_populates="room", cascade="all, delete-orphan"
    )


class Consumer(Base):
    __tablename__ = "consumers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"), nullable=False)
    type: Mapped[ConsumerType] = mapped_column(Enum(ConsumerType), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    power_w: Mapped[int] = mapped_column(Integer, default=0)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    cable_length_m: Mapped[float] = mapped_column(Float, default=0)
    cable_type: Mapped[str | None] = mapped_column(String(120))
    # распаечная коробка точки по плану («РК-3»); NULL — точка не через коробку или заведена вручную
    junction_box: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # линия по плану («r2:socket», «r2:light», «r2:appl:p9», «net:p5») — точки одной линии = одна строка журнала
    plan_line: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # длина кабеля считается по трассе на плане; False — введена вручную в таблице и не пересчитывается
    cable_length_auto: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    material_id: Mapped[int | None] = mapped_column(ForeignKey("materials.id"), nullable=True)
    # id точки на плане объекта (NULL — точка заведена вручную в таблице)
    plan_id: Mapped[str | None] = mapped_column(String(40), nullable=True)

    room: Mapped["Room"] = relationship(back_populates="consumers")
    material: Mapped["Material | None"] = relationship()


class CableLine(Base):
    __tablename__ = "cable_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    cable_type: Mapped[str] = mapped_column(String(120), default="ВВГнг 3×2.5")
    length_m: Mapped[float] = mapped_column(Float, default=0)
    current_a: Mapped[float] = mapped_column(Float, default=0)
    breaker_a: Mapped[int] = mapped_column(Integer, default=16)
    routing: Mapped[str] = mapped_column(String(50), default="ceiling")
    # Маркировка как в «Разряде»: сквозной номер бирки + QF/QD
    mark_no: Mapped[int | None] = mapped_column(Integer)
    designation: Mapped[str | None] = mapped_column(String(20))
    line_group: Mapped[str] = mapped_column(String(20), default="power")  # power | lighting
    junction_refs: Mapped[str | None] = mapped_column(String(255))
    terminal: Mapped[str | None] = mapped_column(String(50))
    points_count: Mapped[int] = mapped_column(Integer, default=1)
    # линия плана («r2:socket», «net:p5») — для чертежей; установленная мощность линии, Вт
    plan_line: Mapped[str | None] = mapped_column(String(80))
    power_w: Mapped[float] = mapped_column(Float, default=0)
    # слаботочка: тип точки (lan | camera | wifi | access) — порт какого коммутатора, PoE или нет
    point_kind: Mapped[str | None] = mapped_column(String(20))

    project: Mapped["Project"] = relationship(back_populates="cable_lines")


class PanelItem(Base):
    __tablename__ = "panel_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    material_id: Mapped[int | None] = mapped_column(ForeignKey("materials.id"), nullable=True)
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    brand: Mapped[str | None] = mapped_column(String(100))
    modules: Mapped[int] = mapped_column(Integer, default=1)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price: Mapped[float] = mapped_column(Float, default=0)
    designation: Mapped[str | None] = mapped_column(String(20))  # QF1 / QD2 / QF0

    project: Mapped["Project"] = relationship(back_populates="panel_items")


class ProjectConsumable(Base):
    __tablename__ = "project_consumables"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    material_id: Mapped[int | None] = mapped_column(ForeignKey("materials.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), default="шт")
    quantity: Mapped[float] = mapped_column(Float, default=1)
    unit_price: Mapped[float] = mapped_column(Float, default=0)
    # consumable = гофра/коробки; terminal = клеммы и оконечивание
    item_group: Mapped[str] = mapped_column(String(30), default="consumable")

    project: Mapped["Project"] = relationship(back_populates="consumables")


class MaterialCategory(Base):
    __tablename__ = "material_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    materials: Mapped[list["Material"]] = relationship(back_populates="category")


class CustomMaterialType(Base):
    """Пользовательские типы изделий (дополняют встроенный список)."""
    __tablename__ = "custom_material_types"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)


class Material(Base):
    __tablename__ = "materials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("material_categories.id"), nullable=False
    )
    product_type: Mapped[str] = mapped_column(String(50), default="other")
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    brand: Mapped[str | None] = mapped_column(String(100))
    unit: Mapped[str] = mapped_column(String(20), default="шт")
    price_budget: Mapped[float] = mapped_column(Float, default=0)
    price_standard: Mapped[float] = mapped_column(Float, default=0)
    price_premium: Mapped[float] = mapped_column(Float, default=0)
    sku: Mapped[str | None] = mapped_column(String(100))

    category: Mapped["MaterialCategory"] = relationship(back_populates="materials")


class WorkPrice(Base):
    """Прайс на работы (наименование + ед. + цена). Без тегов/тиров как у материалов."""
    __tablename__ = "work_prices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    section: Mapped[str] = mapped_column(String(120), default="Общие")
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), default="шт")
    price: Mapped[float] = mapped_column(Float, default=0)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class EstimateItem(Base):
    __tablename__ = "estimate_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"))
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), default="шт")
    quantity: Mapped[float] = mapped_column(Float, default=1)
    unit_price: Mapped[float] = mapped_column(Float, default=0)
    is_auto: Mapped[bool] = mapped_column(Boolean, default=True)

    project: Mapped["Project"] = relationship(back_populates="estimate_items")


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    type: Mapped[DocumentType] = mapped_column(Enum(DocumentType), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    project: Mapped["Project"] = relationship(back_populates="documents")


class Photo(Base):
    __tablename__ = "photos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    caption: Mapped[str | None] = mapped_column(String(500))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # фотоотчёт монтажа: «pt:<id точки плана>» или «panel» (щит без точки на плане); None — общее фото
    target: Mapped[str | None] = mapped_column(String(80))
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    project: Mapped["Project"] = relationship(back_populates="photos")


class ReportMark(Base):
    """Решение менеджера по точке фотоотчёта: принята или возвращена на доработку."""

    __tablename__ = "report_marks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    target: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # ok | rework
    note: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class CompanySettings(Base):
    __tablename__ = "company_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_name: Mapped[str] = mapped_column(String(255), default="Моя бригада")
    logo_url: Mapped[str | None] = mapped_column(String(500))
    inn: Mapped[str | None] = mapped_column(String(20))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    address: Mapped[str | None] = mapped_column(Text)
    bank_name: Mapped[str | None] = mapped_column(String(255))
    bank_account: Mapped[str | None] = mapped_column(String(50))
    bank_bik: Mapped[str | None] = mapped_column(String(20))
    # реквизиты для договора, акта и счёта
    legal_name: Mapped[str | None] = mapped_column(String(500))  # ООО «Ромашка» / ИП Иванов Иван Иванович
    kpp: Mapped[str | None] = mapped_column(String(20))
    ogrn: Mapped[str | None] = mapped_column(String(20))
    bank_corr_account: Mapped[str | None] = mapped_column(String(50))
    signer_name: Mapped[str | None] = mapped_column(String(255))  # кто подписывает: Иванов Иван Иванович
    signer_title: Mapped[str | None] = mapped_column(String(120))  # Генеральный директор / Индивидуальный предприниматель
    signer_basis: Mapped[str | None] = mapped_column(String(255))  # Устава / свидетельства …
    # условия договора по умолчанию
    advance_pct: Mapped[int | None] = mapped_column(Integer)  # аванс, % (по умолчанию 30)
    warranty_months: Mapped[int | None] = mapped_column(Integer)  # гарантия, мес. (по умолчанию 12)
    work_days: Mapped[int | None] = mapped_column(Integer)  # срок работ, раб. дней (пусто — прочерк)
    offer_valid_days: Mapped[int | None] = mapped_column(Integer)  # срок действия КП, дней (по умолчанию 14)
    vat_rate: Mapped[float] = mapped_column(Float, default=0)
    material_margin: Mapped[float] = mapped_column(Float, default=0.15)
    work_rate_per_point: Mapped[float] = mapped_column(Float, default=800)
    language: Mapped[str] = mapped_column(String(10), default="ru")  # ru | en
    currency: Mapped[str] = mapped_column(String(10), default="RUB")  # RUB | USD
    sla_estimate_days: Mapped[int] = mapped_column(Integer, default=3)
    sla_docs_days: Mapped[int] = mapped_column(Integer, default=5)
    sla_waiting_days: Mapped[int] = mapped_column(Integer, default=30)
    sla_install_days: Mapped[int] = mapped_column(Integer, default=14)
    sla_review_days: Mapped[int] = mapped_column(Integer, default=3)
    # Оператор ПДн / политика (заполняет компания)
    pdn_operator_name: Mapped[str | None] = mapped_column(String(255))
    pdn_operator_address: Mapped[str | None] = mapped_column(Text)
    privacy_policy_url: Mapped[str | None] = mapped_column(String(500))
    privacy_policy_text: Mapped[str | None] = mapped_column(Text)
    data_location_note: Mapped[str | None] = mapped_column(Text)
    # Режим техобслуживания: доступ только у system.updates (директор/сисадмин)
    maintenance_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    password_max_age_days: Mapped[int] = mapped_column(Integer, default=90, server_default="90")
    maintenance_enabled_at: Mapped[datetime | None] = mapped_column(DateTime)
    maintenance_enabled_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # Мастер первичной настройки: language -> coverage -> organization -> director -> done
    onboarding_step: Mapped[str] = mapped_column(String(20), default="language")
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Автообновление цен по поставщикам
    price_auto_update: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    price_update_days: Mapped[int] = mapped_column(Integer, default=7, server_default="7")
    # min — минимальная цена среди поставщиков; priority — первый по приоритету с ценой
    price_policy: Mapped[str] = mapped_column(String(20), default="min", server_default="min")
    price_last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class CrmTask(Base):
    """Задачи/дедлайны CRM для менеджера."""
    __tablename__ = "crm_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), default="custom")  # estimate|docs|install|custom
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|done
    due_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Chat(Base):
    __tablename__ = "chats"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    members: Mapped[list["ChatMember"]] = relationship(back_populates="chat", cascade="all, delete-orphan")
    messages: Mapped[list["ChatMessage"]] = relationship(back_populates="chat", cascade="all, delete-orphan")


class ChatMember(Base):
    __tablename__ = "chat_members"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    joined_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_read_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    chat: Mapped["Chat"] = relationship(back_populates="members")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"), nullable=False)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    reply_to_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("chat_messages.id", ondelete="SET NULL"), nullable=True
    )
    edited_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    chat: Mapped["Chat"] = relationship(back_populates="messages")


class Supplier(Base):
    """Поставщик для синхронизации цен (http-запросы или браузер через pricebot)."""
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    site_url: Mapped[str | None] = mapped_column(String(500))
    search_url: Mapped[str | None] = mapped_column(String(500))  # шаблон с {q}
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    fetch_mode: Mapped[str] = mapped_column(String(20), default="http")  # http | browser
    auth_type: Mapped[str] = mapped_column(String(20), default="none")  # none | form | cookies
    login_url: Mapped[str | None] = mapped_column(String(500))
    login_user: Mapped[str | None] = mapped_column(String(255))
    login_secret: Mapped[str | None] = mapped_column(Text)  # зашифрованный пароль
    cookies_secret: Mapped[str | None] = mapped_column(Text)  # зашифрованный заголовок cookie
    user_selector: Mapped[str | None] = mapped_column(String(255))
    pass_selector: Mapped[str | None] = mapped_column(String(255))
    submit_selector: Mapped[str | None] = mapped_column(String(255))
    price_selector: Mapped[str | None] = mapped_column(String(255))
    price_regex: Mapped[str | None] = mapped_column(String(500))
    link_selector: Mapped[str | None] = mapped_column(String(255))  # пока не используется
    # Какие материалы сверять: бренды через запятую (пусто — все материалы с артикулом)
    brands: Mapped[str | None] = mapped_column(String(500))
    # Страницы каталога/брендов, по одной в строке: цены снимаются списком (быстрее поиска)
    catalog_urls: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[int] = mapped_column(Integer, default=100)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_status: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class MaterialOffer(Base):
    """Цена материала у поставщика (оффер синхронизации)."""
    __tablename__ = "material_offers"
    __table_args__ = (UniqueConstraint("material_id", "supplier_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    material_id: Mapped[int] = mapped_column(
        ForeignKey("materials.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supplier_id: Mapped[int] = mapped_column(
        ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    article: Mapped[str | None] = mapped_column(String(120))  # пусто — берём material.sku
    url: Mapped[str | None] = mapped_column(String(1000))  # страница товара, заполняется поиском
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Сколько единиц материала в позиции поставщика (кабель «кор. 305 м» → 305): цена за единицу = price / pack_qty
    pack_qty: Mapped[float] = mapped_column(Float, default=1.0)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="new")  # ok | not_found | error | new
    error: Mapped[str | None] = mapped_column(String(255))


class PriceHistory(Base):
    """История изменений закупочной цены материала."""
    __tablename__ = "price_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    material_id: Mapped[int] = mapped_column(
        ForeignKey("materials.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supplier_id: Mapped[int | None] = mapped_column(
        ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True
    )
    old_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    new_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    source: Mapped[str] = mapped_column(String(20), default="auto")
