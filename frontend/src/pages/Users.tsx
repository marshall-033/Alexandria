import { useEffect, useState } from 'react'
import * as QRCode from 'qrcode'
import { api } from '../api'
import { useMobileUI } from '../useMobileUI'
import { AuthUser, useAuth } from '../auth'
import RolesPanel from '../components/RolesPanel'
import { RoleInfo } from '../types'
import { getServerUrl, isNativeApp } from '../config'
import UserAvatar from '../components/UserAvatar'
import { buildLoginQrPayload } from '../proworksQr'
import { useLocale } from '../locale'
import { t } from '../i18n'

type PromotePreview = {
  user: AuthUser
  projects: { id: number; name: string; address?: string | null }[]
}

export default function Users() {
  const { roleLabel } = useLocale()
  const { can, user: me } = useAuth()
  const native = useMobileUI() // списки карточками на телефоне — и в приложении, и в браузере
  const [tab, setTab] = useState<'users' | 'roles'>(can('users.manage') ? 'users' : 'roles')
  const [roles, setRoles] = useState<RoleInfo[]>([])
  const [users, setUsers] = useState<AuthUser[]>([])
  const [show, setShow] = useState(false)
  const [qr, setQr] = useState<{ token: string; payload: string; expires_at?: string } | null>(null)
  const [qrImage, setQrImage] = useState<string | null>(null)
  const [form, setForm] = useState({
    username: '',
    password: '',
    full_name: '',
    phone: '',
    email: '',
    role: 'manager',
    role_id: 0,
  })

  const [promote, setPromote] = useState<PromotePreview | null>(null)
  const [assignProjects, setAssignProjects] = useState(true)
  const [promoteBusy, setPromoteBusy] = useState(false)
  const [promoteError, setPromoteError] = useState('')

  const loadRoles = () => api.auth.roles().then(setRoles).catch(() => setRoles([]))
  const load = () => {
    if (can('users.manage')) api.auth.users().then(setUsers)
    loadRoles()
  }
  useEffect(() => { load() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const myPerms = new Set(me?.permissions || [])
  // выдать можно роль, все права которой есть у вас
  const assignable = roles.filter(r => r.permissions.every(p => myPerms.has(p)))
  const changeRole = async (u: AuthUser, roleId: number) => {
    try {
      await api.auth.setUserRole(u.id, roleId)
      load()
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось сменить роль'))
    }
  }
  const roleCell = (u: AuthUser) =>
    u.id !== me?.id && assignable.some(r => r.id === u.role_id) ? (
      <select className="users-role-select" value={u.role_id || ''} onChange={e => changeRole(u, Number(e.target.value))}>
        {assignable.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}
      </select>
    ) : (
      u.role_name || roleLabel(u.role)
    )

  useEffect(() => {
    if (!qr) {
      setQrImage(null)
      return
    }
    let cancelled = false
    QRCode.toDataURL(qr.payload, { margin: 1, width: 320, errorCorrectionLevel: 'M' })
      .then((url: string) => {
        if (cancelled) return
        setQrImage(url)
      })
      .catch(() => {
        if (cancelled) return
        setQrImage(null)
      })
    return () => { cancelled = true }
  }, [qr])

  const create = async () => {
    try {
      const roleId = form.role_id || assignable.find(r => r.key === 'manager')?.id || assignable[0]?.id
      await api.auth.createUser({
        ...form,
        role_id: roleId || undefined,
        phone: form.phone || undefined,
        email: form.email || undefined,
      })
      setShow(false)
      setForm({ username: '', password: '', full_name: '', phone: '', email: '', role: 'manager', role_id: 0 })
      load()
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось создать пользователя'))
    }
  }

  const createQr = async (userId: number) => {
    try {
      const r = await api.auth.createQrToken(userId)
      const server = getServerUrl() || (typeof window !== 'undefined' ? window.location.origin : '')
      const payload = buildLoginQrPayload(server, r.token)
      setQr({ token: r.token, payload, expires_at: r.expires_at })
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось получить QR токен'))
    }
  }

  const remove = async (id: number) => {
    if (!confirm(t('Удалить пользователя?'))) return
    await api.auth.deleteUser(id)
    load()
  }

  const openPromote = async (u: AuthUser) => {
    setPromoteError('')
    setAssignProjects(true)
    try {
      const preview = await api.auth.promotePreview(u.id)
      setPromote(preview)
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось открыть повышение'))
    }
  }

  const confirmPromote = async () => {
    if (!promote) return
    setPromoteBusy(true)
    setPromoteError('')
    try {
      const result = await api.auth.promoteManager(promote.user.id, { assign_projects: assignProjects })
      setPromote(null)
      load()
      const parts = [
        t('{v0} теперь менеджер.', { v0: result.user.full_name || result.user.username }),
      ]
      if (result.projects_assigned > 0) {
        parts.push(t('Назначен менеджером на {v0} объект(ах).', { v0: result.projects_assigned }))
      }
      if (result.access_cleared > 0) {
        parts.push(t('Снято доступов сотрудника: {v0}.', { v0: result.access_cleared }))
      }
      alert(parts.join(' '))
    } catch (e) {
      setPromoteError(e instanceof Error ? e.message : t('Ошибка повышения'))
    } finally {
      setPromoteBusy(false)
    }
  }

  const userActions = (u: AuthUser) => (
    <>
      {u.role_id !== roles.find(r => r.key === 'director')?.id && u.is_active && (
        <button
          type="button"
          className="btn btn-primary btn-sm"
          onClick={() => createQr(u.id)}
          title={t('Токен для QR входа на мобильный')}
        >
          {t('QR для входа')}
        </button>
      )}
      {u.role === 'employee' && u.is_active && (
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => openPromote(u)}
        >
          {t('Сделать менеджером')}
        </button>
      )}
      <button className="btn btn-danger btn-sm users-native-del" onClick={() => remove(u.id)}>✕</button>
    </>
  )

  return (
    <div>
      <div className="card-header" style={{ marginBottom: 16 }}>
        <h1 className="page-title" style={{ margin: 0 }}>{t('Пользователи')}</h1>
        {tab === 'users' && can('users.manage') && (
          <button className="btn btn-primary" onClick={() => setShow(true)}>{t('+ Пользователь')}</button>
        )}
      </div>
      <div className="tabs">
        {can('users.manage') && (
          <button type="button" className={`tab${tab === 'users' ? ' active' : ''}`} onClick={() => setTab('users')}>{t('Сотрудники')}</button>
        )}
        <button type="button" className={`tab${tab === 'roles' ? ' active' : ''}`} onClick={() => setTab('roles')}>
          {t('Роли и права')}
        </button>
      </div>

      {tab === 'roles' ? (
        <RolesPanel roles={roles} onChanged={load} />
      ) : native ? (
        <div className="native-list">
          {users.map(u => (
            <div key={u.id} className="native-list-card">
              <div className="users-native-top">
                <UserAvatar name={u.full_name || u.username} src={u.avatar_url} size={40} />
                <div className="native-list-card-main">
                  <div className="native-list-card-title">{u.full_name || u.username}</div>
                  <div className="native-list-card-meta">
                    @{u.username} · {u.role_name || roleLabel(u.role)} · {u.is_active ? t('Активен') : t('Отключён')}
                  </div>
                  {u.phone && <div className="native-list-card-sub">{u.phone}</div>}
                  {u.email && <div className="native-list-card-sub">{u.email}</div>}
                </div>
              </div>
              <div className="native-list-card-actions">
                {userActions(u)}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="card" style={{ padding: 0 }}>
          <table>
            <thead>
              <tr><th></th><th>{t('Логин')}</th><th>{t('Имя')}</th><th>{t('Телефон')}</th><th>Email</th><th>{t('Роль')}</th><th>{t('Статус')}</th><th></th></tr>
            </thead>
            <tbody>
              {users.map(u => (
                <tr key={u.id}>
                  <td><UserAvatar name={u.full_name || u.username} src={u.avatar_url} size={28} /></td>
                  <td><strong>{u.username}</strong></td>
                  <td>{u.full_name || '—'}</td>
                  <td>{u.phone || '—'}</td>
                  <td>{u.email || '—'}</td>
                  <td>{roleCell(u)}</td>
                  <td>{u.is_active ? t('Активен') : t('Отключён')}</td>
                  <td style={{ display: 'flex', gap: 6, justifyContent: 'flex-end', flexWrap: 'wrap' }}>
                    {userActions(u)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {show && (
        <div className="modal-overlay" onClick={() => setShow(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-title">{t('Новый пользователь')}</div>
            <div className="form-group">
              <label>{t('Логин')}</label>
              <input value={form.username} onChange={e => setForm({ ...form, username: e.target.value })} />
            </div>
            <div className="form-group">
              <label>{t('Пароль')}</label>
              <input type="password" value={form.password} onChange={e => setForm({ ...form, password: e.target.value })} />
              <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 6 }}>
                {t('Не менее 8 символов: заглавная, цифра и спецсимвол.')}
              </div>
            </div>
            <div className="form-group">
              <label>{t('Имя')}</label>
              <input value={form.full_name} onChange={e => setForm({ ...form, full_name: e.target.value })} />
            </div>
            <div className="form-group">
              <label>{t('Телефон')}</label>
              <input value={form.phone} onChange={e => setForm({ ...form, phone: e.target.value })} placeholder="+7…" />
            </div>
            <div className="form-group">
              <label>Email</label>
              <input type="email" value={form.email} onChange={e => setForm({ ...form, email: e.target.value })} placeholder="name@company.ru" />
            </div>
            <div className="form-group">
              <label>{t('Роль')}</label>
              <select
                value={form.role_id || assignable.find(r => r.key === 'manager')?.id || ''}
                onChange={e => setForm({ ...form, role_id: Number(e.target.value) })}
              >
                {assignable.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}
              </select>
              <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 6 }}>
                {t('Что может каждая роль — на вкладке «Роли и права».')}
              </div>
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShow(false)}>{t('Отмена')}</button>
              <button
                className="btn btn-primary"
                onClick={create}
                disabled={!form.username || !form.password}
              >
                {t('Создать')}
              </button>
            </div>
          </div>
        </div>
      )}

      {promote && (
        <div className="modal-overlay" onClick={() => !promoteBusy && setPromote(null)}>
          <div className="modal" onClick={e => e.stopPropagation()} style={{ maxWidth: 520 }}>
            <div className="modal-title">{t('Сделать менеджером')}</div>
            <p style={{ fontSize: 14, marginBottom: 12 }}>
              {promote.user.full_name || promote.user.username} ({promote.user.username})
            </p>
            {promote.projects.length > 0 ? (
              <>
                <div style={{ fontSize: 13, color: 'var(--muted)', marginBottom: 8 }}>
                  {t('Объекты с доступом сотрудника (')}{promote.projects.length}):
                </div>
                <ul style={{ margin: '0 0 12px', paddingLeft: 18, maxHeight: 160, overflow: 'auto' }}>
                  {promote.projects.map(p => (
                    <li key={p.id}>{p.name}{p.address ? ` — ${p.address}` : ''}</li>
                  ))}
                </ul>
                <label style={{ display: 'flex', gap: 8, alignItems: 'flex-start', fontSize: 13, marginBottom: 12 }}>
                  <input
                    type="checkbox"
                    checked={assignProjects}
                    onChange={e => setAssignProjects(e.target.checked)}
                    style={{ marginTop: 3 }}
                  />
                  <span>{t('Назначить менеджером этих объектов (и снять доступ сотрудника)')}</span>
                </label>
              </>
            ) : (
              <p style={{ fontSize: 13, color: 'var(--muted)', marginBottom: 12 }}>
                {t('Нет объектов с доступом — только смена роли.')}
              </p>
            )}
            {promoteError && (
              <div style={{ color: 'var(--red)', fontSize: 13, marginBottom: 10 }}>{promoteError}</div>
            )}
            <div className="modal-actions">
              <button className="btn btn-secondary" disabled={promoteBusy} onClick={() => setPromote(null)}>{t('Отмена')}</button>
              <button className="btn btn-primary" disabled={promoteBusy} onClick={confirmPromote}>
                {promoteBusy ? '…' : t('Подтвердить')}
              </button>
            </div>
          </div>
        </div>
      )}

      {qr && (
        <div className="modal-overlay" onClick={() => setQr(null)}>
          <div className="modal" onClick={e => e.stopPropagation()} style={{ maxWidth: 620 }}>
            <div className="modal-title">{t('QR токен для входа')}</div>
            <div style={{ fontSize: 13, color: 'var(--muted)', marginBottom: 10 }}>
              {t('QR содержит адрес сервера и одноразовый токен — с телефона можно войти без ручного ввода URL. Токен живёт до указанного времени; после входа становится недействительным.')}
            </div>
            {qrImage && (
              <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 12 }}>
                <img src={qrImage} alt={t('QR для входа')} style={{ width: 240, height: 240 }} />
              </div>
            )}
            <div className="form-group">
              <label>{t('Данные QR (сервер + токен)')}</label>
              <textarea
                readOnly
                rows={3}
                value={qr.payload}
                style={{ width: '100%', fontFamily: 'ui-monospace, monospace', fontSize: 12 }}
              />
              {qr.expires_at && (
                <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 6 }}>
                  {t('Истекает:')} {new Date(qr.expires_at).toLocaleString('ru-RU')}
                </div>
              )}
            </div>
            <div className="modal-actions">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  navigator.clipboard?.writeText(qr.payload).then(() => alert(t('Скопировано'))).catch(() => null)
                }}
              >
                {t('Копировать')}
              </button>
              {qrImage && (
                <a
                  className="btn btn-secondary"
                  href={qrImage}
                  download="qr-token.png"
                >
                  {t('Скачать QR')}
                </a>
              )}
              <button type="button" className="btn btn-primary" onClick={() => setQr(null)}>
                {t('Готово')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
