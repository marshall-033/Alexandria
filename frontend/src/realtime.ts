import { useEffect, useRef } from 'react'
import { getToken } from './auth'
import { getWsUrl } from './config'

type SyncEvent = {
  type: string
  entity?: string
  project_id?: number
  task_id?: number
  title?: string
  body?: string
  kind?: string
  href?: string
}

const listeners = new Set<(ev: SyncEvent) => void>()

export function subscribeRealtime(fn: (ev: SyncEvent) => void) {
  listeners.add(fn)
  return () => { listeners.delete(fn) }
}

function emit(ev: SyncEvent) {
  listeners.forEach(fn => {
    try { fn(ev) } catch { /* ignore */ }
  })
}

/** Держит WebSocket к серверу и рассылает события обновления. */
export function useRealtimeSync(enabled: boolean) {
  const retryRef = useRef(0)

  useEffect(() => {
    if (!enabled) return
    let ws: WebSocket | null = null
    let closed = false
    let timer: number | undefined

    const connect = () => {
      if (closed) return
      const token = getToken()
      if (!token) return
      try {
        ws = new WebSocket(getWsUrl())
      } catch {
        schedule()
        return
      }
      ws.onopen = () => {
        retryRef.current = 0
        try {
          ws?.send(JSON.stringify({ type: 'auth', token }))
        } catch { /* ignore */ }
      }
      ws.onmessage = (msg) => {
        try {
          const data = JSON.parse(msg.data) as SyncEvent
          emit(data)
          // мягкий сигнал страницам: кастомное событие
          window.dispatchEvent(new CustomEvent('proworks-sync', { detail: data }))
        } catch { /* ignore */ }
      }
      ws.onclose = () => schedule()
      ws.onerror = () => { try { ws?.close() } catch { /* */ } }
    }

    const schedule = () => {
      if (closed) return
      const delay = Math.min(15000, 1000 * 2 ** retryRef.current)
      retryRef.current += 1
      timer = window.setTimeout(connect, delay)
    }

    connect()
    return () => {
      closed = true
      if (timer) clearTimeout(timer)
      try { ws?.close() } catch { /* */ }
    }
  }, [enabled])
}

/** Хук: перезагрузить данные при sync-событии */
export function useSyncReload(reload: () => void, entities?: string[]) {
  useEffect(() => {
    const onSync = (e: Event) => {
      const detail = (e as CustomEvent<SyncEvent>).detail
      if (!detail) return
      if (!entities || !detail.entity || entities.includes(detail.entity) || detail.type === 'ping') {
        if (detail.type === 'ping') return
        reload()
      }
    }
    window.addEventListener('proworks-sync', onSync)
    return () => window.removeEventListener('proworks-sync', onSync)
  }, [reload, entities])
}
