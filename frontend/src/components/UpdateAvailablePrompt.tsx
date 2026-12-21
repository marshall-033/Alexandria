import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { isUpdateSnoozed, snoozeUpdate } from '../updateReminder'
import { t } from '../i18n'

const UPDATE_MS_KEY = 'proworks_update_started_ms'

/**
 * При входе директора: проверка канала обновлений.
 * Если есть новая версия — модалка «Установить» / «Напомнить позже».
 * «Напомнить позже» скрывает до следующего логина (sessionStorage + сброс на login).
 */
export default function UpdateAvailablePrompt() {
  const { isAdmin, user } = useAuth()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [info, setInfo] = useState<{
    current_version: string
    latest_version: string
    can_apply?: boolean
    changelog?: string[]
  } | null>(null)

  useEffect(() => {
    if (!isAdmin || !user || user.must_change_password) return
    let cancelled = false
    api.updates
      .check()
      .then(r => {
        if (cancelled || !r.update_available || r.error) return
        if (isUpdateSnoozed(r.latest_version)) return
        setInfo({
          current_version: r.current_version,
          latest_version: r.latest_version,
          can_apply: r.can_apply,
          // В диалоге — только актуальное (на старых клиентах канал мог отдавать всю историю).
          changelog: (r.remote?.changelog || []).filter(line => {
            const head = line.split(':')[0]?.trim() || ''
            if (!head || !/^\d/.test(head)) return false
            return true
          }).slice(0, 3),
        })
        setOpen(true)
      })
      .catch(() => null)
    return () => { cancelled = true }
  }, [isAdmin, user])

  if (!open || !info) return null

  const remindLater = () => {
    snoozeUpdate(info.latest_version)
    setOpen(false)
  }

  const install = async () => {
    if (busy) return
    if (!info.can_apply) {
      setOpen(false)
      navigate('/settings')
      return
    }
    setBusy(true)
    setError('')
    const startedMs = Date.now()
    localStorage.setItem(UPDATE_MS_KEY, String(startedMs))
    try {
      const job = await api.updates.apply()
      if (job.status === 'failed') {
        localStorage.removeItem(UPDATE_MS_KEY)
        setBusy(false)
        setError(job.message || t('Не удалось запустить установку'))
        return
      }
      setOpen(false)
      navigate('/settings', {
        replace: false,
        state: { updateInstall: { startedMs, job } },
      })
    } catch (e) {
      localStorage.removeItem(UPDATE_MS_KEY)
      setBusy(false)
      setError(e instanceof Error ? e.message : t('Не удалось запустить установку'))
    }
  }

  return (
    <div
      className="modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="update-prompt-title"
      style={{ zIndex: 1200 }}
    >
      <div className="modal update-prompt-modal" onClick={e => e.stopPropagation()}>
        <div className="modal-title" id="update-prompt-title">{t('Доступна новая версия')}</div>
        <p className="update-prompt-lead">
          {t('Установите обновление Alexandria, чтобы получить исправления и новые возможности.')}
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
        {!info.can_apply && (
          <p className="update-prompt-hint">
            {t('Автоустановка недоступна на этом сервере — откройте Настройки для деталей.')}
          </p>
        )}
        {error && (
          <p className="update-prompt-hint" style={{ color: 'var(--red, #b91c1c)' }}>{error}</p>
        )}
        <div className="modal-actions">
          <button type="button" className="btn btn-secondary" onClick={remindLater} disabled={busy}>
            {t('Напомнить позже')}
          </button>
          <button type="button" className="btn btn-primary" onClick={() => void install()} disabled={busy}>
            {busy
              ? t('Запуск…')
              : info.can_apply
                ? t('Установить')
                : t('Открыть настройки')}
          </button>
        </div>
      </div>
    </div>
  )
}
