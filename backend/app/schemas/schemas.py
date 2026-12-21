from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from app.models.models import ConsumerType, DocumentType, ProjectStatus, Tier


class ClientBase(BaseModel):
    name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    notes: Optional[str] = None
    kind: Literal["person", "company"] = "person"
    inn: Optional[str] = None
    kpp: Optional[str] = None
    signer: Optional[str] = None
    pdn_consent: bool = True
    marketing_consent: bool = False
    publish_consent: bool = False


class ClientCreate(ClientBase):
    pass


class ClientOut(ClientBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    pdn_consent_at: Optional[datetime] = None
    marketing_consent_at: Optional[datetime] = None
    publish_consent_at: Optional[datetime] = None


class ConsumerBase(BaseModel):
    type: ConsumerType
    name: str
    power_w: int = 0
    quantity: int = 1
    cable_length_m: float = 0
    cable_type: Optional[str] = None
    material_id: Optional[int] = None


class ConsumerCreate(ConsumerBase):
    pass


class ConsumerUpdate(BaseModel):
    name: Optional[str] = None
    power_w: Optional[int] = None
    quantity: Optional[int] = None
    cable_length_m: Optional[float] = None
    cable_type: Optional[str] = None
    type: Optional[ConsumerType] = None
    material_id: Optional[int] = None
    cable_length_auto: Optional[bool] = None  # True — вернуть расчёт длины по трассе плана


class ConsumerOut(ConsumerBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    room_id: int
    cable_length_auto: bool = True
    junction_box: Optional[str] = None
    material_name: Optional[str] = None
    plan_id: Optional[str] = None

    @model_validator(mode="wrap")
    @classmethod
    def fill_material_name(cls, data: Any, handler):
        result = handler(data)
        if getattr(result, "material_name", None):
            return result
        mat = getattr(data, "material", None)
        if mat is not None:
            label = mat.name
            if mat.brand:
                label = f"{mat.brand} — {mat.name}"
            result.material_name = label
        return result


class RoomBase(BaseModel):
    name: str
    area_m2: Optional[float] = None
    sort_order: int = 0


class RoomCreate(RoomBase):
    consumers: list[ConsumerCreate] = []


class RoomOut(RoomBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    plan_id: Optional[str] = None
    consumers: list[ConsumerOut] = []


class CableLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    cable_type: str
    length_m: float
    current_a: float
    breaker_a: int
    routing: str
    room_id: Optional[int] = None
    mark_no: Optional[int] = None
    designation: Optional[str] = None
    line_group: str = "power"
    junction_refs: Optional[str] = None
    terminal: Optional[str] = None
    points_count: int = 1


class PanelItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    material_id: Optional[int] = None
    category: str
    name: str
    brand: Optional[str] = None
    modules: int
    quantity: int
    unit_price: float
    designation: Optional[str] = None

    @computed_field
    @property
    def total(self) -> float:
        return round(self.quantity * self.unit_price, 2)


class PanelItemCreate(BaseModel):
    material_id: Optional[int] = None
    category: str = "Автомат"
    name: str = ""
    brand: Optional[str] = None
    modules: int = 1
    quantity: int = 1
    unit_price: float = 0


class PanelItemUpdate(BaseModel):
    name: Optional[str] = None
    quantity: Optional[int] = None
    unit_price: Optional[float] = None
    brand: Optional[str] = None
    modules: Optional[int] = None
    category: Optional[str] = None


class ConsumableOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    material_id: Optional[int] = None
    name: str
    unit: str
    quantity: float
    unit_price: float
    item_group: str = "consumable"

    @computed_field
    @property
    def total(self) -> float:
        return round(self.quantity * self.unit_price, 2)


class ConsumableCreate(BaseModel):
    material_id: Optional[int] = None
    name: str = ""
    unit: str = "шт"
    quantity: float = 1
    unit_price: float = 0
    item_group: str = "consumable"


class ConsumableUpdate(BaseModel):
    name: Optional[str] = None
    unit: Optional[str] = None
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    item_group: Optional[str] = None


class EstimateItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    room_id: Optional[int] = None
    category: str
    name: str
    unit: str
    quantity: float
    unit_price: float
    is_auto: bool

    @computed_field
    @property
    def total(self) -> float:
        return round(self.quantity * self.unit_price, 2)


class EstimateItemCreate(BaseModel):
    category: str
    name: str
    unit: str = "шт"
    quantity: float = 1
    unit_price: float = 0
    room_id: Optional[int] = None


class EstimateItemUpdate(BaseModel):
    name: Optional[str] = None
    unit: Optional[str] = None
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    category: Optional[str] = None
    room_id: Optional[int] = None


class ProjectBase(BaseModel):
    name: str
    address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    client_id: Optional[int] = None
    manager_id: Optional[int] = None
    tier: Tier = Tier.standard
    template: Optional[str] = None
    discipline: str = "power"  # power | network
    include_amortization: bool = False
    panel_auto: bool = True
    works_auto: bool = True
    consumables_auto: bool = False
    panel_modules: int = 18
    main_breaker_a: int = 40
    breaker_count: int = 0
    rcd_count: int = 1
    relay_count: int = 1
    junction_box_count: Optional[int] = None
    notes: Optional[str] = None


class ProjectCreate(ProjectBase):
    """Можно указать client_id или сразу создать клиента через new_client."""
    new_client: Optional[ClientCreate] = None


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    discipline: Optional[str] = None
    address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    client_id: Optional[int] = None
    manager_id: Optional[int] = None
    status: Optional[ProjectStatus] = None
    tier: Optional[Tier] = None
    include_amortization: Optional[bool] = None
    panel_auto: Optional[bool] = None
    works_auto: Optional[bool] = None
    consumables_auto: Optional[bool] = None
    panel_modules: Optional[int] = None
    main_breaker_a: Optional[int] = None
    breaker_count: Optional[int] = None
    rcd_count: Optional[int] = None
    relay_count: Optional[int] = None
    junction_box_count: Optional[int] = None
    doc_code: Optional[str] = None
    notes: Optional[str] = None


class ProjectOut(ProjectBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: ProjectStatus
    include_amortization: bool = False
    panel_auto: bool = True
    works_auto: bool = True
    consumables_auto: bool = False
    panel_modules: int = 18
    main_breaker_a: int = 40
    breaker_count: int = 0
    rcd_count: int = 1
    relay_count: int = 1
    junction_box_count: Optional[int] = None
    doc_code: Optional[str] = None
    total_load_kw: float
    docs_signed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    client: Optional[ClientOut] = None
    manager_id: Optional[int] = None
    manager_name: Optional[str] = None
    rooms: list[RoomOut] = []
    cable_lines: list[CableLineOut] = []
    panel_items: list[PanelItemOut] = []
    consumables: list[ConsumableOut] = []
    estimate_items: list[EstimateItemOut] = []


class CableLineUpdate(BaseModel):
    length_m: Optional[float] = None
    cable_type: Optional[str] = None
    breaker_a: Optional[int] = None
    name: Optional[str] = None
    routing: Optional[str] = None
    junction_refs: Optional[str] = None
    terminal: Optional[str] = None
    designation: Optional[str] = None
    mark_no: Optional[int] = None
    line_group: Optional[str] = None
    points_count: Optional[int] = None


class ProjectSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    address: Optional[str] = None
    status: ProjectStatus
    tier: Tier
    template: Optional[str] = None
    discipline: str = "power"
    include_amortization: bool = False
    total_load_kw: float
    client_id: Optional[int] = None
    client_name: Optional[str] = None
    manager_id: Optional[int] = None
    manager_name: Optional[str] = None
    estimate_total: float = 0
    created_at: datetime


class MaterialCategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    sort_order: int


class MaterialCategoryCreate(BaseModel):
    name: str


class MaterialCategoryUpdate(BaseModel):
    name: str


class MaterialTypeOut(BaseModel):
    id: str
    name: str
    builtin: bool = False


class MaterialTypeCreate(BaseModel):
    name: str
    id: Optional[str] = None


class MaterialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    category_id: int
    product_type: str = "other"
    name: str
    brand: Optional[str] = None
    unit: str
    price_budget: float
    price_standard: float
    price_premium: float
    sku: Optional[str] = None


class MaterialCreate(BaseModel):
    category_id: int
    product_type: Optional[str] = None  # не задан — берётся по папке
    price: Optional[float] = Field(default=None, ge=0)  # одна цена → во все классы
    name: str
    brand: Optional[str] = None
    unit: str = "шт"
    price_budget: float = 0
    price_standard: float = 0
    price_premium: float = 0
    sku: Optional[str] = None


class MaterialUpdate(BaseModel):
    category_id: Optional[int] = None
    product_type: Optional[str] = None
    name: Optional[str] = None
    brand: Optional[str] = None
    unit: Optional[str] = None
    price_budget: Optional[float] = None
    price_standard: Optional[float] = None
    price_premium: Optional[float] = None
    sku: Optional[str] = None
    price: Optional[float] = Field(default=None, ge=0)  # одна цена: классы пересчитываются пропорционально


class WorkPriceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    section: str = "Общие"
    name: str
    unit: str
    price: float
    sort_order: int = 0


class WorkPriceCreate(BaseModel):
    section: str = "Общие"
    name: str
    unit: str = "шт"
    price: float = 0


class WorkPriceUpdate(BaseModel):
    section: Optional[str] = None
    name: Optional[str] = None
    unit: Optional[str] = None
    price: Optional[float] = None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    type: DocumentType
    title: str
    file_path: Optional[str] = None
    created_at: datetime


class PhotoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    filename: str
    caption: Optional[str] = None
    uploaded_at: datetime


class CompanySettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    company_name: str
    logo_url: Optional[str] = None
    inn: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    bank_name: Optional[str] = None
    bank_account: Optional[str] = None
    bank_bik: Optional[str] = None
    legal_name: Optional[str] = None
    kpp: Optional[str] = None
    ogrn: Optional[str] = None
    bank_corr_account: Optional[str] = None
    signer_name: Optional[str] = None
    signer_title: Optional[str] = None
    signer_basis: Optional[str] = None
    advance_pct: Optional[int] = Field(default=None, ge=0, le=100)
    warranty_months: Optional[int] = Field(default=None, ge=0, le=120)
    work_days: Optional[int] = Field(default=None, ge=1, le=1000)
    offer_valid_days: Optional[int] = Field(default=None, ge=1, le=365)
    vat_rate: float
    material_margin: float
    work_rate_per_point: float
    language: str = "ru"
    currency: str = "RUB"
    sla_estimate_days: int = 3
    sla_docs_days: int = 5
    sla_waiting_days: int = 30
    sla_install_days: int = 14
    sla_review_days: int = 3
    password_max_age_days: int = 90
    pdn_operator_name: Optional[str] = None
    pdn_operator_address: Optional[str] = None
    privacy_policy_url: Optional[str] = None
    privacy_policy_text: Optional[str] = None
    data_location_note: Optional[str] = None


class CompanySettingsUpdate(BaseModel):
    company_name: Optional[str] = None
    logo_url: Optional[str] = None
    inn: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    bank_name: Optional[str] = None
    bank_account: Optional[str] = None
    bank_bik: Optional[str] = None
    legal_name: Optional[str] = None
    kpp: Optional[str] = None
    ogrn: Optional[str] = None
    bank_corr_account: Optional[str] = None
    signer_name: Optional[str] = None
    signer_title: Optional[str] = None
    signer_basis: Optional[str] = None
    advance_pct: Optional[int] = Field(default=None, ge=0, le=100)
    warranty_months: Optional[int] = Field(default=None, ge=0, le=120)
    work_days: Optional[int] = Field(default=None, ge=1, le=1000)
    offer_valid_days: Optional[int] = Field(default=None, ge=1, le=365)
    vat_rate: Optional[float] = None
    material_margin: Optional[float] = None
    work_rate_per_point: Optional[float] = None
    language: Optional[str] = None  # ru | en
    currency: Optional[str] = None  # RUB | USD
    sla_estimate_days: Optional[int] = None
    sla_docs_days: Optional[int] = None
    sla_waiting_days: Optional[int] = None
    sla_install_days: Optional[int] = None
    sla_review_days: Optional[int] = None
    password_max_age_days: Optional[int] = Field(default=None, ge=0, le=365)
    pdn_operator_name: Optional[str] = None
    pdn_operator_address: Optional[str] = None
    privacy_policy_url: Optional[str] = None
    privacy_policy_text: Optional[str] = None
    data_location_note: Optional[str] = None


class CrmTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: Optional[int] = None
    project_name: Optional[str] = None
    assignee_id: Optional[int] = None
    assignee_name: Optional[str] = None
    created_by: Optional[int] = None
    title: str
    kind: str
    status: str
    due_at: Optional[datetime] = None
    created_at: datetime


class CrmTaskCreate(BaseModel):
    title: str
    assignee_id: int
    project_id: Optional[int] = None
    kind: Optional[str] = "custom"
    due_at: Optional[datetime] = None


class CrmTaskUpdate(BaseModel):
    status: Optional[str] = None
    title: Optional[str] = None
    due_at: Optional[datetime] = None
    assignee_id: Optional[int] = None


class ChatOut(BaseModel):
    id: int
    title: Optional[str] = None
    peer_id: Optional[int] = None
    peer_name: Optional[str] = None
    peer_avatar_url: Optional[str] = None
    last_message: Optional[str] = None
    last_at: Optional[datetime] = None
    created_at: datetime
    unread_count: int = 0
    peer_last_read_message_id: Optional[int] = None


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    chat_id: int
    author_id: int
    author_name: Optional[str] = None
    author_avatar_url: Optional[str] = None
    body: str
    project_id: Optional[int] = None
    project_name: Optional[str] = None
    created_at: datetime
    is_read: Optional[bool] = None  # для своих сообщений: прочитал ли собеседник
    reply_to_id: Optional[int] = None
    reply_to_body: Optional[str] = None
    reply_to_author_name: Optional[str] = None
    reply_to_deleted: bool = False
    edited_at: Optional[datetime] = None
    deleted_at: Optional[datetime] = None
    is_deleted: bool = False


class ChatMessageCreate(BaseModel):
    body: str
    project_id: Optional[int] = None
    reply_to_id: Optional[int] = None


class ChatMessageUpdate(BaseModel):
    body: str


class ChatReadUpdate(BaseModel):
    message_id: Optional[int] = None  # до какого id; None = до последнего


class ChatCreate(BaseModel):
    user_id: int


class ProjectAccessOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    user_id: int
    username: Optional[str] = None
    full_name: Optional[str] = None
    granted_by: Optional[int] = None
    created_at: datetime


class ProjectAccessUpdate(BaseModel):
    user_ids: list[int]


class DashboardStats(BaseModel):
    total_projects: int
    active_projects: int
    total_clients: int
    total_revenue: float
