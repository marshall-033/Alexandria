import { useEffect, useRef, useState } from 'react'
import { api } from '../../api'
import { useAuth } from '../../auth'
import UserAvatar from '../../components/UserAvatar'
import { getServerUrl, isNativeApp } from '../../config'
import { useLocale } from '../../locale'
import { LANGS, Lang, savedLang, setLanguage, t } from '../../i18n'

export default function ProfileSection() {
  const { tk } = useLocale()
  const { user, logout, refreshUser } = useAuth()
  const [form, setForm] = useState({ full_name: '', phone: '', email: '' })
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const avatarInputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    setForm({ full_name: user?.full_name || '', phone: user?.phone || '', email: user?.email || '' })
  }, [user])

  const run = async (action: () => Promise<unknown>, ok: string, fail: string) => {
    setBusy(true)
    setMsg('')
    try {
      await action()
      await refreshUser()
      setMsg(ok)
    } catch (e) {
      setMsg(e instanceof Error ? e.message : fail)
    } finally {
      setBusy(false)
    }
  }

  const saveProfile = () =>
    run(
      () => api.auth.updateMe({ full_name: form.full_name.trim(), phone: form.phone.trim(), email: form.email.trim() }),
      t('Профиль сохранён'),
      t('Не удалось сохранить'),
    )

  const uploadAvatar = (file?: File | null) => {
    if (!file) return
    void run(() => api.auth.uploadAvatar(file), 'Аватар обновлён', 'Не удалось загрузить аватар').finally(() => {
      if (avatarInputRef.current) avatarInputRef.current.value = ''
    })
  }

  return (
    <>
      <section className="card settings-card">
        <h2 className="settings-card-title">{t('Мой профиль')}</h2>
        <div className="settings-profile-avatar-row">
          <UserAvatar name={user?.full_name || user?.username} src={user?.avatar_url} size={64} />
          <div>
            <div style={{ fontWeight: 600 }}>{user?.full_name || user?.username}</div>
            <div className="settings-muted" style={{ fontSize: 13 }}>
              @{user?.username}
              {user?.role_name ? ` · ${user.role_name}` : ''}
            </div>
            <div className="settings-profile-avatar-actions" style={{ marginTop: 8 }}>
              <input ref={avatarInputRef} type="file" accept="image/*" hidden onChange={e => uploadAvatar(e.target.files?.[0])} />
              <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => avatarInputRef.current?.click()}>
                {t('Сменить аватар')}
              </button>
              {user?.avatar_url && (
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  disabled={busy}
                  onClick={() => void run(() => api.auth.deleteAvatar(), t('Аватар удалён'), t('Не удалось удалить аватар'))}
                >
                  {t('Удалить')}
                </button>
              )}
            </div>
          </div>
        </div>
        <div className="form-group">
          <label>{t('Имя')}</label>
          <input value={form.full_name} onChange={e => setForm(f => ({ ...f, full_name: e.target.value }))} placeholder={user?.username} />
        </div>
        <div className="form-row">
          <div className="form-group">
            <label>{t('Телефон')}</label>
            <input value={form.phone} onChange={e => setForm(f => ({ ...f, phone: e.target.value }))} placeholder="+7…" />
          </div>
          <div className="form-group">
            <label>Email</label>
            <input type="email" value={form.email} onChange={e => setForm(f => ({ ...f, email: e.target.value }))} placeholder="name@company.ru" />
          </div>
        </div>
        <div className="settings-actions">
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void saveProfile()}>
            {busy ? t('Сохранение…') : t('Сохранить профиль')}
          </button>
          {msg && <span className="settings-muted" style={{ fontSize: 13 }}>{msg}</span>}
        </div>
      </section>

      {LANGS.length > 1 && (
      <section className="card settings-card">
        <h2 className="settings-card-title">{t('Оформление')}</h2>
        <div className="form-group" style={{ marginTop: 16, marginBottom: 0, maxWidth: 320 }}>
          <label>{t('Язык интерфейса')}</label>
          <select value={savedLang() ?? ''} onChange={e => setLanguage((e.target.value || null) as Lang | null)}>
            <option value="">{t('Как в настройках компании')}</option>
            {LANGS.map(l => <option key={l.code} value={l.code}>{l.name}</option>)}
          </select>
        </div>
      </section>
      )}

      {(getServerUrl() || isNativeApp()) && (
        <section className="card settings-card">
          <h2 className="settings-card-title">{t('Подключение')}</h2>
          {getServerUrl() && <p className="settings-card-hint">{t('Сервер:')} {getServerUrl()}</p>}
          {isNativeApp() && (
            <>
              <p className="settings-card-hint">{t('Выход сбрасывает сервер — снова потребуется указать адрес.')}</p>
              <button type="button" className="btn btn-secondary" onClick={logout}>
                {tk('logout')}
              </button>
            </>
          )}
        </section>
      )}
    </>
  )
}
