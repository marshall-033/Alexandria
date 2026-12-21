import { getToken } from './auth'
import { getApiBase } from './config'

export interface SupplierSettings {
  price_auto_update: boolean
  price_update_days: number
  price_policy: 'min' | 'priority'
  price_last_run_at: string | null
  running: boolean
}

export interface Supplier {
  id: number
  name: string
  site_url: string
  search_url: string
  catalog_urls: string | null
  enabled: boolean
  fetch_mode: 'http' | 'browser'
  auth_type: 'none' | 'form' | 'cookies'
  login_url: string
  login_user: string
  has_password: boolean
  has_cookies: boolean
  user_selector: string
  pass_selector: string
  submit_selector: string
  price_selector: string
  price_regex: string
  priority: number
  brands: string | null
  last_run_at: string | null
  last_status: string | null
  offers_total: number
  offers_ok: number
  offers_not_found: number
  offers_error: number
}

export interface SupplierInput {
  name?: string
  site_url?: string
  search_url?: string
  catalog_urls?: string
  enabled?: boolean
  fetch_mode?: 'http' | 'browser'
  auth_type?: 'none' | 'form' | 'cookies'
  login_url?: string
  login_user?: string
  password?: string
  clear_password?: boolean
  cookies?: string
  clear_cookies?: boolean
  user_selector?: string
  pass_selector?: string
  submit_selector?: string
  price_selector?: string
  price_regex?: string
  priority?: number
  brands?: string
}

export interface SupplierTestResult {
  ok: boolean
  status?: string | null
  price?: number | null
  url?: string | null
  error?: string | null
}

export interface SupplierOffer {
  id: number
  material_id: number
  material_name: string
  sku: string | null
  article: string
  url: string | null
  price: number | null
  pack_qty?: number
  status: string
  error: string | null
  checked_at: string | null
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const token = getToken()
  const headers: Record<string, string> = {
    ...(options?.headers as Record<string, string> || {}),
  }
  if (!(options?.body instanceof FormData)) {
    headers['Content-Type'] = headers['Content-Type'] || 'application/json'
  }
  if (token) headers.Authorization = `Bearer ${token}`

  const res = await fetch(`${getApiBase()}${path}`, { ...options, headers })
  if (res.status === 401) {
    localStorage.removeItem('proworks_token')
    if (!window.location.pathname.includes('/login')) window.location.href = '/login'
    throw new Error('Не авторизован')
  }
  if (!res.ok) {
    const err = await res.text()
    const fail = (msg: string) => Object.assign(new Error(msg), { status: res.status })
    try {
      const j = JSON.parse(err) as { detail?: unknown }
      if (typeof j.detail === 'string') throw fail(j.detail)
      if (Array.isArray(j.detail) && j.detail.length) {
        const msgs = j.detail
          .map(d => (d && typeof d === 'object' && 'msg' in d ? String((d as { msg: unknown }).msg) : ''))
          .map(m => m.replace(/^Value error,\s*/, ''))
          .filter(Boolean)
        if (msgs.length) throw fail(Array.from(new Set(msgs)).join('; '))
      }
    } catch (e) {
      if (e instanceof Error && e.name !== 'SyntaxError') throw e
    }
    throw fail(err || res.statusText)
  }
  if (res.status === 204) return undefined as T
  return res.json()
}

export const suppliersApi = {
  settings: () => request<SupplierSettings>('/suppliers/settings'),
  updateSettings: (data: Partial<Pick<SupplierSettings, 'price_auto_update' | 'price_update_days' | 'price_policy'>>) =>
    request<SupplierSettings>('/suppliers/settings', { method: 'PUT', body: JSON.stringify(data) }),
  list: () => request<Supplier[]>('/suppliers'),
  create: (data: SupplierInput) =>
    request<Supplier>('/suppliers', { method: 'POST', body: JSON.stringify(data) }),
  update: (id: number, data: SupplierInput) =>
    request<Supplier>(`/suppliers/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  remove: (id: number) => request<void>(`/suppliers/${id}`, { method: 'DELETE' }),
  sync: (supplier_ids?: number[]) =>
    request<{ started: true }>('/suppliers/sync', {
      method: 'POST',
      body: JSON.stringify(supplier_ids ? { supplier_ids } : {}),
    }),
  test: (id: number, article: string) =>
    request<SupplierTestResult>(`/suppliers/${id}/test`, {
      method: 'POST',
      body: JSON.stringify({ article }),
    }),
  offers: (id: number, status?: string) =>
    request<SupplierOffer[]>(`/suppliers/${id}/offers${status ? `?status=${encodeURIComponent(status)}` : ''}`),
  updateOffer: (id: number, offerId: number, data: { article?: string; url?: string }) =>
    request<SupplierOffer>(`/suppliers/${id}/offers/${offerId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    }),
}
