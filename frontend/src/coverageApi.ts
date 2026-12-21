import { getToken } from './auth'
import { getApiBase } from './config'

export type HouseStatus = 'none' | 'potential' | 'in_work' | 'connected'

export const HOUSE_STATUS: Record<HouseStatus, { label: string; color: string }> = {
  connected: { label: 'Выполнен', color: '#16a34a' },
  in_work: { label: 'В работе', color: '#e8a317' },
  potential: { label: 'Потенциальный', color: '#3b82f6' },
  none: { label: 'Без работ', color: '#94a3a0' },
}

export type HouseKind = 'private' | 'apartment' | 'commercial'

export const HOUSE_KIND: Record<HouseKind, { label: string; short: string }> = {
  private: { label: 'Частный дом', short: 'Частные' },
  apartment: { label: 'Многоквартирный', short: 'Многоквартирные' },
  commercial: { label: 'Коммерческое здание', short: 'Коммерческие' },
}

/** Цвет обводки коммерческих зданий на карте */
export const COMMERCIAL_OUTLINE = '#a855f7'

export const DOC_KINDS: Record<string, string> = {
  contract: 'Договор',
  act: 'Акт',
  estimate: 'Смета',
  scheme: 'Схема',
  photo: 'Фото',
  other: 'Другое',
}

export interface CoverageCity {
  id: number
  region_id: number
  name: string
  place?: string | null
  population: number
  lat: number
  lng: number
  zoom: number
}

export interface CoverageRegion {
  id: number
  name: string
  slug: string
  min_lng: number
  min_lat: number
  max_lng: number
  max_lat: number
  center_lng: number
  center_lat: number
  zoom: number
  max_zoom: number
  created_at: string
  cities: CoverageCity[]
  houses_total: number
  status_counts: Partial<Record<HouseStatus, number>>
}

export interface HouseShort {
  id: number
  region_id: number
  address: string
  name?: string | null
  kind?: HouseKind | null
  locality?: string | null
  status: HouseStatus
  lat: number
  lng: number
}

export interface CoverageDocument {
  id: number
  title: string
  kind: string
  original_name?: string | null
  content_type?: string | null
  size: number
  created_at: string
  uploader_name?: string | null
}

export interface EstimateItem {
  id?: number
  name: string
  unit: string
  quantity: number
  price: number
}

export interface House extends HouseShort {
  osm_id?: string | null
  street?: string | null
  housenumber?: string | null
  building?: string | null
  floors?: number | null
  entrances?: number | null
  flats?: number | null
  contact_name?: string | null
  contact_phone?: string | null
  notes?: string | null
  work_date?: string | null
  project_id?: number | null
  project_name?: string
  project_discipline?: string
  created_at: string
  updated_at: string
  geometry?: GeoJSON.Polygon | GeoJSON.MultiPolygon | null
  region_name: string
  city_name: string
  documents: CoverageDocument[]
  estimate_items: EstimateItem[]
  estimate_total: number
}

export type HouseUpdate = Partial<
  Pick<
    House,
    | 'name'
    | 'kind'
    | 'street'
    | 'housenumber'
    | 'address'
    | 'status'
    | 'floors'
    | 'entrances'
    | 'flats'
    | 'contact_name'
    | 'contact_phone'
    | 'notes'
    | 'work_date'
    | 'project_id'
    | 'geometry'
  >
>

export interface AddressHit {
  id: number
  region_id: number
  address: string
  name?: string | null
  city_name: string
  lat: number
  lng: number
  project_id?: number | null
}

export interface AlexandriaProject {
  id: number
  name: string
  address?: string | null
  client_name?: string | null
  documents: { id: number; title: string; type: string; created_at: string }[]
}

export function authHeaders(): Record<string, string> {
  const token = getToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { ...authHeaders(), ...((init?.headers as Record<string, string>) || {}) }
  if (init?.body && !(init.body instanceof FormData)) headers['Content-Type'] = 'application/json'
  const res = await fetch(`${getApiBase()}/coverage${path}`, { ...init, headers })
  if (res.status === 401) {
    window.location.href = '/login'
    throw new Error('Не авторизован')
  }
  if (!res.ok) {
    let msg = res.statusText
    try {
      const j = await res.json()
      if (typeof j.detail === 'string') msg = j.detail
    } catch {
      /* not json */
    }
    throw new Error(msg)
  }
  if (res.status === 204) return undefined as T
  return res.json()
}

export const coverageApi = {
  regions: () => req<CoverageRegion[]>('/regions'),
  region: (id: number) => req<CoverageRegion>(`/regions/${id}`),
  uploadRegion: (fd: FormData) => req<CoverageRegion>('/regions', { method: 'POST', body: fd }),
  deleteRegion: (id: number) => req<void>(`/regions/${id}`, { method: 'DELETE' }),
  addCity: (regionId: number, data: { name: string; lat: number; lng: number; zoom: number }) =>
    req<CoverageCity>(`/regions/${regionId}/cities`, { method: 'POST', body: JSON.stringify(data) }),
  deleteCity: (id: number) => req<void>(`/cities/${id}`, { method: 'DELETE' }),
  tilesUrl: (regionId: number) => `${getApiBase()}/coverage/regions/${regionId}/tiles/{z}/{x}/{y}.mvt`,
  housesInView: (regionId: number, bbox: [number, number, number, number], signal?: AbortSignal) =>
    req<GeoJSON.FeatureCollection & { truncated?: boolean }>(
      `/regions/${regionId}/houses.geojson?bbox=${bbox.map(v => v.toFixed(5)).join(',')}`,
      { signal },
    ),
  statusPoints: (regionId: number) => req<GeoJSON.FeatureCollection>(`/regions/${regionId}/status-points.geojson`),
  search: (regionId: number, q: string, near?: { lat: number; lng: number }) =>
    req<HouseShort[]>(
      `/regions/${regionId}/houses?${new URLSearchParams({
        q,
        limit: '30',
        ...(near ? { near: `${near.lat.toFixed(5)},${near.lng.toFixed(5)}` } : {}),
      })}`,
    ),
  createHouse: (regionId: number, data: HouseUpdate & { lat?: number; lng?: number }) =>
    req<House>(`/regions/${regionId}/houses`, { method: 'POST', body: JSON.stringify(data) }),
  house: (id: number) => req<House>(`/houses/${id}`),
  updateHouse: (id: number, data: HouseUpdate) =>
    req<House>(`/houses/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteHouse: (id: number) => req<void>(`/houses/${id}`, { method: 'DELETE' }),
  saveEstimate: (id: number, items: EstimateItem[]) =>
    req<House>(`/houses/${id}/estimate`, { method: 'PUT', body: JSON.stringify(items) }),
  uploadDocument: (houseId: number, file: File, title: string, kind: string) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('title', title)
    fd.append('kind', kind)
    return req<CoverageDocument>(`/houses/${houseId}/documents`, { method: 'POST', body: fd })
  },
  addresses: (q: string) => req<AddressHit[]>(`/addresses?${new URLSearchParams({ q, limit: '10' })}`),
  alexandriaProjects: (q: string) =>
    req<AlexandriaProject[]>(`/alexandria/projects?${new URLSearchParams({ q })}`),
  attach: (houseId: number, data: { document_ids: number[]; project_id?: number }) =>
    req<House>(`/houses/${houseId}/attach`, { method: 'POST', body: JSON.stringify(data) }),
  deleteDocument: (id: number) => req<void>(`/documents/${id}`, { method: 'DELETE' }),
  /** Скачивает документ с авторизацией и открывает его в новой вкладке. */
  openDocument: async (doc: CoverageDocument, download = false) => {
    const res = await fetch(`${getApiBase()}/coverage/documents/${doc.id}/file`, { headers: authHeaders() })
    if (!res.ok) throw new Error('Не удалось открыть документ')
    const url = URL.createObjectURL(await res.blob())
    const a = document.createElement('a')
    a.href = url
    if (download || !(doc.content_type || '').match(/^(application\/pdf|image\/)/)) a.download = doc.original_name || doc.title
    a.target = '_blank'
    a.rel = 'noopener'
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 60_000)
  },
}
