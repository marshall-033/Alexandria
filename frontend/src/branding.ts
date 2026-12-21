import { useEffect, useState } from 'react'
import { api } from './api'

export type Branding = {
  siteName: string
  logoUrl: string
}

// Логотип самого приложения в сайдбаре/топбаре — оригинальный тёмный маяк Александрии
// (отличается от светлого логотипа остальных сервисов). Не меняется настройками компании.
export const APP_LOGO = '/alexandria-logo-dark.png'

export const DEFAULT_BRANDING: Branding = {
  siteName: 'Alexandria',
  logoUrl: APP_LOGO,
}

export function isDefaultBrand(name?: string | null): boolean {
  const n = (name || '').trim().toLowerCase()
  return n === 'alexandria' || n === 'pro works'
}

export function useBranding() {
  const [branding, setBranding] = useState<Branding>(DEFAULT_BRANDING)

  useEffect(() => {
    let canceled = false
    api.settings.branding()
      .then((b) => {
        if (canceled) return
        setBranding({
          siteName: (b.site_name || '').trim() || DEFAULT_BRANDING.siteName,
          // Логотип компании (Настройки → Компания) идёт только в КП и документы,
          // интерфейс всегда показывает логотип Александрии.
          logoUrl: DEFAULT_BRANDING.logoUrl,
        })
      })
      .catch(() => {
        if (canceled) return
        setBranding(DEFAULT_BRANDING)
      })
    return () => { canceled = true }
  }, [])

  return branding
}
