import { useEffect, useState } from 'react'
import { App } from '@capacitor/app'
import { Capacitor } from '@capacitor/core'
import { Directory, Filesystem } from '@capacitor/filesystem'
import { FileOpener } from '@capacitor-community/file-opener'
import { absoluteUrl } from '../api'
import { getApiBase, getServerUrl, isNativeApp } from '../config'
import { t } from '../i18n'

function versionParts(v: string): number[] {
  return String(v)
    .split('.')
    .map(p => parseInt(p.replace(/\D/g, '') || '0', 10) || 0)
}

function isNewer(server: string, app: string): boolean {
  const a = versionParts(server)
  const b = versionParts(app)
  const n = Math.max(a.length, b.length)
  for (let i = 0; i < n; i++) {
    const x = a[i] || 0
    const y = b[i] || 0
    if (x > y) return true
    if (x < y) return false
  }
  return false
}

/**
 * Мобильный клиент смотрит только на версию своего сервера (не канал обновлений портала).
 * Если сервер новее APK — блокирует работу и по кнопке качает APK с канала (через сервер/apk_url).
 */
export default function AndroidVersionGate({ children }: { children: React.ReactNode }) {
  const [block, setBlock] = useState<{
    appVersion: string
    serverVersion: string
    apkUrl: string
  } | null>(null)
  const [checking, setChecking] = useState(true)
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState<number | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!isNativeApp() || !Capacitor.isNativePlatform() || !getServerUrl()) {
      setChecking(false)
      return
    }
    let cancelled = false
    ;(async () => {
      try {
        const appInfo = await App.getInfo()
        const appVersion = appInfo.version || '0'
        const res = await fetch(`${getApiBase()}/health`)
        if (!res.ok) throw new Error('health')
        // Спрашиваем у клиентского сервера версию APK, которую он считает актуальной
        // (не канал обновлений портала и не версию Docker-сервера).
        const health = await res.json() as {
          version?: string
          android?: { version?: string; apk_url?: string }
        }
        const serverVersion = (health.android?.version || '').trim()
        if (!serverVersion || cancelled) return
        if (!isNewer(serverVersion, appVersion)) return
        const apkUrl = (health.android?.apk_url || '').trim() || absoluteUrl('/android/apk')
        setBlock({ appVersion, serverVersion, apkUrl })
      } catch {
        /* офлайн — не блокируем */
      } finally {
        if (!cancelled) setChecking(false)
      }
    })()
    return () => { cancelled = true }
  }, [])

  const install = async () => {
    if (!block || busy) return
    setBusy(true)
    setError('')
    setProgress(0)
    try {
      // Сначала пробуем apk_url из канала; при ошибке — прокси сервера /api/android/apk
      const candidates = [
        block.apkUrl,
        absoluteUrl('/android/apk'),
      ].filter((u, i, arr) => u && arr.indexOf(u) === i)

      let res: Response | null = null
      let lastErr = t('Не удалось скачать APK')
      for (const url of candidates) {
        try {
          const r = await fetch(url)
          if (r.ok) {
            res = r
            break
          }
          lastErr = `HTTP ${r.status}`
        } catch (e) {
          lastErr = e instanceof Error ? e.message : lastErr
        }
      }
      if (!res) throw new Error(lastErr)

      const total = Number(res.headers.get('content-length') || 0)
      const reader = res.body?.getReader()
      if (!reader) throw new Error(t('Нет потока загрузки'))

      const chunks: Uint8Array[] = []
      let received = 0
      for (;;) {
        const { done, value } = await reader.read()
        if (done) break
        if (value) {
          chunks.push(value)
          received += value.length
          if (total > 0) setProgress(Math.min(99, Math.round((received / total) * 100)))
        }
      }

      const merged = new Uint8Array(received)
      let offset = 0
      for (const c of chunks) {
        merged.set(c, offset)
        offset += c.length
      }

      let binary = ''
      const step = 0x8000
      for (let i = 0; i < merged.length; i += step) {
        binary += String.fromCharCode(...merged.subarray(i, i + step))
      }
      const base64 = btoa(binary)
      const fileName = `Alexandria-${block.serverVersion}.apk`
      const written = await Filesystem.writeFile({
        path: fileName,
        data: base64,
        directory: Directory.Cache,
      })
      setProgress(100)
      await FileOpener.open({
        filePath: written.uri,
        contentType: 'application/vnd.android.package-archive',
        openWithDefault: true,
      })
    } catch (e) {
      setError(e instanceof Error ? e.message : t('Ошибка установки'))
      setBusy(false)
      setProgress(null)
    }
  }

  if (!isNativeApp()) return <>{children}</>
  if (checking) return <div className="empty">{t('Проверка версии…')}</div>
  if (!block) return <>{children}</>

  return (
    <div className="auth-screen">
      <div className="card" style={{ width: 420, maxWidth: '92vw', padding: 32 }}>
        <div className="modal-title" style={{ borderBottom: 'none', marginBottom: 8, paddingBottom: 0 }}>
          {t('Требуется обновление приложения')}
        </div>
        <p className="update-prompt-lead">
          {t('Клиентский сервер сообщает, что нужна более новая версия приложения. Скачивается APK с канала обновлений.')}
        </p>
        <div className="update-prompt-versions">
          <div>{t('На телефоне:')} <b>{block.appVersion}</b></div>
          <div>{t('Нужна версия:')} <b>{block.serverVersion}</b></div>
        </div>
        {progress != null && (
          <div className="android-update-progress" aria-live="polite">
            <div className="android-update-progress-bar" style={{ width: `${progress}%` }} />
            <span>{progress < 100 ? t('Загрузка {v0}%', { v0: progress }) : t('Открытие установщика…')}</span>
          </div>
        )}
        {error && <p className="update-prompt-hint" style={{ color: 'var(--red)' }}>{error}</p>}
        <button
          type="button"
          className="btn btn-primary"
          style={{ width: '100%', marginTop: 16 }}
          onClick={() => void install()}
          disabled={busy}
        >
          {busy ? (progress != null && progress < 100 ? t('Скачивание…') : t('Установка…')) : t('Обновить')}
        </button>
      </div>
    </div>
  )
}
