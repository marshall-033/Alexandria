import { FormEvent, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Capacitor } from '@capacitor/core'
import { BarcodeFormat, BarcodeScanner } from '@capacitor-mlkit/barcode-scanning'
import { useAuth } from '../auth'
import { useBranding } from '../branding'
import { getServerUrl, isNativeApp, setServerUrl } from '../config'
import { parseProWorksQr } from '../proworksQr'
import { t } from '../i18n'

type Tab = 'server' | 'qr'

export default function ServerSetup() {
  const navigate = useNavigate()
  const branding = useBranding()
  const { loginWithQrToken } = useAuth()
  const existing = getServerUrl()
  const [tab, setTab] = useState<Tab>(isNativeApp() ? 'qr' : 'server')
  const [url, setUrl] = useState(existing || '')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const testAndSave = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      let base = url.trim().replace(/\/+$/, '')
      if (!/^https?:\/\//i.test(base)) base = `http://${base}`
      const res = await fetch(`${base}/api/health`, { signal: AbortSignal.timeout(8000) })
      if (!res.ok) throw new Error(t('Сервер ответил ошибкой'))
      const data = await res.json()
      if (data.status !== 'ok') throw new Error(t('Неверный ответ health'))
      setServerUrl(base)
      navigate('/login', { replace: true })
    } catch {
      setError(t('Не удалось подключиться. Проверьте адрес и что сервер доступен из сети.'))
    } finally {
      setBusy(false)
    }
  }

  const applyQr = async (raw: string) => {
    const parsed = parseProWorksQr(raw)
    if (!parsed.server) {
      throw new Error(t('В QR нет адреса сервера. Попросите админа сгенерировать новый QR.'))
    }
    const res = await fetch(`${parsed.server}/api/health`, { signal: AbortSignal.timeout(8000) })
    if (!res.ok) throw new Error(t('Сервер из QR недоступен'))
    const data = await res.json()
    if (data.status !== 'ok') throw new Error(t('Неверный ответ health'))
    setServerUrl(parsed.server)
    await loginWithQrToken(parsed.token)
    navigate('/', { replace: true })
  }

  const scanQr = async () => {
    setError('')
    if (!Capacitor.isNativePlatform()) {
      setError(t('Сканер доступен в Android-приложении.'))
      return
    }
    setBusy(true)
    try {
      const { camera } = await BarcodeScanner.requestPermissions()
      if (camera !== 'granted' && camera !== 'limited') {
        throw new Error(t('Нужен доступ к камере'))
      }
      document.body.classList.add('barcode-scanner-active')
      const { barcodes } = await BarcodeScanner.scan({
        formats: [BarcodeFormat.QrCode],
      })
      const raw = barcodes[0]?.rawValue || ''
      if (!raw) throw new Error(t('QR не распознан'))
      await applyQr(raw)
    } catch (err) {
      setError(err instanceof Error ? err.message : t('Не удалось войти по QR'))
    } finally {
      document.body.classList.remove('barcode-scanner-active')
      try {
        await BarcodeScanner.stopScan()
      } catch { /* ignore */ }
      setBusy(false)
    }
  }

  return (
    <div className="auth-screen">
      <div className="card" style={{ width: 420, maxWidth: '100%', padding: 32 }}>
        <div className="auth-brand">
          <img src={branding.logoUrl} alt={branding.siteName} />
          <h1>{branding.siteName}</h1>
          <p>{t('Подключение к вашему серверу')}</p>
        </div>

        {isNativeApp() && (
          <div className="login-tabs" role="tablist" style={{ marginBottom: 16 }}>
            <button
              type="button"
              role="tab"
              className={`login-tab${tab === 'qr' ? ' active' : ''}`}
              onClick={() => { setTab('qr'); setError('') }}
            >
              {t('QR-код')}
            </button>
            <button
              type="button"
              role="tab"
              className={`login-tab${tab === 'server' ? ' active' : ''}`}
              onClick={() => { setTab('server'); setError('') }}
            >
              {t('Адрес сервера')}
            </button>
          </div>
        )}

        {(!isNativeApp() || tab === 'server') && (
          <form onSubmit={testAndSave}>
            <div className="form-group">
              <label>{t('Адрес сервера')}</label>
              <input
                value={url}
                onChange={e => setUrl(e.target.value)}
                placeholder="http://192.168.1.10:3080"
                autoFocus={!isNativeApp() || tab === 'server'}
              />
              <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 6 }}>
                {t('Затем войдите логином и паролем. Либо отсканируйте QR сотрудника.')}
              </div>
            </div>
            {error && tab === 'server' && (
              <div style={{ color: 'var(--red)', fontSize: '0.85rem', marginBottom: 12 }}>{error}</div>
            )}
            <button className="btn btn-primary" style={{ width: '100%' }} disabled={busy || !url.trim()}>
              {busy ? t('Проверка...') : t('Подключиться')}
            </button>
          </form>
        )}

        {isNativeApp() && tab === 'qr' && (
          <div>
            <p style={{ fontSize: 13, color: 'var(--muted)', marginBottom: 14, lineHeight: 1.45 }}>
              {t('Отсканируйте QR из раздела «Сотрудники» на компьютере — адрес сервера и вход подставятся сами, без логина и пароля.')}
            </p>
            {error && (
              <div style={{ color: 'var(--red)', fontSize: '0.85rem', marginBottom: 12 }}>{error}</div>
            )}
            <button
              type="button"
              className="btn btn-primary"
              style={{ width: '100%' }}
              disabled={busy}
              onClick={() => void scanQr()}
            >
              {busy ? t('Сканирование…') : t('Сканировать QR')}
            </button>
          </div>
        )}

        {existing && (
          <button
            type="button"
            className="btn btn-secondary"
            style={{ width: '100%', marginTop: 8 }}
            onClick={() => navigate('/login')}
          >
            {t('Отмена')}
          </button>
        )}
      </div>
    </div>
  )
}
