import { useState } from 'react'
import * as QRCode from 'qrcode'
import { api } from '../../api'
import { getServerUrl, isNativeApp } from '../../config'
import { useTour } from '../../components/Tour'
import { t } from '../../i18n'

function androidApkPublicUrl(): string {
  const server = getServerUrl()
  if (server) return `${server}/api/android/apk`
  if (typeof window !== 'undefined') return `${window.location.origin}/api/android/apk`
  return '/api/android/apk'
}

export default function HelpSection() {
  const { restart } = useTour()
  const [qrOpen, setQrOpen] = useState(false)
  const [qrImage, setQrImage] = useState<string | null>(null)
  const [qrBusy, setQrBusy] = useState(false)
  const [androidVersion, setAndroidVersion] = useState<string | null>(null)

  const openAndroidQr = async () => {
    setQrBusy(true)
    setQrOpen(true)
    setQrImage(null)
    try {
      const info = await api.android.info()
      setAndroidVersion(info.version)
      setQrImage(await QRCode.toDataURL(androidApkPublicUrl(), { margin: 1, width: 320, errorCorrectionLevel: 'M' }))
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось подготовить QR'))
      setQrOpen(false)
    } finally {
      setQrBusy(false)
    }
  }

  return (
    <>
      <section className="card settings-card">
        <h2 className="settings-card-title">{t('Тур по разделам')}</h2>
        <p className="settings-card-hint">
          {t('Короткая подсказка по основным разделам приложения — панель управления, объекты, каталог и регионы покрытия.')}
        </p>
        <div className="settings-actions">
          <button type="button" className="btn btn-secondary" onClick={restart}>
            {t('Показать тур заново')}
          </button>
        </div>
      </section>

      <section className="card settings-card">
        <h2 className="settings-card-title">{t('Руководство пользователя')}</h2>
        <p className="settings-card-hint">
          {t('16 глав со скриншотами: объекты, расчёт, документы, покрытие, роли и настройки. Откройте в браузере или скачайте PDF и раздайте команде.')}
        </p>
        <div className="settings-actions">
          <a className="btn btn-primary" href="/guide/alexandria-rukovodstvo.html" target="_blank" rel="noopener noreferrer">
            {t('Открыть')}
          </a>
          <a className="btn btn-secondary" href="/guide/alexandria-rukovodstvo.pdf" download="Alexandria-rukovodstvo.pdf">
            {t('Скачать PDF')}
          </a>
        </div>
      </section>

      <section className="card settings-card">
        <h2 className="settings-card-title">{t('Связь с разработчиком')}</h2>
        <p className="settings-card-hint">
          {t('Если хотите поблагодарить или предложить что-нибудь — пишите.')}
        </p>
        <div className="settings-actions">
          <a className="btn btn-primary" href="https://t.me/marshall033" target="_blank" rel="noopener noreferrer">
            Telegram
          </a>
          <a className="btn btn-secondary" href="https://github.com/marshall-033/alexandria" target="_blank" rel="noopener noreferrer">
            GitHub
          </a>
        </div>
      </section>

      {/* Блок «скачать Android» только на веб-портале — в APK это бессмысленно */}
      {!isNativeApp() && (
        <section className="card settings-card">
          <h2 className="settings-card-title">{t('Приложение для Android')}</h2>
          <p className="settings-card-hint">
            {t('QR-код ведёт на этот сервер и сразу начинает скачивание APK. При установке разрешите установку из этого источника.')}
          </p>
          <div className="settings-actions">
            <button type="button" className="btn btn-primary" onClick={openAndroidQr} disabled={qrBusy}>
              {qrBusy ? t('Готовим…') : t('Показать QR-код')}
            </button>
            <a className="btn btn-secondary" href={androidApkPublicUrl()} download="Alexandria.apk">
              {t('Скачать на компьютер')}
            </a>
          </div>
        </section>
      )}

      {!isNativeApp() && qrOpen && (
        <div className="modal-overlay" role="dialog" aria-modal="true" aria-labelledby="android-qr-title" onClick={() => setQrOpen(false)}>
          <div className="modal update-prompt-modal" onClick={e => e.stopPropagation()}>
            <div className="modal-title" id="android-qr-title">{t('Скачать Alexandria для Android')}</div>
            <p className="update-prompt-lead">
              {t('Наведите камеру телефона на код — начнётся скачивание APK')}{androidVersion ? t(' (версия {v0})', { v0: androidVersion }) : ''}.
            </p>
            <div className="android-qr-wrap">
              {qrImage ? (
                <img src={qrImage} alt={t('QR для скачивания Android APK')} className="android-qr-image" />
              ) : (
                <div className="empty" style={{ padding: 24 }}>{t('Загрузка QR…')}</div>
              )}
            </div>
            <p className="update-prompt-hint" style={{ wordBreak: 'break-all' }}>{androidApkPublicUrl()}</p>
            <div className="modal-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setQrOpen(false)}>
                {t('Закрыть')}
              </button>
              <a className="btn btn-primary" href={androidApkPublicUrl()} download="Alexandria.apk">
                {t('Скачать APK')}
              </a>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
