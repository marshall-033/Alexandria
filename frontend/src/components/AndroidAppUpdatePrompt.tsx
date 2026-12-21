import { useEffect, useState } from 'react'
import { App } from '@capacitor/app'
import { Capacitor } from '@capacitor/core'
import { Directory, Filesystem } from '@capacitor/filesystem'
import { FileOpener } from '@capacitor-community/file-opener'
import { absoluteUrl, api } from '../api'
import { isNativeApp } from '../config'
import { isAndroidUpdateSnoozed, snoozeAndroidUpdate } from '../androidUpdate'
import { t } from '../i18n'

/**
 * На Android: проверка канала APK и модалка «Установить» в стиле портала.
 * Скачивает APK с сервера (/api/android/apk) и открывает системный установщик.
 */
export default function AndroidAppUpdatePrompt() {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [info, setInfo] = useState<{
    current_version: string
    latest_version: string
    changelog?: string[]
    download_path: string
  } | null>(null)

  useEffect(() => {
    if (!isNativeApp() || !Capacitor.isNativePlatform()) return
    let cancelled = false
    ;(async () => {
      try {
        const appInfo = await App.getInfo()
        const version = appInfo.version || '0'
        const build = Number(appInfo.build || 0)
        const r = await api.android.check(version, build)
        if (cancelled || !r.update_available || r.error) return
        if (isAndroidUpdateSnoozed(r.latest_version)) return
        setInfo({
          current_version: r.current_version,
          latest_version: r.latest_version,
          download_path: r.download_path || '/api/android/apk',
          changelog: (r.remote?.changelog || []).slice(0, 3),
        })
        setOpen(true)
      } catch {
        /* нет сети / ещё нет сервера */
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  if (!open || !info) return null

  const remindLater = () => {
    snoozeAndroidUpdate(info.latest_version)
    setOpen(false)
  }

  const install = async () => {
    if (busy) return
    setBusy(true)
    setError('')
    setProgress(0)
    try {
      const path = info.download_path.startsWith('/') ? info.download_path : `/${info.download_path}`
      const finalUrl = absoluteUrl(path)
      const res = await fetch(finalUrl)
      if (!res.ok) throw new Error(t('Не удалось скачать APK'))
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
      const fileName = `Pro-Works-${info.latest_version}.apk`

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
      setOpen(false)
    } catch (e) {
      setError(e instanceof Error ? e.message : t('Ошибка установки'))
      setBusy(false)
      setProgress(null)
    }
  }

  return (
    <div className="modal-overlay" role="dialog" aria-modal="true" aria-labelledby="android-update-title">
      <div className="modal update-prompt-modal" onClick={e => e.stopPropagation()}>
        <div className="modal-title" id="android-update-title">{t('Доступно обновление приложения')}</div>
        <p className="update-prompt-lead">
          {t('Новая версия Alexandria для Android. Скачается с вашего сервера — останется нажать «Установить» в системе.')}
        </p>
        <div className="update-prompt-versions">
          <div>{t('Сейчас:')} <b>{info.current_version}</b></div>
          <div>{t('Новая:')} <b>{info.latest_version}</b></div>
        </div>
        {info.changelog && info.changelog.length > 0 && (
          <ul className="update-prompt-changelog">
            {info.changelog.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        )}
        {progress != null && (
          <div className="android-update-progress" aria-live="polite">
            <div className="android-update-progress-bar" style={{ width: `${progress}%` }} />
            <span>{progress < 100 ? t('Загрузка {v0}%', { v0: progress }) : t('Открытие установщика…')}</span>
          </div>
        )}
        {error && <p className="update-prompt-hint" style={{ color: 'var(--red)' }}>{error}</p>}
        <div className="modal-actions">
          <button type="button" className="btn btn-secondary" onClick={remindLater} disabled={busy}>
            {t('Напомнить позже')}
          </button>
          <button type="button" className="btn btn-primary" onClick={install} disabled={busy}>
            {busy ? (progress != null && progress < 100 ? t('Скачивание…') : t('Установка…')) : t('Установить')}
          </button>
        </div>
      </div>
    </div>
  )
}
