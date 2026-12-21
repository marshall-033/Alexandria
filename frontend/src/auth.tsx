import { t } from './i18n'
import { createContext, useContext, useEffect, useState, ReactNode } from 'react'
import { clearServerUrl, getApiBase, getServerUrl, isNativeApp, needsServerSetup } from './config'
import { clearUpdateRemindLater } from './updateReminder'
import { clearAndroidUpdateRemindLater } from './androidUpdate'

export type UserRole = 'admin' | 'manager' | 'employee'

export interface AuthUser {
  id: number
  username: string
  full_name?: string
  phone?: string
  email?: string
  avatar_url?: string | null
  role: UserRole
  role_id?: number | null
  role_name?: string
  /** права роли из галочек (см. backend app/core/permissions.py) */
  permissions?: string[]
  disciplines?: string[]
  is_active: boolean
  must_change_password?: boolean
  password_expired?: boolean
  pdn_consent?: boolean
  marketing_consent?: boolean
  maintenance_mode?: boolean
  tour_completed?: boolean
}

interface AuthCtx {
  can: (perm: string) => boolean
  user: AuthUser | null
  token: string | null
  login: (username: string, password: string) => Promise<void>
  loginWithQrToken: (token: string) => Promise<void>
  logout: () => void
  refreshUser: () => Promise<void>
  isAdmin: boolean
  isManager: boolean
  isEmployee: boolean
  canEdit: boolean
  loading: boolean
  serverUrl: string
  needsServer: boolean
  changeServer: () => void
  /** После входа по QR нужен set-password без текущего пароля */
  needsSetPassword: boolean
  clearNeedsSetPassword: () => void
}

const AuthContext = createContext<AuthCtx | null>(null)
const TOKEN_KEY = 'proworks_token'
const QR_SET_PASSWORD_KEY = 'proworks_qr_set_password'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_KEY))
  const [user, setUser] = useState<AuthUser | null>(null)
  const [loading, setLoading] = useState(true)
  const [serverUrl, setServerUrlState] = useState(() => getServerUrl())
  const [needsSetPassword, setNeedsSetPassword] = useState(
    () => sessionStorage.getItem(QR_SET_PASSWORD_KEY) === '1'
  )

  useEffect(() => {
    if (needsServerSetup()) {
      setUser(null)
      setLoading(false)
      return
    }
    if (!token) {
      setUser(null)
      setLoading(false)
      return
    }
    fetch(`${getApiBase()}/auth/me`, { headers: { Authorization: `Bearer ${token}` } })
      .then(r => {
        if (!r.ok) throw new Error('auth')
        return r.json()
      })
      .then(setUser)
      .catch(() => {
        localStorage.removeItem(TOKEN_KEY)
        setToken(null)
        setUser(null)
      })
      .finally(() => setLoading(false))
  }, [token, serverUrl])

  const applyToken = (accessToken: string, fromQr = false) => {
    localStorage.setItem(TOKEN_KEY, accessToken)
    clearUpdateRemindLater()
    clearAndroidUpdateRemindLater()
    if (fromQr) {
      sessionStorage.setItem(QR_SET_PASSWORD_KEY, '1')
      setNeedsSetPassword(true)
    } else {
      sessionStorage.removeItem(QR_SET_PASSWORD_KEY)
      setNeedsSetPassword(false)
    }
    setToken(accessToken)
  }

  const login = async (username: string, password: string) => {
    const body = new URLSearchParams({ username, password })
    let res: Response
    try {
      res = await fetch(`${getApiBase()}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body,
      })
    } catch {
      throw new Error(
        t('Сервер не отвечает ({v0}). Проверьте, что контейнеры запущены и адрес сервера верный.', { v0: getApiBase() })
      )
    }
    if (res.status === 401) throw new Error(t('Неверный логин или пароль'))
    if (!res.ok) {
      const detail = await res.text().catch(() => '')
      throw new Error(t('Ошибка входа ({v0}){v1}', { v0: res.status, v1: detail ? `: ${detail.slice(0, 120)}` : '' }))
    }
    const data = await res.json()
    applyToken(data.access_token, false)
  }

  const loginWithQrToken = async (rawToken: string) => {
    const token = rawToken.trim()
    if (!token) throw new Error(t('Вставьте или отсканируйте токен'))
    let res: Response
    try {
      res = await fetch(`${getApiBase()}/auth/qr-login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token }),
      })
    } catch {
      throw new Error(
        t('Сервер не отвечает ({v0}). Проверьте адрес сервера.', { v0: getApiBase() })
      )
    }
    if (!res.ok) {
      const detail = await res.text().catch(() => '')
      throw new Error(
        res.status === 401 || res.status === 400
          ? t('Токен недействителен или истёк')
          : t('Ошибка QR-входа ({v0}){v1}', { v0: res.status, v1: detail ? `: ${detail.slice(0, 120)}` : '' })
      )
    }
    const data = await res.json()
    applyToken(data.access_token, false)
  }

  const logout = () => {
    localStorage.removeItem(TOKEN_KEY)
    sessionStorage.removeItem(QR_SET_PASSWORD_KEY)
    setNeedsSetPassword(false)
    setToken(null)
    setUser(null)
    // В APK выход = сброс сервера (отдельной «Сменить сервер» нет).
    if (isNativeApp()) {
      clearServerUrl()
      setServerUrlState('')
      window.location.href = '/server'
    }
  }

  const changeServer = () => {
    localStorage.removeItem(TOKEN_KEY)
    sessionStorage.removeItem(QR_SET_PASSWORD_KEY)
    setNeedsSetPassword(false)
    setToken(null)
    setUser(null)
    clearServerUrl()
    setServerUrlState('')
  }

  const refreshUser = async () => {
    if (!token || needsServerSetup()) return
    const res = await fetch(`${getApiBase()}/auth/me`, { headers: { Authorization: `Bearer ${token}` } })
    if (!res.ok) throw new Error('auth')
    setUser(await res.json())
  }

  const perms = new Set(user?.permissions || [])
  const can = (perm: string) => perms.has(perm)
  // прежние флаги — теперь из галочек роли
  const isAdmin = can('settings.company') || can('system.updates')
  const isManager = can('projects.assign')
  const isEmployee = !!user && !can('projects.prices')

  return (
    <AuthContext.Provider value={{
      user, token, login, loginWithQrToken, logout, refreshUser,
      isAdmin: !!isAdmin,
      isManager: !!isManager,
      isEmployee: !!isEmployee,
      canEdit: can('projects.edit'),
      can,
      loading,
      serverUrl,
      needsServer: needsServerSetup(),
      changeServer: () => {
        changeServer()
        window.location.href = '/server'
      },
      needsSetPassword,
      clearNeedsSetPassword: () => {
        sessionStorage.removeItem(QR_SET_PASSWORD_KEY)
        setNeedsSetPassword(false)
      },
    }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth outside provider')
  return ctx
}

export function getToken() {
  return localStorage.getItem(TOKEN_KEY)
}
