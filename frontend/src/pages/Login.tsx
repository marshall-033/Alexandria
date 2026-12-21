import { FormEvent, useState } from 'react'
import { Navigate } from 'react-router-dom'
import { Capacitor } from '@capacitor/core'
import { BarcodeFormat, BarcodeScanner } from '@capacitor-mlkit/barcode-scanning'
import { useAuth } from '../auth'
import { useBranding } from '../branding'
import { isNativeApp, setServerUrl } from '../config'
import { parseProWorksQr } from '../proworksQr'
import { t } from '../i18n'

type Tab = 'password' | 'qr'

export default function Login() {
  const { login, loginWithQrToken, user, loading } = useAuth()
  const branding = useBranding()
  const native = isNativeApp()
  const [tab, setTab] = useState<Tab>('password')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [qrToken, setQrToken] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (!loading && user) return <Navigate to="/" replace />

  const loginFromQrRaw = async (raw: string) => {
    const parsed = parseProWorksQr(raw)
    if (parsed.server) setServerUrl(parsed.server)
    await loginWithQrToken(parsed.token)
  }

  const onPasswordSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      await login(username, password)
    } catch (err) {
      setError(err instanceof Error ? err.message : t('Неверный логин или пароль'))
    } finally {
      setBusy(false)
    }
  }

  const onQrSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      await loginFromQrRaw(qrToken)
    } catch (err) {
      setError(err instanceof Error ? err.message : t('Не удалось войти по QR'))
    } finally {
      setBusy(false)
    }
  }

  const scanQr = async () => {
    setError('')
    if (!Capacitor.isNativePlatform()) {
      setError(t('Сканер камеры доступен в Android-приложении.'))
      return
    }
    setBusy(true)
    try {
      const { camera } = await BarcodeScanner.requestPermissions()
      if (camera !== 'granted' && camera !== 'limited') {
        throw new Error(t('Нужен доступ к камере для сканирования QR'))
      }
      document.body.classList.add('barcode-scanner-active')
      const { barcodes } = await BarcodeScanner.scan({
        formats: [BarcodeFormat.QrCode],
      })
      const raw = barcodes[0]?.rawValue || ''
      if (!raw) throw new Error(t('QR не распознан'))
      setQrToken(raw)
      await loginFromQrRaw(raw)
    } catch (err) {
      setError(err instanceof Error ? err.message : t('Не удалось отсканировать QR'))
    } finally {
      document.body.classList.remove('barcode-scanner-active')
      try {
        await BarcodeScanner.stopScan()
      } catch { /* ignore */ }
      setBusy(false)
    }
  }

  const passwordForm = (
    <form onSubmit={onPasswordSubmit}>
      <div className="form-group">
        <label>{t('Логин')}</label>
        <input value={username} onChange={e => setUsername(e.target.value)} autoFocus />
      </div>
      <div className="form-group">
        <label>{t('Пароль')}</label>
        <input type="password" value={password} onChange={e => setPassword(e.target.value)} />
      </div>
      {error && <div style={{ color: 'var(--red)', fontSize: '0.85rem', marginBottom: 12 }}>{error}</div>}
      <button className="btn btn-primary" style={{ width: '100%' }} disabled={busy || !username || !password}>
        {busy ? t('Вход...') : t('Войти')}
      </button>
    </form>
  )

  return (
    <div className="auth-screen">
      <div className="card stone pharos-frame" style={{ maxWidth: 440, width: '100%' }}>
        <div className="auth-brand">
          <img src={branding.logoUrl} alt={branding.siteName} />
          <h1>{branding.siteName}</h1>
          <p>{native ? t('Электромонтажные организации') : t('Система взаимодействия электромонтажной организации')}</p>
        </div>

        {/* Веб-сервер: только логин/пароль. QR — только в Android-приложении. */}
        {!native ? (
          passwordForm
        ) : (
          <>
            <div className="login-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                className={`login-tab${tab === 'password' ? ' active' : ''}`}
                onClick={() => { setTab('password'); setError('') }}
              >
                {t('Пароль')}
              </button>
              <button
                type="button"
                role="tab"
                className={`login-tab${tab === 'qr' ? ' active' : ''}`}
                onClick={() => { setTab('qr'); setError('') }}
              >
                {t('QR-код')}
              </button>
            </div>

            {tab === 'password' ? passwordForm : (
              <form onSubmit={onQrSubmit}>
                <p style={{ fontSize: 13, color: 'var(--muted)', marginTop: 0 }}>
                  {t('QR с компьютера подставляет сервер и входит без пароля. Пароль сотрудника не меняется.')}
                </p>
                <button
                  type="button"
                  className="btn btn-primary"
                  style={{ width: '100%', marginBottom: 12 }}
                  disabled={busy}
                  onClick={() => void scanQr()}
                >
                  {busy ? t('Сканер…') : t('Сканировать QR')}
                </button>
                <div className="form-group">
                  <label>{t('Токен / содержимое QR')}</label>
                  <textarea
                    value={qrToken}
                    onChange={e => setQrToken(e.target.value)}
                    rows={3}
                    placeholder={t('Вставьте содержимое QR…')}
                    style={{ width: '100%', resize: 'vertical', fontFamily: 'inherit' }}
                  />
                </div>
                {error && <div style={{ color: 'var(--red)', fontSize: '0.85rem', marginBottom: 12 }}>{error}</div>}
                <button className="btn btn-primary" style={{ width: '100%' }} disabled={busy || !qrToken.trim()}>
                  {busy ? t('Вход...') : t('Войти по QR')}
                </button>
              </form>
            )}

            <button
              type="button"
              className="btn btn-secondary"
              style={{ width: '100%', marginTop: 10 }}
              onClick={() => { window.location.href = '/server' }}
            >
              {t('Адрес сервера…')}
            </button>
          </>
        )}
      </div>
    </div>
  )
}
