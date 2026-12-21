import { FormEvent, useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { t } from '../i18n'

/** Модалка принудительной смены пароля (bootstrap или после QR). */
export default function ForcePasswordChange() {
  const { user, logout, needsSetPassword, clearNeedsSetPassword } = useAuth()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [next2, setNext2] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const mustChange = !!user?.must_change_password
  if (!mustChange) return null

  const qrMode = needsSetPassword
  const expired = !!user?.password_expired

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    if (next !== next2) {
      setError(t('Пароли не совпадают'))
      return
    }
    if (next.length < 8) {
      setError(t('Пароль не короче 8 символов'))
      return
    }
    setBusy(true)
    try {
      if (qrMode) {
        await api.auth.setPassword({ new_password: next, confirm_password: next2 })
        clearNeedsSetPassword()
      } else {
        await api.auth.changePassword({ current_password: current, new_password: next })
      }
      window.location.reload()
    } catch (err) {
      setError(err instanceof Error ? err.message : t('Не удалось сменить пароль'))
    } finally {
      setBusy(false)
    }
  }

  const canSubmit = qrMode ? !!next && !!next2 : !!current && !!next

  return (
    <div className="modal-overlay" style={{ zIndex: 2000 }}>
      <form className="modal" onSubmit={onSubmit} style={{ maxWidth: 420 }}>
        <div className="modal-title">{qrMode ? t('Задайте пароль') : expired ? t('Срок действия пароля истёк — придумайте новый') : t('Смените пароль')}</div>
        <p style={{ fontSize: 13, color: 'var(--muted)', marginTop: 0 }}>
          {qrMode
            ? t('Вход по QR выполнен. Задайте свой пароль для следующих входов (не менее 8 символов, заглавная, цифра и спецсимвол).')
            : expired
              ? t('Срок действия пароля истёк — придумайте новый (не менее 8 символов, заглавная, цифра и спецсимвол).')
              : t('Учётная запись создана со стартовым паролем. Задайте свой (не менее 8 символов, заглавная, цифра и спецсимвол). Хранение — bcrypt.')}
        </p>
        {!qrMode && (
          <div className="form-group">
            <label>{t('Текущий пароль')}</label>
            <input type="password" value={current} onChange={e => setCurrent(e.target.value)} autoFocus />
          </div>
        )}
        <div className="form-group">
          <label>{t('Новый пароль')}</label>
          <input
            type="password"
            value={next}
            onChange={e => setNext(e.target.value)}
            autoFocus={qrMode}
          />
        </div>
        <div className="form-group">
          <label>{t('Ещё раз')}</label>
          <input type="password" value={next2} onChange={e => setNext2(e.target.value)} />
        </div>
        {error && <div style={{ color: 'var(--red)', fontSize: 13, marginBottom: 10 }}>{error}</div>}
        <div className="modal-actions">
          <button type="button" className="btn btn-secondary" onClick={logout}>{t('Выйти')}</button>
          <button type="submit" className="btn btn-primary" disabled={busy || !canSubmit}>
            {busy ? '…' : t('Сохранить')}
          </button>
        </div>
      </form>
    </div>
  )
}
