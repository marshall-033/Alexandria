import { t } from './i18n'
export type ProjectStatus =
  | 'draft'
  | 'estimate'
  | 'docs_prep'
  | 'waiting'
  | 'in_progress'
  | 'review'
  | 'completed'
  | 'archived'
export type Tier = 'budget' | 'standard' | 'premium'
export type ConsumerType = 'outlet' | 'switch' | 'light' | 'appliance' | 'breaker' | 'lan' | 'camera' | 'wifi' | 'access'

/** Направление работ объекта */
export type Discipline = 'power' | 'network'

export const DISCIPLINE_LABELS: Record<Discipline, string> = {
  power: t('Электромонтаж силовых сетей'),
  network: t('Сетевая инфраструктура и слаботочка'),
}

export interface Client {
  id: number
  name: string
  phone?: string
  email?: string
  address?: string
  notes?: string
  kind?: 'person' | 'company'
  inn?: string | null
  kpp?: string | null
  signer?: string | null
  pdn_consent?: boolean
  marketing_consent?: boolean
  publish_consent?: boolean
}

export interface Consumer {
  id: number
  room_id: number
  type: ConsumerType
  name: string
  power_w: number
  quantity: number
  cable_length_m?: number
  cable_type?: string
  material_id?: number | null
  material_name?: string | null
  plan_id?: string | null
}

export interface Room {
  id: number
  project_id: number
  name: string
  area_m2?: number
  sort_order: number
  consumers: Consumer[]
  plan_id?: string | null
}

export interface CableLine {
  id: number
  name: string
  cable_type: string
  length_m: number
  current_a: number
  breaker_a: number
  routing: string
  room_id?: number | null
  mark_no?: number | null
  designation?: string | null
  line_group?: string
  junction_refs?: string | null
  terminal?: string | null
  points_count?: number
}

export interface PanelItem {
  id: number
  material_id?: number | null
  category: string
  name: string
  brand?: string
  modules: number
  quantity: number
  unit_price: number
  total?: number
  designation?: string | null
}

export interface Consumable {
  id: number
  material_id?: number | null
  name: string
  unit: string
  quantity: number
  unit_price: number
  item_group?: string
  total?: number
}

export interface EstimateItem {
  id: number
  room_id?: number | null
  category: string
  name: string
  unit: string
  quantity: number
  unit_price: number
  is_auto: boolean
  total?: number
}

export interface Project {
  id: number
  name: string
  address?: string
  lat?: number | null
  lng?: number | null
  client_id?: number
  client?: Client
  status: ProjectStatus
  tier: Tier
  template?: string
  discipline?: Discipline
  include_amortization?: boolean
  panel_auto?: boolean
  works_auto?: boolean
  consumables_auto?: boolean
  panel_modules?: number
  main_breaker_a?: number
  breaker_count?: number
  rcd_count?: number
  relay_count?: number
  junction_box_count?: number | null
  doc_code?: string | null
  total_load_kw: number
  notes?: string
  docs_signed_at?: string | null
  manager_id?: number | null
  manager_name?: string | null
  rooms: Room[]
  cable_lines: CableLine[]
  panel_items: PanelItem[]
  consumables?: Consumable[]
  estimate_items: EstimateItem[]
}

export interface ProjectSummary {
  id: number
  name: string
  address?: string
  status: ProjectStatus
  tier: Tier
  template?: string | null
  discipline?: Discipline
  include_amortization?: boolean
  total_load_kw: number
  client_id?: number
  client_name?: string
  manager_id?: number | null
  manager_name?: string | null
  estimate_total: number
  created_at: string
}

export interface DashboardStats {
  total_projects: number
  active_projects: number
  total_clients: number
  total_revenue: number
}

export interface Material {
  id: number
  category_id: number
  product_type?: string
  name: string
  brand?: string
  unit: string
  price_budget: number
  price_standard: number
  price_premium: number
  sku?: string
}

export interface WorkPrice {
  id: number
  section: string
  name: string
  unit: string
  price: number
  sort_order?: number
}

export interface CatalogRegion {
  id: number
  slug: string
  name: string
  country?: string | null
  admin1?: string | null
  bbox: [number, number, number, number]
  size_bytes?: number | null
  latest_version?: number | null
  updated_at?: string | null
}

export type RegionImportJobStatus = 'pending' | 'downloading' | 'importing' | 'done' | 'failed'

export interface RegionImportJob {
  id: number
  catalog_region_id: number
  slug: string
  name: string
  status: RegionImportJobStatus
  bytes_downloaded: number
  bytes_total?: number | null
  message?: string | null
  error?: string | null
  region_id?: number | null
  created_at: string
  started_at?: string | null
  finished_at?: string | null
}

export interface RegionCatalogUpdate {
  region_id: number
  catalog_region_id: number
  slug: string
  name: string
  current_version: number | null
  latest_version: number
}

export interface CompanySettings {
  id: number
  company_name: string
  logo_url?: string
  inn?: string
  phone?: string
  email?: string
  address?: string
  bank_name?: string
  bank_account?: string
  bank_bik?: string
  legal_name?: string
  kpp?: string
  ogrn?: string
  bank_corr_account?: string
  signer_name?: string
  signer_title?: string
  signer_basis?: string
  advance_pct?: number | null
  warranty_months?: number | null
  work_days?: number | null
  offer_valid_days?: number | null
  vat_rate: number
  material_margin: number
  work_rate_per_point: number
  language: string
  currency: string
  sla_estimate_days?: number
  sla_docs_days?: number
  sla_waiting_days?: number
  sla_install_days?: number
  sla_review_days?: number
  password_max_age_days?: number
  pdn_operator_name?: string
  pdn_operator_address?: string
  privacy_policy_url?: string
  privacy_policy_text?: string
  data_location_note?: string
}

export interface CrmTask {
  id: number
  project_id?: number
  project_name?: string
  assignee_id?: number
  assignee_name?: string
  created_by?: number
  title: string
  kind: string
  status: string
  due_at?: string
  created_at: string
}

export interface ChatSummary {
  id: number
  title?: string
  peer_id?: number
  peer_name?: string
  peer_avatar_url?: string | null
  last_message?: string
  last_at?: string
  created_at: string
  unread_count?: number
  peer_last_read_message_id?: number | null
}

export interface ChatMessage {
  id: number
  chat_id: number
  author_id: number
  author_name?: string
  author_avatar_url?: string | null
  body: string
  project_id?: number
  project_name?: string
  created_at: string
  is_read?: boolean | null
  reply_to_id?: number | null
  reply_to_body?: string | null
  reply_to_author_name?: string | null
  reply_to_deleted?: boolean
  edited_at?: string | null
  deleted_at?: string | null
  is_deleted?: boolean
}

export interface Photo {
  id: number
  filename: string
  caption?: string
  uploaded_at: string
}

export const STATUS_LABELS: Record<ProjectStatus, string> = {
  draft: t('Черновик'),
  estimate: t('Смета'),
  docs_prep: t('Подготовка документов'),
  waiting: t('В ожидании'),
  in_progress: t('В работе'),
  review: t('На проверке'),
  completed: t('Завершён'),
  archived: t('Архив'),
}

export const TIER_LABELS: Record<Tier, string> = {
  budget: t('Бюджет'),
  standard: t('Средний'),
  premium: t('Люкс'),
}

export const TEMPLATE_LABELS: Record<string, string> = {
  studio: t('Студия'),
  '1room': t('1-комнатная'),
  '2room': t('2-комнатная'),
  '3room': t('3-комнатная'),
  house: t('Дом 150–200 м²'),
  office: t('Офис'),
  shop: t('Магазин / торговое помещение'),
  cafe: t('Кафе / ресторан'),
  warehouse: t('Склад / производство'),
  // сетевая инфраструктура
  net_office: t('Офис: СКС, Wi-Fi, видео, СКУД'),
  net_shop: t('Магазин: видеонаблюдение и сеть'),
  net_warehouse: t('Склад: Wi-Fi, видео по периметру, КПП'),
  net_apartment: t('Квартира: интернет, Wi-Fi, камера'),
  net_house: t('Частный дом: сеть, Wi-Fi, периметр'),
  net_server: t('Серверная / кроссовая'),
}

/** Шаблоны направления «Сетевая инфраструктура» */
export const NETWORK_TEMPLATES = new Set(['net_office', 'net_shop', 'net_warehouse', 'net_apartment', 'net_house', 'net_server'])

/** Коммерческие шаблоны: в форме — отдельной группой, в покрытии — тип «Коммерческое здание» */
export const COMMERCIAL_TEMPLATES = new Set(['office', 'shop', 'cafe', 'warehouse', 'net_office', 'net_shop', 'net_warehouse', 'net_server'])

export const CONSUMER_LABELS: Record<ConsumerType, string> = {
  outlet: t('Розетка'),
  switch: t('Выключатель'),
  light: t('Освещение'),
  appliance: t('Техника'),
  breaker: t('Автомат'),
  lan: t('Розетка RJ-45'),
  camera: t('IP-камера'),
  wifi: t('Точка Wi-Fi'),
  access: t('Дверь СКУД'),
}

export const CONSUMER_DEFAULTS: Record<ConsumerType, { name: string; power_w: number; cable_length_m: number }> = {
  outlet: { name: 'Розетка', power_w: 350, cable_length_m: 8 },
  switch: { name: 'Выключатель', power_w: 0, cable_length_m: 3 },
  light: { name: 'Освещение', power_w: 60, cable_length_m: 6 },
  appliance: { name: 'Техника', power_w: 2000, cable_length_m: 12 },
  breaker: { name: 'Автомат', power_w: 0, cable_length_m: 0 },
  lan: { name: 'Розетка RJ-45', power_w: 0, cable_length_m: 25 },
  camera: { name: 'IP-камера купольная', power_w: 7, cable_length_m: 30 },
  wifi: { name: 'Точка доступа Wi-Fi', power_w: 12, cable_length_m: 25 },
  access: { name: 'Дверь', power_w: 30, cable_length_m: 20 },
}

export const PRODUCT_TYPE_LABELS: Record<string, string> = {
  outlet: t('Розетки'),
  switch: t('Выключатели'),
  light: t('Лампы / свет'),
  lamp_holder: t('Патроны'),
  cable: t('Кабель'),
  conduit: t('Гофра'),
  junction_box: t('Распредкоробки'),
  breaker: t('Автоматы'),
  rcd: t('УЗО'),
  panel: t('Щиты'),
  relay: t('Реле'),
  terminal: t('Клеммы'),
  ferrule: t('Оконечивание (НШВИ)'),
  lan_cable: t('Витая пара'),
  fiber: t('Оптика'),
  connector: t('Коннекторы'),
  patch_panel: t('Патч-панели'),
  keystone: t('Модули Keystone'),
  rack: t('Шкафы / стойки'),
  net_switch: t('Коммутаторы'),
  router: t('Роутеры и межсетевые экраны'),
  wifi_ap: t('Точки доступа Wi-Fi'),
  camera: t('IP-камеры'),
  nvr: t('Видеорегистраторы'),
  hdd: t('Жёсткие диски'),
  access_reader: t('СКУД · считыватели'),
  access_controller: t('СКУД · контроллеры'),
  access_lock: t('СКУД · замки'),
  access_misc: t('СКУД · кнопки, карты, доводчики'),
  power_supply: t('Блоки питания'),
  ups: t('ИБП'),
  consumable: t('Прочие расходники'),
  other: t('Прочее'),
}

export const CONSUMER_TO_PRODUCT: Record<ConsumerType, string[]> = {
  outlet: ['outlet'],
  switch: ['switch'],
  light: ['light', 'lamp_holder'],
  appliance: ['outlet', 'other'],
  breaker: ['breaker'],
  lan: ['lan_cable', 'fiber', 'connector', 'keystone', 'patch_panel', 'rack'],
  camera: ['camera'],
  wifi: ['wifi_ap'],
  access: ['access_reader', 'access_lock', 'access_controller', 'access_misc'],
}

export const ESTIMATE_SECTION_LABELS: Record<string, string> = {
  material_points: t('Материалы — точки'),
  material_cable: t('Материалы — кабель'),
  material_panel: t('Материалы — щиток'),
  material_network: t('Сетевое оборудование и СКС'),
  material_security: t('Видеонаблюдение и СКУД'),
  material_consumables: t('Расходные материалы'),
  material_terminals: t('Клеммы и оконечивание'),
  material: t('Материалы'),
  work: t('Работы'),
}

export function lineTotal(i: { quantity: number; unit_price: number; total?: number }): number {
  return i.total ?? i.quantity * i.unit_price
}

let _moneyLocale = 'ru-RU'
let _moneyCurrency = 'RUB'

/** Вызывается из LocaleProvider при загрузке настроек компании. */
export function setMoneyFormat(language: string, currency: string) {
  _moneyLocale = language === 'en' ? 'en-US' : 'ru-RU'
  _moneyCurrency = currency === 'USD' ? 'USD' : 'RUB'
}

export function fmtMoney(n: number): string {
  return new Intl.NumberFormat(_moneyLocale, {
    style: 'currency',
    currency: _moneyCurrency,
    maximumFractionDigits: _moneyCurrency === 'USD' ? 2 : 0,
  }).format(n || 0)
}

export function fmtNum(n: number): string {
  return new Intl.NumberFormat(_moneyLocale, { maximumFractionDigits: 1 }).format(n || 0)
}

/** Мощность: «5,8 кВт», малые нагрузки — в ваттах («60 Вт»), а не «0 кВт». */
export function fmtPower(kw: number): string {
  const v = Number(kw) || 0
  if (v > 0 && v < 1) return `${new Intl.NumberFormat(_moneyLocale, { maximumFractionDigits: 0 }).format(v * 1000)} ${t('Вт')}`
  return `${new Intl.NumberFormat(_moneyLocale, { maximumFractionDigits: v < 10 ? 2 : 1 }).format(v)} ${t('кВт')}`
}

/** Роль из галочек */
export interface RoleInfo {
  id: number
  key?: string | null
  name: string
  description?: string | null
  base: 'admin' | 'manager' | 'employee'
  permissions: string[]
  disciplines: string[]
  users_count: number
  builtin: boolean
}

export interface RoleInput {
  name: string
  description?: string | null
  base: string
  permissions: string[]
  disciplines: string[]
}

export interface PermissionCatalog {
  groups: { name: string; items: { id: string; label: string }[] }[]
  disciplines: { id: string; label: string }[]
  bases: { id: string; label: string }[]
}
