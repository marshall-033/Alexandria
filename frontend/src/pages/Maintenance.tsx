import { useEffect } from 'react'
import { useBranding } from '../branding'
import { api } from '../api'
import { t } from '../i18n'

/** Показывается всем, кроме администраторов, пока включён режим техобслуживания. */
export default function Maintenance() {
  const branding = useBranding()

  useEffect(() => {
    const id = window.setInterval(() => {
      // /auth/me всегда доступен (в т.ч. в техобслуживании) — так и узнаём, что режим сняли.
      api.auth
        .me()
        .then(u => {
          if (!u.maintenance_mode) window.location.href = '/'
        })
        .catch(() => null)
    }, 15_000)
    return () => window.clearInterval(id)
  }, [])

  return (
    <div className="auth-screen">
      <div className="card" style={{ width: 420, maxWidth: '92vw', padding: 32 }}>
        <div className="auth-brand">
          <img src={branding.logoUrl} alt={branding.siteName} />
          <h1>{branding.siteName}</h1>
          <p>{t('Техобслуживание')}</p>
        </div>
        <p style={{ fontSize: 14, color: 'var(--text)', lineHeight: 1.45, marginBottom: 20 }}>
          {t('Система временно на техобслуживании. Доступ есть только у администраторов. Попробуйте зайти чуть позже — страница обновится автоматически.')}
        </p>
      </div>
    </div>
  )
}
