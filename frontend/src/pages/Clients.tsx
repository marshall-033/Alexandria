import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { useMobileUI } from '../useMobileUI'
import { useAuth } from '../auth'
import { useSyncReload } from '../realtime'
import { Client, ProjectSummary } from '../types'
import { t } from '../i18n'

export default function Clients() {
  const { can, isEmployee } = useAuth()
  const canEdit = can('clients.edit')
  const canDelete = can('clients.delete')
  const native = useMobileUI() // списки карточками на телефоне — и в приложении, и в браузере
  const [clients, setClients] = useState<Client[]>([])
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [showModal, setShowModal] = useState(false)
  const emptyForm = { name: '', phone: '', email: '', address: '', kind: 'person' as 'person' | 'company', inn: '', kpp: '', signer: '' }
  const [form, setForm] = useState(emptyForm)
  const [editId, setEditId] = useState<number | null>(null)

  const openNew = () => { setEditId(null); setForm(emptyForm); setShowModal(true) }
  const openEdit = (c: Client) => {
    if (!canEdit) return
    setEditId(c.id)
    setForm({
      name: c.name, phone: c.phone ?? '', email: c.email ?? '', address: c.address ?? '',
      kind: c.kind === 'company' ? 'company' : 'person', inn: c.inn ?? '', kpp: c.kpp ?? '', signer: c.signer ?? '',
    })
    setShowModal(true)
  }

  const load = useCallback(async () => {
    const [c, p] = await Promise.all([api.clients.list(), api.projects.list()])
    setClients(c)
    setProjects(p)
  }, [])
  useSyncReload(load, ['clients', 'projects'])
  useEffect(() => { load() }, [load])

  const save = async () => {
    const body = {
      ...form,
      name: form.name.trim(),
      inn: form.inn.trim() || null, kpp: form.kind === 'company' ? form.kpp.trim() || null : null,
      signer: form.kind === 'company' ? form.signer.trim() || null : null,
    }
    try {
      if (editId) {
        const prev = clients.find(c => c.id === editId)
        await api.clients.update(editId, {
          ...body,
          pdn_consent: prev?.pdn_consent ?? true,
          marketing_consent: prev?.marketing_consent ?? false,
          publish_consent: prev?.publish_consent ?? false,
          notes: prev?.notes,
        })
      } else {
        await api.clients.create(body)
      }
      setShowModal(false)
      setForm(emptyForm)
      load()
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось сохранить клиента'))
    }
  }

  const remove = async (id: number, name: string) => {
    const linked = projects.filter(p => p.client_id === id).length
    const msg = linked
      ? t('Удалить клиента «{v0}»? Объекты ({v1}) останутся, но без привязки к клиенту.', { v0: name, v1: linked })
      : t('Удалить клиента «{v0}»?', { v0: name })
    if (!confirm(msg)) return
    try {
      await api.clients.delete(id)
      load()
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось удалить клиента'))
    }
  }

  const projectCount = (clientId: number) =>
    projects.filter(p => p.client_id === clientId).length

  return (
    <div>
      <div className="card-header" style={{ marginBottom: 24 }}>
        <h1 className="page-title" style={{ margin: 0 }}>{t('Клиенты')}</h1>
        {canEdit && (
          <button className="btn btn-primary" onClick={openNew}>{t('+ Клиент')}</button>
        )}
      </div>

      {clients.length === 0 ? (
        <div className="empty empty-state">
          <img src="/alexandria-logo.png" alt="" className="empty-state-logo" />
          <div className="empty-state-title">{t('Клиентов пока нет')}</div>
          <div>{t('Клиент появится здесь, когда вы создадите его или объект для него.')}</div>
        </div>
      ) : native ? (
        <div className="native-list">
          {clients.map(c => (
            <div key={c.id} className="native-list-card" onClick={() => openEdit(c)}>
              <div className="native-list-card-main">
                <div className="native-list-card-title">{c.name}</div>
                <div className="native-list-card-meta">
                  {c.phone || t('Без телефона')}
                  {!isEmployee && c.email ? ` · ${c.email}` : ''}
                </div>
                {c.address && <div className="native-list-card-sub">{c.address}</div>}
                <div className="native-list-card-sub">{t('Объектов:')} {projectCount(c.id) || 0}</div>
              </div>
              {canDelete && (
                <div className="native-list-card-actions">
                  <button className="btn btn-danger btn-sm" onClick={e => { e.stopPropagation(); void remove(c.id, c.name) }}>{t('Удалить')}</button>
                </div>
              )}
            </div>
          ))}
        </div>
      ) : (
        <div className="card" style={{ padding: 0 }}>
          <table>
            <thead>
              <tr>
                <th>{t('Имя')}</th>
                <th>{t('Телефон')}</th>
                {!isEmployee && <th>Email</th>}
                <th>{t('Адрес')}</th>
                <th>{t('Объекты')}</th>
                {canDelete && <th style={{ width: 100 }}></th>}
              </tr>
            </thead>
            <tbody>
              {clients.map(c => (
                <tr key={c.id} className={canEdit ? 'row-clickable' : undefined} onClick={() => openEdit(c)}>
                  <td><strong>{c.name}</strong>{c.kind === 'company' && c.inn ? <div className="text-muted" style={{ fontSize: '0.78rem' }}>{t('ИНН')} {c.inn}</div> : null}</td>
                  <td>{c.phone || '—'}</td>
                  {!isEmployee && <td>{c.email || '—'}</td>}
                  <td>{c.address || '—'}</td>
                  <td>{projectCount(c.id) || '—'}</td>
                  {canDelete && (
                    <td className="col-actions">
                      <button type="button" className="row-delete" title={t('Удалить клиента')} aria-label={t('Удалить {v0}', { v0: c.name })} onClick={e => { e.stopPropagation(); void remove(c.id, c.name) }}>✕</button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {showModal && (
        <div className="modal-overlay" onClick={() => setShowModal(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-title">{editId ? t('Клиент') : t('Новый клиент')}</div>
            <div className="settings-segmented client-kind" role="radiogroup" aria-label={t('Тип клиента')}>
              <button type="button" className={form.kind === 'person' ? 'active' : ''} onClick={() => setForm({ ...form, kind: 'person' })}>{t('Частное лицо')}</button>
              <button type="button" className={form.kind === 'company' ? 'active' : ''} onClick={() => setForm({ ...form, kind: 'company' })}>{t('Организация / ИП')}</button>
            </div>
            <div className="form-group">
              <label>{form.kind === 'company' ? t('Наименование (как в договоре)') : t('ФИО полностью')}</label>
              <input value={form.name} placeholder={form.kind === 'company' ? t('ООО «Ромашка»') : t('Иванов Иван Иванович')}
                onChange={e => setForm({ ...form, name: e.target.value })} />
            </div>
            {form.kind === 'company' && (
              <>
                <div className="form-row">
                  <div className="form-group">
                    <label>{t('ИНН')}</label>
                    <input inputMode="numeric" value={form.inn} onChange={e => setForm({ ...form, inn: e.target.value })} />
                  </div>
                  <div className="form-group">
                    <label>{t('КПП')}</label>
                    <input inputMode="numeric" value={form.kpp} onChange={e => setForm({ ...form, kpp: e.target.value })} />
                  </div>
                </div>
                <div className="form-group">
                  <label>{t('Кто подписывает')}</label>
                  <input value={form.signer} placeholder={t('Генеральный директор Петров П.П., действующий на основании Устава')}
                    onChange={e => setForm({ ...form, signer: e.target.value })} />
                </div>
              </>
            )}
            <div className="form-row">
              <div className="form-group">
                <label>{t('Телефон')}</label>
                <input value={form.phone} onChange={e => setForm({ ...form, phone: e.target.value })} />
              </div>
              <div className="form-group">
                <label>Email</label>
                <input value={form.email} onChange={e => setForm({ ...form, email: e.target.value })} />
              </div>
            </div>
            <div className="form-group">
              <label>{form.kind === 'company' ? t('Юридический адрес') : t('Адрес')}</label>
              <input value={form.address} onChange={e => setForm({ ...form, address: e.target.value })} />
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShowModal(false)}>{t('Отмена')}</button>
              <button className="btn btn-primary" onClick={save} disabled={!form.name.trim()}>
                {t('Сохранить')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
