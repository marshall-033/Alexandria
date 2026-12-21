/** Базовый URL API. В браузере на том же хосте — пусто (прокси /api). В приложении — полный адрес сервера. */

const SERVER_KEY = 'proworks_server_url'

export function getServerUrl(): string {
  return (localStorage.getItem(SERVER_KEY) || '').replace(/\/+$/, '')
}

export function setServerUrl(url: string) {
  const clean = url.trim().replace(/\/+$/, '')
  if (clean) localStorage.setItem(SERVER_KEY, clean)
  else localStorage.removeItem(SERVER_KEY)
}

export function clearServerUrl() {
  localStorage.removeItem(SERVER_KEY)
}

/** Префикс для REST: либо `https://host:3080/api`, либо `/api` */
export function getApiBase(): string {
  const server = getServerUrl()
  if (server) return `${server}/api`
  return '/api'
}

/** WebSocket URL к тому же серверу (токен передаётся первым сообщением, не в query). */
export function getWsUrl(_token?: string | null): string {
  const server = getServerUrl()
  let base: string
  if (server) {
    base = server.replace(/^http/, 'ws')
  } else if (typeof window !== 'undefined') {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    base = `${proto}//${window.location.host}`
  } else {
    base = 'ws://localhost'
  }
  return `${base}/api/ws`
}

export function isNativeApp(): boolean {
  const w = window as unknown as {
    Capacitor?: { isNativePlatform?: () => boolean }
  }
  if (w.Capacitor?.isNativePlatform?.()) return true
  // Capacitor WebView / file protocol
  if (typeof window !== 'undefined') {
    const proto = window.location.protocol
    if (proto === 'capacitor:' || proto === 'file:') return true
  }
  return !!localStorage.getItem('proworks_force_native')
}

/** Нативному приложению всегда нужен адрес сервера */
export function needsServerSetup(): boolean {
  if (getServerUrl()) return false
  return isNativeApp()
}
