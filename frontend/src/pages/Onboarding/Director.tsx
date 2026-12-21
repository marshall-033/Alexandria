import { FormEvent, useState } from 'react'
import { api } from '../../api'
import { useAuth } from '../../auth'
import { t } from '../../i18n'

export default function DirectorStep({ onNext }: { onNext: () => void }) {
  const { login } = useAuth()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [fullName, setFullName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    if (password !== confirm) {
      setError(t('Пароли не совпадают'))
      return
    }
    if (password.length < 8) {
      setError(t('Пароль должен быть не короче 8 символов'))
      return
    }
    setBusy(true)
    try {
      await api.onboarding.director({
        username: username.trim(),
        password,
        full_name: fullName.trim(),
      })
      await api.onboarding.complete()
      await login(username.trim(), password)
      onNext()
    } catch (e2) {
      setError(e2 instanceof Error ? e2.message : t('Не удалось создать аккаунт директора'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit}>
      <h2 className="onboarding-step-title">{t('Аккаунт директора')}</h2>
      <p className="onboarding-step-hint">
        {t('Создайте основной аккаунт с полным доступом ко всем разделам. Временный аккаунт поставки будет автоматически отключён.')}
      </p>
      <div className="form-group">
        <label>{t('Имя и фамилия')}</label>
        <input value={fullName} onChange={e => setFullName(e.target.value)} required minLength={2} autoFocus />
      </div>
      <div className="form-group">
        <label>{t('Логин')}</label>
        <input value={username} onChange={e => setUsername(e.target.value)} required minLength={3} autoComplete="username" />
      </div>
      <div className="form-row">
        <div className="form-group">
          <label>{t('Пароль')}</label>
          <input
            type="password"
            value={password}
            onChange={e => setPassword(e.target.value)}
            required
            minLength={8}
            autoComplete="new-password"
          />
        </div>
        <div className="form-group">
          <label>{t('Повтор пароля')}</label>
          <input
            type="password"
            value={confirm}
            onChange={e => setConfirm(e.target.value)}
            required
            minLength={8}
            autoComplete="new-password"
          />
        </div>
      </div>
      {error && <div className="onboarding-error">{error}</div>}
      <div className="onboarding-actions">
        <button className="btn btn-primary" style={{ width: '100%' }} disabled={busy} type="submit">
          {busy ? t('Создание…') : t('Создать и войти')}
        </button>
      </div>
    </form>
  )
}
