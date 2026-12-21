import { t } from '../i18n'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { subscribeRealtime } from '../realtime'

export type AppNotification = {
  id: string
  title: string
  body?: string
  kind?: string
  href?: string
  project_id?: number
  task_id?: number
}

let nid = 0

export default function NotificationToasts() {
  const [items, setItems] = useState<AppNotification[]>([])
  const navigate = useNavigate()

  useEffect(() => {
    return subscribeRealtime(ev => {
      if (ev.type !== 'notification') return
      const raw = ev as AppNotification & { type: string; href?: string }
      const id = `n-${Date.now()}-${++nid}`
      const item: AppNotification = {
        id,
        title: raw.title || t('Уведомление'),
        body: raw.body,
        kind: raw.kind,
        href: raw.href,
        project_id: raw.project_id,
        task_id: raw.task_id,
      }
      setItems(prev => [item, ...prev].slice(0, 5))
      window.setTimeout(() => {
        setItems(prev => prev.filter(x => x.id !== id))
      }, 8000)
    })
  }, [])

  if (items.length === 0) return null

  return (
    <div className="toast-stack" aria-live="polite">
      {items.map(n => (
        <button
          key={n.id}
          type="button"
          className={`toast toast-${n.kind || 'info'}`}
          onClick={() => {
            setItems(prev => prev.filter(x => x.id !== n.id))
            if (n.href) navigate(n.href)
            else if (n.project_id) navigate(`/projects/${n.project_id}`)
          }}
        >
          <div className="toast-title">{n.title}</div>
          {n.body && <div className="toast-body">{n.body}</div>}
          <span className="toast-close" aria-hidden>×</span>
        </button>
      ))}
    </div>
  )
}
