import { useEffect, useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { PermissionCatalog, RoleInfo, RoleInput } from '../types'
import { t } from '../i18n'

/** Роли из галочек: список ролей, редактор прав и ограничений. */
export default function RolesPanel({ roles, onChanged }: { roles: RoleInfo[]; onChanged: () => void }) {
  const { can, user } = useAuth()
  const [catalog, setCatalog] = useState<PermissionCatalog | null>(null)
  const [editing, setEditing] = useState<RoleInfo | 'new' | null>(null)

  useEffect(() => {
    api.auth.permissionCatalog().then(setCatalog).catch(() => setCatalog(null))
  }, [])

  const labels = useMemo(() => {
    const m = new Map<string, string>()
    catalog?.groups.forEach(g => g.items.forEach(i => m.set(i.id, i.label)))
    return m
  }, [catalog])

  const remove = async (r: RoleInfo) => {
    if (!confirm(t('Удалить роль «{v0}»?', { v0: r.name }))) return
    try {
      await api.auth.deleteRole(r.id)
      onChanged()
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось удалить роль'))
    }
  }

  const canManage = can('roles.manage')

  return (
    <div>
      <div className="roles-head">
        <p className="roles-hint">
          {t('Роль — набор галочек: что сотрудник видит и что может менять. Можно ограничить роль направлением работ (только электромонтаж или только сети). Выдать можно только те права, которые есть у вас самих.')}
        </p>
        {canManage && <button className="btn btn-primary" onClick={() => setEditing('new')}>{t('+ Роль')}</button>}
      </div>
      <div className="roles-grid">
        {roles.map(r => (
          <div key={r.id} className="card role-card">
            <div className="role-card-head">
              <div>
                <div className="role-card-name">{r.name}</div>
                {r.description && <div className="role-card-desc">{r.description}</div>}
              </div>
              <span className="role-card-count">{r.users_count} {t('чел.')}</span>
            </div>
            <div className="role-card-perms">
              {r.key === 'director' ? (
                <span className="role-perm-tag is-all">{t('Все права')}</span>
              ) : r.permissions.length === 0 ? (
                <span className="role-perm-tag is-none">{t('Только свои объекты, без цен и правок')}</span>
              ) : (
                r.permissions.map(p => <span key={p} className="role-perm-tag">{shortLabel(labels.get(p) || p)}</span>)
              )}
              {r.disciplines.length > 0 && (
                <span className="role-perm-tag is-limit">
                  {t('Только:')} {r.disciplines.map(d => (d === 'network' ? t('сети') : t('электромонтаж'))).join(', ')}
                </span>
              )}
            </div>
            {canManage && r.key !== 'director' && r.id !== user?.role_id && (
              <div className="role-card-actions">
                <button className="btn btn-secondary btn-sm" onClick={() => setEditing(r)}>{t('Изменить')}</button>
                {r.users_count === 0 && (
                  <button className="btn btn-ghost-danger btn-sm" onClick={() => remove(r)}>{t('Удалить')}</button>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
      {editing && catalog && (
        <RoleEditor
          role={editing === 'new' ? null : editing}
          catalog={catalog}
          myPerms={new Set(user?.permissions || [])}
          onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); onChanged() }}
        />
      )}
    </div>
  )
}

function shortLabel(label: string) {
  return label.replace(/\s*\(.*\)$/, '')
}

function RoleEditor({
  role,
  catalog,
  myPerms,
  onClose,
  onSaved,
}: {
  role: RoleInfo | null
  catalog: PermissionCatalog
  myPerms: Set<string>
  onClose: () => void
  onSaved: () => void
}) {
  const [form, setForm] = useState<RoleInput>({
    name: role?.name || '',
    description: role?.description || '',
    base: role?.base || 'manager',
    permissions: role?.permissions || [],
    disciplines: role?.disciplines || [],
  })
  const [busy, setBusy] = useState(false)
  const has = (p: string) => form.permissions.includes(p)
  const toggle = (p: string) =>
    setForm(f => ({ ...f, permissions: has(p) ? f.permissions.filter(x => x !== p) : [...f.permissions, p] }))
  const toggleDiscipline = (d: string) =>
    setForm(f => ({
      ...f,
      disciplines: f.disciplines.includes(d) ? f.disciplines.filter(x => x !== d) : [...f.disciplines, d],
    }))

  const save = async () => {
    setBusy(true)
    try {
      if (role) await api.auth.updateRole(role.id, form)
      else await api.auth.createRole(form)
      onSaved()
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось сохранить роль'))
    } finally {
      setBusy(false)
    }
  }

  // в body: у страницы есть transform от анимации перехода, и fixed-оверлей иначе съезжает
  return createPortal(
    <div className="modal-overlay" onClick={busy ? undefined : onClose}>
      <div className="modal role-editor" onClick={e => e.stopPropagation()}>
        <div className="modal-title">{role ? t('Роль: {v0}', { v0: role.name }) : t('Новая роль')}</div>
        <div className="form-row">
          <div className="form-group">
            <label>{t('Название')}</label>
            <input value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} placeholder={t('Бригадир сетевиков')} />
          </div>
          <div className="form-group">
            <label>{t('Работает как')}</label>
            <select value={form.base} onChange={e => setForm({ ...form, base: e.target.value })}>
              {catalog.bases.map(b => <option key={b.id} value={b.id}>{b.label}</option>)}
            </select>
          </div>
        </div>
        <div className="form-group">
          <label>{t('Описание')}</label>
          <input value={form.description || ''} onChange={e => setForm({ ...form, description: e.target.value })} />
        </div>
        <div className="form-group">
          <label>{t('Направление работ')}</label>
          <div className="role-checks-row">
            {catalog.disciplines.map(d => (
              <label key={d.id} className="role-check">
                <input type="checkbox" checked={form.disciplines.includes(d.id)} onChange={() => toggleDiscipline(d.id)} />
                {d.label}
              </label>
            ))}
            <span className="role-check-note">{form.disciplines.length === 0 ? t('Не отмечено — оба направления') : ''}</span>
          </div>
        </div>
        <div className="role-groups">
          {catalog.groups.map(g => (
            <fieldset key={g.name} className="role-group">
              <legend>{g.name}</legend>
              {g.items.map(i => {
                const locked = !myPerms.has(i.id)
                return (
                  <label key={i.id} className={`role-check${locked ? ' is-locked' : ''}`} title={locked ? t('У вас самого нет этого права') : undefined}>
                    <input type="checkbox" checked={has(i.id)} disabled={locked} onChange={() => toggle(i.id)} />
                    {i.label}
                  </label>
                )
              })}
            </fieldset>
          ))}
        </div>
        <div className="modal-actions">
          <button className="btn btn-secondary" onClick={onClose} disabled={busy}>{t('Отмена')}</button>
          <button className="btn btn-primary" onClick={save} disabled={busy || !form.name.trim()}>
            {busy ? t('Сохраняю…') : t('Сохранить')}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
