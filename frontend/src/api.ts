import { t } from './i18n'
import { getToken } from './auth'
import { getApiBase, getServerUrl, isNativeApp } from './config'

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
    if (!window.location.pathname.includes('/login') && !window.location.pathname.includes('/server')) {
      window.location.href = '/login'
    }
    throw new Error(t('Не авторизован'))
  }
  if (res.status === 402) {
    // Веб-админ активирует ключ на сервере; мобильный клиент только видит отказ.
    if (isNativeApp()) {
      if (!window.location.pathname.includes('/denied')) {
        window.location.href = '/denied'
      }
      throw new Error(t('В доступе отказано'))
    }
    if (!window.location.pathname.includes('/activate')) {
      window.location.href = '/activate'
    }
    throw new Error(t('Требуется активация лицензии'))
  }
  if (res.status === 503 && res.headers.get('X-Maintenance-Mode')) {
    if (!window.location.pathname.includes('/maintenance')) {
      window.location.href = '/maintenance'
    }
    throw new Error(t('Система на техобслуживании'))
  }
  if (!res.ok) {
    const err = await res.text()
    const fail = (msg: string) => Object.assign(new Error(msg), { status: res.status })
    try {
      const j = JSON.parse(err) as { detail?: unknown }
      if (typeof j.detail === 'string') throw fail(t(j.detail))
      if (Array.isArray(j.detail) && j.detail.length) {
        // ошибки проверки данных (422): берём человекочитаемые сообщения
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

/** Абсолютный URL для скачивания файлов с выбранного сервера */
/** Комплект РД по ГОСТ: ссылка на DXF и итог проверки оформления */
export type ReportState = 'none' | 'pending' | 'ok' | 'rework' | 'fixed'
export interface ReportPhoto {
  id: number; filename: string; caption: string | null; target: string
  uploaded_at: string | null; uploaded_by: number | null; uploaded_by_name: string | null
}
export interface ReportTarget {
  key: string; kind: 'point' | 'panel'; point_id: string | null; type: string; label: string
  floor: string | null; floor_name: string; room: string; line: string | null
  state: ReportState; photos: ReportPhoto[]
  mark: { status: 'ok' | 'rework'; note: string | null; by: string | null; at: string | null } | null
}
export interface ReportData {
  targets: ReportTarget[]; orphans: ReportPhoto[]; status: string | null; can_submit: boolean
  counts: Record<'total' | ReportState, number>
}

export interface GostExtra { dxf_url?: string; font_missing?: boolean; problems?: string[] }

export function absoluteUrl(path: string): string {
  if (path.startsWith('http')) return path
  const server = getServerUrl()
  if (server) return `${server}${path.startsWith('/') ? '' : '/'}${path}`
  return path
}

export const api = {
  health: () => request<{ status: string; version?: string }>('/health'),

  auth: {
    me: () => request<import('./auth').AuthUser>('/auth/me'),
    updateMe: (data: { full_name?: string; phone?: string; email?: string }) =>
      request<import('./auth').AuthUser>('/auth/me', { method: 'PATCH', body: JSON.stringify(data) }),
    uploadAvatar: async (file: File) => {
      const fd = new FormData()
      fd.append('file', file)
      return request<import('./auth').AuthUser>('/auth/me/avatar', { method: 'POST', body: fd })
    },
    deleteAvatar: () => request<import('./auth').AuthUser>('/auth/me/avatar', { method: 'DELETE' }),
    completeTour: () => request<import('./auth').AuthUser>('/auth/me/tour-complete', { method: 'POST' }),
    profile: (id: number) =>
      request<{
        id: number
        username: string
        full_name?: string | null
        phone?: string | null
        email?: string | null
        avatar_url?: string | null
        role: string
        is_active: boolean
      }>(`/auth/users/${id}/profile`),
    users: () => request<import('./auth').AuthUser[]>('/auth/users'),
    employees: () => request<import('./auth').AuthUser[]>('/auth/employees'),
    managers: () => request<import('./auth').AuthUser[]>('/auth/managers'),
    createUser: (data: {
      username: string
      password: string
      full_name?: string
      phone?: string
      email?: string
      role: string
      role_id?: number
      pdn_consent?: boolean
      marketing_consent?: boolean
    }) =>
      request('/auth/users', { method: 'POST', body: JSON.stringify(data) }),
    roles: () => request<import('./types').RoleInfo[]>('/auth/roles'),
    permissionCatalog: () => request<import('./types').PermissionCatalog>('/auth/permissions'),
    createRole: (data: import('./types').RoleInput) =>
      request<import('./types').RoleInfo>('/auth/roles', { method: 'POST', body: JSON.stringify(data) }),
    updateRole: (id: number, data: import('./types').RoleInput) =>
      request<import('./types').RoleInfo>(`/auth/roles/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    deleteRole: (id: number) => request<void>(`/auth/roles/${id}`, { method: 'DELETE' }),
    setUserRole: (userId: number, roleId: number) =>
      request<import('./auth').AuthUser>(`/auth/users/${userId}`, { method: 'PUT', body: JSON.stringify({ role_id: roleId }) }),
    createQrToken: (userId: number) =>
      request<{ token: string; expires_at?: string }>(`/auth/users/${userId}/qr-token`, { method: 'POST' }),
    qrLogin: (data: { token: string; phone?: string }) =>
      request<{ access_token: string; token_type?: string }>(`/auth/qr-login`, { method: 'POST', body: JSON.stringify(data) }),
    setPassword: (data: { new_password: string; confirm_password: string }) =>
      request<import('./auth').AuthUser>(`/auth/set-password`, { method: 'POST', body: JSON.stringify(data) }),
    changePassword: (data: { current_password: string; new_password: string }) =>
      request<import('./auth').AuthUser>('/auth/change-password', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    updateUser: (id: number, data: Record<string, unknown>) =>
      request(`/auth/users/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    deleteUser: (id: number) => request<void>(`/auth/users/${id}`, { method: 'DELETE' }),
    promotePreview: (id: number) =>
      request<{
        user: import('./auth').AuthUser
        projects: { id: number; name: string; address?: string | null }[]
      }>(`/auth/users/${id}/promote-preview`),
    promoteManager: (id: number, data: { assign_projects?: boolean }) =>
      request<{
        user: import('./auth').AuthUser
        projects_assigned: number
        access_cleared: number
        project_names: string[]
      }>(`/auth/users/${id}/promote-manager`, {
        method: 'POST',
        body: JSON.stringify(data),
      }),
  },

  stats: () => request<import('./types').DashboardStats>('/projects/stats'),

  clients: {
    list: () => request<import('./types').Client[]>('/clients'),
    create: (data: Partial<import('./types').Client>) =>
      request<import('./types').Client>('/clients', { method: 'POST', body: JSON.stringify(data) }),
    update: (id: number, data: Partial<import('./types').Client>) =>
      request<import('./types').Client>(`/clients/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    delete: (id: number) => request<void>(`/clients/${id}`, { method: 'DELETE' }),
  },

  projects: {
    list: () => request<import('./types').ProjectSummary[]>('/projects'),
    get: (id: number) => request<import('./types').Project>(`/projects/${id}`),
    create: (data: {
      name: string
      address?: string
      lat?: number
      lng?: number
      client_id?: number
      tier?: string
      template?: string
      discipline?: string
      include_amortization?: boolean
      new_client?: {
        name: string
        phone?: string
        email?: string
        address?: string
        pdn_consent?: boolean
        marketing_consent?: boolean
        publish_consent?: boolean
      }
    }) => request<import('./types').Project>('/projects', { method: 'POST', body: JSON.stringify(data) }),
    update: (id: number, data: Record<string, unknown>) =>
      request<import('./types').Project>(`/projects/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
    markDocsSigned: (id: number) =>
      request<import('./types').Project>(`/projects/${id}/mark-docs-signed`, { method: 'POST' }),
    delete: (id: number) => request<void>(`/projects/${id}`, { method: 'DELETE' }),
    plan: (id: number) => request<import('./components/plan/planModel').PlanState>(`/projects/${id}/plan`),
    planRoutes: (id: number) =>
      request<import('./components/plan/planModel').PlanRoutes>(`/projects/${id}/plan/routes`),
    savePlan: (id: number, rev: number, data: import('./components/plan/planModel').PlanDoc) =>
      request<import('./components/plan/planModel').PlanState>(`/projects/${id}/plan`, {
        method: 'PUT', body: JSON.stringify({ rev, data }),
      }),
    recalculate: (id: number) =>
      request<import('./types').Project>(`/projects/${id}/recalculate`, { method: 'POST' }),
    addConsumer: (projectId: number, roomId: number, data: Record<string, unknown>) =>
      request<import('./types').Project>(`/projects/${projectId}/rooms/${roomId}/consumers`, {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    updateConsumer: (projectId: number, consumerId: number, data: Record<string, unknown>) =>
      request<import('./types').Project>(`/projects/${projectId}/consumers/${consumerId}`, {
        method: 'PUT',
        body: JSON.stringify(data),
      }),
    deleteConsumer: (projectId: number, consumerId: number) =>
      request<import('./types').Project>(`/projects/${projectId}/consumers/${consumerId}`, { method: 'DELETE' }),
    updateCableLine: (projectId: number, lineId: number, data: Record<string, unknown>) =>
      request<import('./types').Project>(`/projects/${projectId}/cable-lines/${lineId}`, {
        method: 'PUT',
        body: JSON.stringify(data),
      }),
    updatePanelItem: (projectId: number, itemId: number, data: Record<string, unknown>) =>
      request<import('./types').Project>(`/projects/${projectId}/panel-items/${itemId}`, {
        method: 'PUT',
        body: JSON.stringify(data),
      }),
    addPanelItem: (projectId: number, data: Record<string, unknown>) =>
      request<import('./types').Project>(`/projects/${projectId}/panel-items`, {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    deletePanelItem: (projectId: number, itemId: number) =>
      request<import('./types').Project>(`/projects/${projectId}/panel-items/${itemId}`, { method: 'DELETE' }),
    addRoom: (projectId: number, data: { name: string; area_m2?: number }) =>
      request<import('./types').Project>(`/projects/${projectId}/rooms`, {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    updateRoom: (projectId: number, roomId: number, data: { name?: string; area_m2?: number | null }) =>
      request<import('./types').Project>(`/projects/${projectId}/rooms/${roomId}`, { method: 'PATCH', body: JSON.stringify(data) }),
    deleteRoom: (projectId: number, roomId: number) =>
      request<import('./types').Project>(`/projects/${projectId}/rooms/${roomId}`, { method: 'DELETE' }),
    addConsumable: (projectId: number, data: Record<string, unknown>) =>
      request<import('./types').Project>(`/projects/${projectId}/consumables`, {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    updateConsumable: (projectId: number, itemId: number, data: Record<string, unknown>) =>
      request<import('./types').Project>(`/projects/${projectId}/consumables/${itemId}`, {
        method: 'PUT',
        body: JSON.stringify(data),
      }),
    deleteConsumable: (projectId: number, itemId: number) =>
      request<import('./types').Project>(`/projects/${projectId}/consumables/${itemId}`, { method: 'DELETE' }),
    addEstimateItem: (projectId: number, data: Record<string, unknown>) =>
      request<import('./types').Project>(`/projects/${projectId}/estimate-items`, {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    updateEstimateItem: (projectId: number, itemId: number, data: Record<string, unknown>) =>
      request<import('./types').Project>(`/projects/${projectId}/estimate-items/${itemId}`, {
        method: 'PUT',
        body: JSON.stringify(data),
      }),
    deleteEstimateItem: (projectId: number, itemId: number) =>
      request<import('./types').Project>(`/projects/${projectId}/estimate-items/${itemId}`, { method: 'DELETE' }),
    generateDoc: (projectId: number, type: string) =>
      request<{ id: number; title: string; url: string } & GostExtra>(`/projects/${projectId}/documents/${type}`, {
        method: 'POST',
      }),
    listAccess: (projectId: number) =>
      request<{ id: number; project_id: number; user_id: number; username?: string; full_name?: string }[]>(
        `/projects/${projectId}/access`,
      ),
    setAccess: (projectId: number, user_ids: number[]) =>
      request(`/projects/${projectId}/access`, {
        method: 'PUT',
        body: JSON.stringify({ user_ids }),
      }),
    submitReview: (projectId: number) =>
      request<import('./types').Project>(`/projects/${projectId}/submit-review`, { method: 'POST' }),
    downloadDoc: async (url: string, filename: string) => {
      const token = getToken()
      const res = await fetch(absoluteUrl(url), { headers: token ? { Authorization: `Bearer ${token}` } : {} })
      if (!res.ok) throw new Error(t('Не удалось скачать документ'))
      const blob = await res.blob()
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = filename
      a.click()
      URL.revokeObjectURL(a.href)
    },
    /** Генерация + blob URL для превью в iframe */
    previewDoc: async (projectId: number, type: string) => {
      const doc = await request<{ id: number; title: string; url: string }>(
        `/projects/${projectId}/documents/${type}`,
        { method: 'POST' },
      )
      const token = getToken()
      const res = await fetch(absoluteUrl(doc.url), {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
      if (!res.ok) throw new Error(t('Не удалось открыть документ'))
      const blob = await res.blob()
      const blobUrl = URL.createObjectURL(blob)
      return { ...doc, blobUrl, blob } as typeof doc & GostExtra & { blobUrl: string; blob: Blob }
    },
  },

  materials: {
    list: (params?: { product_type?: string; category_id?: number; q?: string }) => {
      const qs = new URLSearchParams()
      if (params?.product_type) qs.set('product_type', params.product_type)
      if (params?.category_id != null) qs.set('category_id', String(params.category_id))
      if (params?.q) qs.set('q', params.q)
      const s = qs.toString()
      return request<import('./types').Material[]>(`/materials${s ? `?${s}` : ''}`)
    },
    types: () => request<{ id: string; name: string; builtin?: boolean }[]>('/materials/types'),
    createType: (data: { name: string; id?: string }) =>
      request<{ id: string; name: string; builtin?: boolean }>('/materials/types', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    deleteType: (id: string) => request<void>(`/materials/types/${id}`, { method: 'DELETE' }),
    categories: () => request<{ id: number; name: string }[]>('/materials/categories'),
    createCategory: (data: { name: string }) =>
      request<{ id: number; name: string; sort_order: number }>('/materials/categories', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    deleteCategory: (id: number) => request<void>(`/materials/categories/${id}`, { method: 'DELETE' }),
    renameCategory: (id: number, name: string) =>
      request<{ id: number; name: string; sort_order: number }>(`/materials/categories/${id}`, {
        method: 'PUT',
        body: JSON.stringify({ name }),
      }),
    create: (data: Record<string, unknown>) =>
      request<import('./types').Material>('/materials', { method: 'POST', body: JSON.stringify(data) }),
    update: (id: number, data: Partial<{
      category_id: number
      product_type: string
      name: string
      brand: string
      unit: string
      price_budget: number
      price_standard: number
      price_premium: number
      sku: string
      price: number
    }>) =>
      request<import('./types').Material>(`/materials/${id}`, { method: 'PUT', body: JSON.stringify(data), keepalive: true }),
    delete: (id: number) => request<void>(`/materials/${id}`, { method: 'DELETE' }),
  },

  works: {
    list: (params?: { section?: string; q?: string }) => {
      const qs = new URLSearchParams()
      if (params?.section) qs.set('section', params.section)
      if (params?.q) qs.set('q', params.q)
      const s = qs.toString()
      return request<import('./types').WorkPrice[]>(`/works${s ? `?${s}` : ''}`)
    },
    sections: () => request<string[]>('/works/sections'),
    create: (data: { section?: string; name: string; unit?: string; price?: number }) =>
      request<import('./types').WorkPrice>('/works', { method: 'POST', body: JSON.stringify(data) }),
    update: (id: number, data: Partial<{ section: string; name: string; unit: string; price: number }>) =>
      request<import('./types').WorkPrice>(`/works/${id}`, { method: 'PUT', body: JSON.stringify(data), keepalive: true }),
    delete: (id: number) => request<void>(`/works/${id}`, { method: 'DELETE' }),
  },

  settings: {
    get: () => request<import('./types').CompanySettings>('/settings'),
    update: (data: Partial<import('./types').CompanySettings>) =>
      request<import('./types').CompanySettings>('/settings', { method: 'PUT', body: JSON.stringify(data) }),
    branding: () => request<{ site_name: string; logo_url: string }>('/branding'),
    uploadLogo: async (file: File) => {
      const token = getToken()
      const form = new FormData()
      form.append('file', file)
      const res = await fetch(`${getApiBase()}/settings/logo`, {
        method: 'POST',
        body: form,
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
      if (!res.ok) {
        const err = await res.text().catch(() => '')
        throw new Error(err || `HTTP ${res.status}`)
      }
      return res.json() as Promise<import('./types').CompanySettings>
    },
    gostFont: () => request<{ installed: boolean; name: string | null }>('/settings/gost-font'),
    deleteGostFont: () => request<{ installed: boolean; name: string | null }>('/settings/gost-font', { method: 'DELETE' }),
    uploadGostFont: async (file: File) => {
      const token = getToken()
      const form = new FormData()
      form.append('file', file)
      const res = await fetch(`${getApiBase()}/settings/gost-font`, {
        method: 'POST',
        body: form,
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
      if (!res.ok) {
        const err = await res.json().catch(() => null) as { detail?: string } | null
        throw new Error(err?.detail ? t(err.detail) : `HTTP ${res.status}`)
      }
      return res.json() as Promise<{ installed: boolean; name: string | null }>
    },
  },

  onboarding: {
    status: () => request<{ step: string; completed: boolean }>('/onboarding/status'),
    language: (language: string) =>
      request<{ step: string }>('/onboarding/language', { method: 'POST', body: JSON.stringify({ language }) }),
    catalog: (q = '') =>
      request<import('./types').CatalogRegion[]>(`/onboarding/catalog${q ? `?q=${encodeURIComponent(q)}` : ''}`),
    coverage: (catalog_region_ids: number[]) =>
      request<{ step: string; jobs: { id: number; catalog_region_id: number; name: string }[] }>(
        '/onboarding/coverage',
        { method: 'POST', body: JSON.stringify({ catalog_region_ids }) },
      ),
    organization: (data: {
      company_name?: string
      inn?: string
      phone?: string
      email?: string
      address?: string
    }) => request<{ step: string }>('/onboarding/organization', { method: 'POST', body: JSON.stringify(data) }),
    director: (data: { username: string; password: string; full_name: string }) =>
      request<{ step: string }>('/onboarding/director', { method: 'POST', body: JSON.stringify(data) }),
    complete: () => request<{ completed: boolean }>('/onboarding/complete', { method: 'POST' }),
  },

  regionCatalog: {
    available: (q = '') =>
      request<import('./types').CatalogRegion[]>(`/region-catalog/available${q ? `?q=${encodeURIComponent(q)}` : ''}`),
    import: (catalog_region_id: number) =>
      request<import('./types').RegionImportJob>('/region-catalog/import', {
        method: 'POST',
        body: JSON.stringify({ catalog_region_id }),
      }),
    jobs: () => request<import('./types').RegionImportJob[]>('/region-catalog/jobs'),
    job: (id: number) => request<import('./types').RegionImportJob>(`/region-catalog/jobs/${id}`),
    updates: () => request<import('./types').RegionCatalogUpdate[]>('/region-catalog/updates'),
  },

  maintenance: {
    status: () =>
      request<{ enabled: boolean; enabled_at?: string | null; enabled_by_name?: string | null }>(
        '/maintenance/status',
      ),
    toggle: (enabled: boolean) =>
      request<{ enabled: boolean; enabled_at?: string | null; enabled_by_name?: string | null }>(
        '/maintenance/toggle',
        { method: 'POST', body: JSON.stringify({ enabled }) },
      ),
  },

  updates: {
    check: () =>
      request<{
        current_version: string
        latest_version: string
        update_available: boolean
        can_apply?: boolean
        apply_hint?: string | null
        remote?: { changelog?: string[]; released_at?: string; version?: string }
        error?: string | null
      }>('/updates/check'),
    apply: () =>
      request<{
        status: string
        message?: string
        started_at?: string
        finished_at?: string
        log?: string
      }>('/updates/apply', { method: 'POST' }),
    status: () =>
      request<{
        status: string
        message?: string
        log?: string
        started_at?: string
        finished_at?: string
        elapsed_sec?: number
        elapsed_hint_min?: string
      }>('/updates/status'),
  },

  android: {
    info: () =>
      request<{
        version: string
        versionCode: number
        changelog?: string[]
        download_path: string
        error?: string | null
      }>('/android/info'),
    check: (version: string, versionCode: number) =>
      request<{
        current_version: string
        current_version_code: number
        latest_version: string
        latest_version_code: number
        update_available: boolean
        download_path: string
        remote?: { changelog?: string[]; version?: string; versionCode?: number }
        error?: string | null
      }>(`/android/check?version=${encodeURIComponent(version)}&versionCode=${versionCode}`),
  },

  racks: {
    get: (projectId: number) => request<RacksData>(`/projects/${projectId}/racks`),
    update: (projectId: number, rackId: string,
      body: { name?: string | null; sku?: string | null; reset?: boolean } & RackOverride) =>
      request<RacksData>(`/projects/${projectId}/racks/${encodeURIComponent(rackId)}`, { method: 'PUT', body: JSON.stringify(body) }),
  },
  report: {
    get: (projectId: number) => request<ReportData>(`/projects/${projectId}/report`),
    upload: (projectId: number, target: string, file: Blob, caption = '') => {
      const form = new FormData()
      form.append('target', target)
      form.append('caption', caption)
      form.append('file', file, file instanceof File ? file.name : 'photo.jpg')
      return request<{ id: number; filename: string }>(`/projects/${projectId}/report/photos`, { method: 'POST', body: form })
    },
    caption: (projectId: number, photoId: number, caption: string) =>
      request<{ ok: boolean }>(`/projects/${projectId}/report/photos/${photoId}`, { method: 'PATCH', body: JSON.stringify({ caption }) }),
    deletePhoto: (projectId: number, photoId: number) =>
      request<void>(`/projects/${projectId}/report/photos/${photoId}`, { method: 'DELETE' }),
    mark: (projectId: number, target: string, status: 'ok' | 'rework' | null, note = '') =>
      request<{ ok: boolean }>(`/projects/${projectId}/report/marks`, { method: 'PUT', body: JSON.stringify({ target, status, note }) }),
    acceptAll: (projectId: number) => request<{ accepted: number }>(`/projects/${projectId}/report/accept`, { method: 'POST' }),
    returnRework: (projectId: number) =>
      request<{ returned: number; notified: number }>(`/projects/${projectId}/report/return`, { method: 'POST' }),
  },

  photos: {
    list: (projectId: number) => request<import('./types').Photo[]>(`/projects/${projectId}/photos`),
    upload: async (projectId: number, file: File, caption = '') => {
      const token = getToken()
      const form = new FormData()
      form.append('file', file)
      form.append('caption', caption)
      const res = await fetch(`${getApiBase()}/projects/${projectId}/photos`, {
        method: 'POST',
        body: form,
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
      if (!res.ok) throw new Error(t('Не удалось загрузить фото'))
      return res.json() as Promise<import('./types').Photo>
    },
    updateCaption: async (projectId: number, photoId: number, caption: string) => {
      const token = getToken()
      const form = new FormData()
      form.append('caption', caption)
      const res = await fetch(`${getApiBase()}/projects/${projectId}/photos/${photoId}`, {
        method: 'PATCH',
        body: form,
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
      if (!res.ok) throw new Error(t('Не удалось сохранить подпись'))
      return res.json() as Promise<import('./types').Photo>
    },
    delete: (projectId: number, photoId: number) =>
      request<void>(`/projects/${projectId}/photos/${photoId}`, { method: 'DELETE' }),
  },

  templates: () => request<Record<string, { name: string; area_m2: number }[]>>('/templates'),

  geo: {
    geocode: (q: string) =>
      request<{ lat: number; lng: number; display_name: string }>(
        `/geo/geocode?q=${encodeURIComponent(q)}`,
      ),
  },

  tasks: {
    list: (status?: string) =>
      request<import('./types').CrmTask[]>(`/tasks${status ? `?status=${status}` : ''}`),
    create: (data: {
      title: string
      assignee_id: number
      project_id?: number
      kind?: string
      due_at?: string
    }) =>
      request<import('./types').CrmTask>('/tasks', { method: 'POST', body: JSON.stringify(data) }),
    update: (id: number, data: Record<string, unknown>) =>
      request<import('./types').CrmTask>(`/tasks/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  },

  chats: {
    list: () => request<import('./types').ChatSummary[]>('/chats'),
    unreadTotal: () => request<{ total: number }>('/chats/unread-total'),
    directory: () =>
      request<{ id: number; username: string; full_name?: string; role: string; avatar_url?: string | null }[]>('/chats/directory'),
    open: (userId: number) =>
      request<import('./types').ChatSummary>('/chats', {
        method: 'POST',
        body: JSON.stringify({ user_id: userId }),
      }),
    markRead: (chatId: number, messageId?: number) =>
      request<{ ok: boolean; last_read_message_id?: number }>(`/chats/${chatId}/read`, {
        method: 'POST',
        body: JSON.stringify({ message_id: messageId ?? null }),
      }),
    messages: (chatId: number) =>
      request<import('./types').ChatMessage[]>(`/chats/${chatId}/messages`),
    send: (chatId: number, body: string, projectId?: number, replyToId?: number) =>
      request<import('./types').ChatMessage>(`/chats/${chatId}/messages`, {
        method: 'POST',
        body: JSON.stringify({
          body,
          project_id: projectId ?? null,
          reply_to_id: replyToId ?? null,
        }),
      }),
    edit: (chatId: number, messageId: number, body: string) =>
      request<import('./types').ChatMessage>(`/chats/${chatId}/messages/${messageId}`, {
        method: 'PATCH',
        body: JSON.stringify({ body }),
      }),
    remove: (chatId: number, messageId: number) =>
      request<import('./types').ChatMessage>(`/chats/${chatId}/messages/${messageId}`, {
        method: 'DELETE',
      }),
    deleteChat: (chatId: number) =>
      request<{ ok: boolean }>(`/chats/${chatId}`, {
        method: 'DELETE',
      }),
  },
}

/** Шкафы слаботочки (тот же расчёт, что смета и РД сетей связи) */
export interface RackEquip {
  des: string; kind: string; sku: string; name: string; units: number; u_from: number
  ports: number; poe_ports: number; sfp: number; power_w: number; note: string; hosts: string[]
  key: string; auto: boolean; customer: boolean; material_id: number | null
}
export interface RackCatalogItem {
  id: number; name: string; brand: string | null; sku: string | null; kind: string
  units: number; ports: number; poe_ports: number; sfp: number; power_w: number
}
/** Замена позиции / добавленное оборудование (как хранится в правках шкафа) */
export interface RackSpec {
  id?: string; kind?: string; material_id?: number | null; name?: string; customer?: boolean
  units?: number; ports?: number; poe_ports?: number; sfp?: number; power_w?: number; remove?: boolean
}
export interface RackOverride { items?: Record<string, RackSpec>; extra?: RackSpec[]; order?: string[] }
export interface RackPort {
  line: string; kind: string; room: string; name: string; length: number
  panel: string; panel_port: number; switch: string; switch_port: string
}
export interface RackLink { a: string; a_port: string; b: string; b_port: string; medium: string; note: string }
export interface Rack {
  id: string; name: string; place: string; main: boolean; kind: 'rack' | 'box'; sku: string; model: string
  size_u: number; mount: string; used_u: number
  trunk: { to: string; length: number; medium: string; cable: string; unknown: boolean } | null
  equipment: RackEquip[]; ports: RackPort[]; links: RackLink[]; outlets: { des: string; name: string; w: number }[]
  removed: { key: string; name: string }[]; edited: boolean; override: RackOverride
}
export interface RacksData {
  small: boolean
  models: { sku: string; units: number; name: string; mount: string }[]
  racks: Rack[]
  catalog: RackCatalogItem[]
}
