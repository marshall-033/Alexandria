import { useEffect, useState } from 'react'
import { absoluteUrl } from '../api'
import { getToken } from '../auth'
import { t } from '../i18n'

/** <img> с Bearer — фото больше не отдаются анонимно. */
export default function AuthImage({
  src,
  alt = '',
  className,
  style,
}: {
  src: string
  alt?: string
  className?: string
  style?: React.CSSProperties
}) {
  const [blobUrl, setBlobUrl] = useState<string | null>(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    let cancelled = false
    let objectUrl: string | null = null
    const token = getToken()
    setError(false)
    setBlobUrl(null)

    fetch(absoluteUrl(src), {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then(r => {
        if (!r.ok) throw new Error('load')
        return r.blob()
      })
      .then(blob => {
        if (cancelled) return
        objectUrl = URL.createObjectURL(blob)
        setBlobUrl(objectUrl)
      })
      .catch(() => {
        if (!cancelled) setError(true)
      })

    return () => {
      cancelled = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [src])

  if (error) {
    return (
      <div className={className} style={{ ...style, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--muted)', fontSize: 12 }}>
        {t('нет доступа')}
      </div>
    )
  }
  if (!blobUrl) {
    return (
      <div className={className} style={{ ...style, background: 'var(--surface2)' }} aria-hidden />
    )
  }
  return <img src={blobUrl} alt={alt} className={className} style={style} />
}
