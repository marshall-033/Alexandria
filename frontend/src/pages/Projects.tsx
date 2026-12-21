import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import ObjectsTabs from '../components/ObjectsTabs'
import AddressPicker from '../components/AddressPicker'
import { DrawnBuilding } from '../components/CoverageDrawDialog'
import { AddressHit, coverageApi, HouseKind } from '../coverageApi'
import { api } from '../api'
import { useAuth } from '../auth'
import { isNativeApp } from '../config'
import { useSyncReload } from '../realtime'
import { StatusBadge, TemplateIcon, templateKind } from '../icons'
import { Client, COMMERCIAL_TEMPLATES, DISCIPLINE_LABELS, Discipline, NETWORK_TEMPLATES, ProjectStatus, ProjectSummary, STATUS_LABELS, TEMPLATE_LABELS, fmtMoney, fmtPower } from '../types'
import { t } from '../i18n'

const emptyForm = {
  name: '',
  address: '',
  geo: '',
  client_mode: 'existing' as 'existing' | 'new',
  client_id: '',
  client_name: '',
  client_phone: '',
  client_email: '',
  client_address: '',
  tier: 'standard',
  discipline: 'power' as Discipline,
  template: '3room',
  include_amortization: false,
}

/** Parse "lat, lng" — dots/commas, spaces, semicolon. Empty → nulls. */
function parseGeo(raw: string): { lat: number | null; lng: number | null; error?: string } {
  const s = raw.trim()
  if (!s) return { lat: null, lng: null }
  const normalized = s
    .replace(/;/g, ',')
    .replace(/\s+/g, ' ')
    .trim()
  // "55.75, 37.61" or "55,75 37,61" or "55.75 37.61"
  let parts = normalized.split(',').map(p => p.trim()).filter(Boolean)
  if (parts.length === 1) {
    parts = normalized.split(' ').map(p => p.trim()).filter(Boolean)
  }
  if (parts.length === 2) {
    // each part may use comma as decimal — already split by comma, so only dots
    // if user wrote "55,75, 37,61" we get 4 parts — handle below
  }
  if (parts.length === 4 && parts.every(p => /^\d+$/.test(p))) {
    // "55,75,37,61" → 55.75 / 37.61
    parts = [`${parts[0]}.${parts[1]}`, `${parts[2]}.${parts[3]}`]
  } else if (parts.length !== 2) {
    return { lat: null, lng: null, error: t('Формат: широта, долгота') }
  } else {
    parts = parts.map(p => p.replace(',', '.'))
  }
  const lat = Number(parts[0])
  const lng = Number(parts[1])
  if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
    return { lat: null, lng: null, error: t('Некорректные числа') }
  }
  if (Math.abs(lat) > 90 || Math.abs(lng) > 180) {
    return { lat: null, lng: null, error: t('Широта −90…90, долгота −180…180') }
  }
  return { lat, lng }
}

/** Номер объекта — тот же, что в КП, смете, договоре, акте и счёте («№ 12»). */
function projectCode(p: ProjectSummary) {
  return `№ ${p.id}`
}

export default function Projects() {
  const { canEdit, isEmployee, can } = useAuth()
  const native = isNativeApp()
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [clients, setClients] = useState<Client[]>([])
  const [showModal, setShowModal] = useState(false)
  // адрес из базы адресов покрытия или нарисованное здание (стройка)
  const [pickedAddress, setPickedAddress] = useState<AddressHit | null>(null)
  const [drawnBuilding, setDrawnBuilding] = useState<DrawnBuilding | null>(null)
  const [form, setForm] = useState(emptyForm)
  const [deletingId, setDeletingId] = useState<number | null>(null)
  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | ProjectStatus>('all')
  const [showFilters, setShowFilters] = useState(false)
  const [menuOpenId, setMenuOpenId] = useState<number | null>(null)

  const [loaded, setLoaded] = useState(false)
  const load = useCallback(() => api.projects.list().then(p => { setProjects(p); setLoaded(true) }), [])
  useSyncReload(load, ['projects'])

  useEffect(() => {
    load()
    api.clients.list().then(setClients)
  }, [load])

  useEffect(() => {
    if (menuOpenId == null) return
    const close = () => setMenuOpenId(null)
    window.addEventListener('click', close)
    return () => window.removeEventListener('click', close)
  }, [menuOpenId])

  const stats = useMemo(() => {
    const total = projects.length
    const inWork = projects.filter(p => p.status === 'in_progress' || p.status === 'review').length
    const estimates = projects.filter(
      p => p.status === 'estimate' || p.status === 'draft' || p.status === 'docs_prep' || p.status === 'waiting',
    ).length
    return { total, inWork, estimates }
  }, [projects])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return projects.filter(p => {
      if (statusFilter !== 'all' && p.status !== statusFilter) return false
      if (!q) return true
      const hay = [p.name, p.address, p.client_name, p.manager_name, projectCode(p), TEMPLATE_LABELS[p.template || ''] || '']
        .filter(Boolean)
        .join(' ')
        .toLowerCase()
      return hay.includes(q)
    })
  }, [projects, query, statusFilter])

  const create = async () => {
    const geo = parseGeo(form.geo)
    if (form.geo.trim() && (geo.lat == null || geo.lng == null)) {
      alert(geo.error || t('Проверьте геоточку'))
      return
    }
    const payload: Parameters<typeof api.projects.create>[0] = {
      name: form.name,
      address: form.address || undefined,
      lat: geo.lat ?? undefined,
      lng: geo.lng ?? undefined,
      tier: form.tier,
      template: form.template,
      discipline: form.discipline,
      include_amortization: form.include_amortization,
    }
    if (form.client_mode === 'new' && form.client_name.trim()) {
      payload.new_client = {
        name: form.client_name.trim(),
        phone: form.client_phone || undefined,
        email: form.client_email || undefined,
        address: form.client_address || form.address || undefined,
      }
      if (!payload.address && form.client_address) payload.address = form.client_address
    } else if (form.client_id) {
      payload.client_id = Number(form.client_id)
    }
    const project = await api.projects.create(payload)
    // связать объект с домом на карте покрытия
    const kind: HouseKind = COMMERCIAL_TEMPLATES.has(form.template)
      ? 'commercial'
      : form.template === 'house' || form.template === 'net_house' ? 'private' : 'apartment'
    try {
      if (pickedAddress) {
        await coverageApi.updateHouse(pickedAddress.id, { project_id: project.id, status: 'in_work', kind })
      } else if (drawnBuilding) {
        await coverageApi.createHouse(drawnBuilding.regionId, {
          address: form.address || undefined,
          name: form.name || null,
          kind,
          status: 'in_work',
          geometry: drawnBuilding.geometry,
          project_id: project.id,
        })
      }
    } catch (e) {
      alert(t('Объект создан, но на карту покрытия не попал: {v0}', { v0: e instanceof Error ? e.message : e }))
    }
    setShowModal(false)
    setForm(emptyForm)
    setPickedAddress(null)
    setDrawnBuilding(null)
    load()
    api.clients.list().then(setClients)
  }

  const remove = async (id: number, name: string) => {
    if (deletingId != null) return
    if (!confirm(t('Удалить объект «{v0}»? Это действие нельзя отменить.', { v0: name }))) return
    setDeletingId(id)
    setMenuOpenId(null)
    try {
      await api.projects.delete(id)
      await load()
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось удалить объект'))
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <div className="projects-page">
      <div className="projects-toolbar">
        <h1 className="page-title" style={{ margin: 0 }}>{t('Объекты')}</h1>
        <div className="projects-toolbar-actions">
          <label className="projects-search">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <circle cx="11" cy="11" r="7" stroke="currentColor" strokeWidth="2" />
              <path d="M20 20l-3.5-3.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            </svg>
            <input
              value={query}
              onChange={e => setQuery(e.target.value)}
              placeholder={t('Поиск по объектам')}
              aria-label={t('Поиск по объектам')}
            />
          </label>
          <button
            type="button"
            className={`btn btn-secondary ${showFilters ? 'is-active' : ''}`}
            onClick={() => setShowFilters(v => !v)}
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path d="M4 6h16M7 12h10M10 18h4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            </svg>
            {t('Фильтры')}
          </button>
          {can('projects.create') && (
            <button type="button" className="btn btn-primary" onClick={() => setShowModal(true)}>
              {t('+ Новый объект')}
            </button>
          )}
        </div>
      </div>
      <ObjectsTabs />

      {showFilters && (
        <div className="projects-filters">
          <label>
            {t('Статус')}
            <select value={statusFilter} onChange={e => setStatusFilter(e.target.value as 'all' | ProjectStatus)}>
              <option value="all">{t('Все статусы')}</option>
              {(Object.keys(STATUS_LABELS) as ProjectStatus[]).map(k => (
                <option key={k} value={k}>{STATUS_LABELS[k]}</option>
              ))}
            </select>
          </label>
          {(query || statusFilter !== 'all') && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => { setQuery(''); setStatusFilter('all') }}
            >
              {t('Сбросить')}
            </button>
          )}
        </div>
      )}

      <div className="projects-stats-wrap">
        <div className="projects-stats-label">{t('Сводка')}</div>
        <div className="stats-grid projects-stats">
          <div className="stat-card">
            <div className="stat-label">{t('Всего объектов')}</div>
            <div className="stat-value">{loaded ? stats.total : '—'}</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">{t('В работе')}</div>
            <div className="stat-value">{loaded ? stats.inWork : '—'}</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">{t('Смета / черновик')}</div>
            <div className="stat-value">{loaded ? stats.estimates : '—'}</div>
          </div>
        </div>
      </div>

      {!loaded ? (
        <div className="skeleton-grid" aria-busy="true" aria-label={t('Загрузка объектов')}>
          {[0, 1, 2].map(i => <div key={i} className="skeleton-card" />)}
        </div>
      ) : projects.length === 0 ? (
        <div className="empty empty-state">
          <img src="/alexandria-logo.png" alt="" className="empty-state-logo" />
          <div className="empty-state-title">{t('Объектов пока нет')}</div>
          <div>{t('Создайте первый объект: комнаты подставятся из шаблона.')}</div>
          {can('projects.create') && <button type="button" className="btn btn-primary" onClick={() => setShowModal(true)}>{t('+ Новый объект')}</button>}
        </div>
      ) : filtered.length === 0 ? (
        <div className="empty">{t('Ничего не найдено — измените поиск или фильтр')}</div>
      ) : native ? (
        <div className="native-list">
          {filtered.map(p => (
            <div key={p.id} className="native-list-card projects-native-card">
              <div className="native-list-card-main">
                <Link to={`/projects/${p.id}`} className="projects-native-link">
                  <div className="native-list-card-title">{p.name}</div>
                  <div className="projects-obj-code">{projectCode(p)}</div>
                  {p.address && <div className="native-list-card-sub">{p.address}</div>}
                  <div className="native-list-card-meta">
                    {[p.client_name || '—', fmtPower(p.total_load_kw)]
                      .concat(isEmployee ? [] : [fmtMoney(p.estimate_total)])
                      .join(' · ')}
                  </div>
                  <StatusBadge status={p.status} label={STATUS_LABELS[p.status]} />
                </Link>
              </div>
              {can('projects.delete') && (
                <div className="projects-menu">
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm projects-menu-btn"
                    aria-label={t('Действия')}
                    onClick={e => {
                      e.stopPropagation()
                      setMenuOpenId(menuOpenId === p.id ? null : p.id)
                    }}
                  >
                    ⋯
                  </button>
                  {menuOpenId === p.id && (
                    <div className="projects-menu-pop" onClick={e => e.stopPropagation()}>
                      <Link to={`/projects/${p.id}`} className="projects-menu-item" onClick={() => setMenuOpenId(null)}>
                        {t('Открыть')}
                      </Link>
                      <button
                        type="button"
                        className="projects-menu-item danger"
                        disabled={deletingId === p.id}
                        onClick={() => remove(p.id, p.name)}
                      >
                        {deletingId === p.id ? t('Удаление…') : t('Удалить')}
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      ) : (
        <>
          <div className="projects-gallery-label">{t('Объекты')}</div>
          <div className="projects-gallery">
            {filtered.map(p => (
              <article key={p.id} className="project-card stone pharos-frame">
                <Link to={`/projects/${p.id}`} className="project-card-hit">
                  <div className="project-card-visual">
                    <span
                      className={`obj-type-icon ${templateKind(p.template)}`}
                      title={TEMPLATE_LABELS[p.template || ''] || t('Объект')}
                    >
                      <TemplateIcon template={p.template} size={22} />
                    </span>
                  </div>
                  <div className="project-card-body">
                    <div className="project-card-head">
                      <div>
                        <div className="project-card-title">{p.name}</div>
                        <div className="project-card-code">{projectCode(p)}</div>
                      </div>
                      <StatusBadge status={p.status} label={STATUS_LABELS[p.status]} />
                    </div>
                    <div className="project-card-address">{p.address || '—'}</div>
                    <div className="project-card-footer">
                      <div className="project-card-metric">
                        <span>{t('Клиент')}</span>
                        <strong>{p.client_name || '—'}</strong>
                      </div>
                      <div className="project-card-metric">
                        <span>{t('Нагрузка')}</span>
                        <strong>{fmtPower(p.total_load_kw)}</strong>
                      </div>
                      {!isEmployee && (
                        <div className="project-card-metric">
                          <span>{t('Смета')}</span>
                          <strong>{fmtMoney(p.estimate_total)}</strong>
                        </div>
                      )}
                      <div className="project-card-metric">
                        <span>{t('Менеджер')}</span>
                        <strong>{p.manager_name || '—'}</strong>
                      </div>
                    </div>
                  </div>
                </Link>
              </article>
            ))}
          </div>
        </>
      )}

      {showModal && (
        <div className="modal-overlay" onClick={() => setShowModal(false)}>
          <div className="modal" onClick={e => e.stopPropagation()} style={{ maxWidth: 520 }}>
            <div className="modal-title">{t('Новый объект')}</div>
            <div className="form-group">
              <label>{t('Направление работ')}</label>
              <div className="discipline-switch">
                {(Object.keys(DISCIPLINE_LABELS) as Discipline[]).map(d => (
                  <button
                    key={d}
                    type="button"
                    className={`discipline-btn${form.discipline === d ? ' is-active' : ''}`}
                    onClick={() => setForm(f => ({ ...f, discipline: d, template: d === 'network' ? 'net_office' : '3room' }))}
                  >
                    {DISCIPLINE_LABELS[d]}
                  </button>
                ))}
              </div>
            </div>
            <div className="form-group">
              <label>{t('Название объекта')}</label>
              <input value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} placeholder={form.discipline === 'network' ? t('Офис «Ромашка»: СКС и видеонаблюдение') : t('3-комн. квартира, ул. Ленина 5')} />
            </div>
            <div className="form-group">
              <label>{t('Адрес объекта')}</label>
              <AddressPicker
                value={form.address}
                onChange={address => setForm(f => ({ ...f, address }))}
                picked={pickedAddress}
                onPick={hit => {
                  setPickedAddress(hit)
                  if (hit) setForm(f => ({ ...f, geo: `${hit.lat.toFixed(6)}, ${hit.lng.toFixed(6)}` }))
                }}
                drawn={drawnBuilding}
                onDraw={b => {
                  setDrawnBuilding(b)
                  if (b) setForm(f => ({ ...f, geo: `${b.lat.toFixed(6)}, ${b.lng.toFixed(6)}` }))
                }}
              />
            </div>
            <div className="form-group">
              <label>{t('Геоточка')} <span style={{ color: 'var(--muted)', fontWeight: 400 }}>{t('(необязательно)')}</span></label>
              <input
                value={form.geo}
                onChange={e => setForm({ ...form, geo: e.target.value })}
                onPaste={e => {
                  const text = e.clipboardData.getData('text')
                  if (!text) return
                  e.preventDefault()
                  setForm({ ...form, geo: text.trim() })
                }}
                placeholder="44.039828, 43.070113"
                inputMode="decimal"
                autoComplete="off"
              />
              <div style={{ fontSize: 11, color: 'var(--muted)', marginTop: 6 }}>
                {t('Можно вставить из карт: широта, долгота (точка или запятая)')}
              </div>
            </div>
            <div className="form-row">
              <div className="form-group">
                <label>{t('Шаблон')}</label>
                <select value={form.template} onChange={e => setForm({ ...form, template: e.target.value })}>
                  {form.discipline === 'network' ? (
                    Object.entries(TEMPLATE_LABELS).filter(([k]) => NETWORK_TEMPLATES.has(k)).map(([k, v]) => (
                      <option key={k} value={k}>{v}</option>
                    ))
                  ) : (
                    <>
                      <optgroup label={t('Жилые')}>
                        {Object.entries(TEMPLATE_LABELS).filter(([k]) => !COMMERCIAL_TEMPLATES.has(k) && !NETWORK_TEMPLATES.has(k)).map(([k, v]) => (
                          <option key={k} value={k}>{v}</option>
                        ))}
                      </optgroup>
                      <optgroup label={t('Коммерческие')}>
                        {Object.entries(TEMPLATE_LABELS).filter(([k]) => COMMERCIAL_TEMPLATES.has(k) && !NETWORK_TEMPLATES.has(k)).map(([k, v]) => (
                          <option key={k} value={k}>{v}</option>
                        ))}
                      </optgroup>
                    </>
                  )}
                </select>
              </div>
              <div className="form-group">
                <label>{t('Уровень комплектации')}</label>
                <select value={form.tier} onChange={e => setForm({ ...form, tier: e.target.value })}>
                  <option value="budget">{t('Бюджет')}</option>
                  <option value="standard">{t('Средний')}</option>
                  <option value="premium">{t('Люкс')}</option>
                </select>
              </div>
            </div>

            <div className="form-group">
              <label>{t('Клиент')}</label>
              <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
                <button
                  type="button"
                  className={`btn btn-sm ${form.client_mode === 'existing' ? 'btn-primary' : 'btn-secondary'}`}
                  onClick={() => setForm({ ...form, client_mode: 'existing' })}
                >{t('Из списка')}</button>
                <button
                  type="button"
                  className={`btn btn-sm ${form.client_mode === 'new' ? 'btn-primary' : 'btn-secondary'}`}
                  onClick={() => setForm({ ...form, client_mode: 'new' })}
                >{t('Новый клиент')}</button>
              </div>
              {form.client_mode === 'existing' ? (
                <select
                  value={form.client_id}
                  onChange={e => {
                    const id = e.target.value
                    const c = clients.find(x => String(x.id) === id)
                    setForm({
                      ...form,
                      client_id: id,
                      address: form.address || c?.address || '',
                    })
                  }}
                >
                  <option value="">{t('— без клиента —')}</option>
                  {clients.map(c => (
                    <option key={c.id} value={c.id}>
                      {c.name}{c.phone ? ` · ${c.phone}` : ''}
                    </option>
                  ))}
                </select>
              ) : (
                <>
                  <input
                    style={{ marginBottom: 8 }}
                    value={form.client_name}
                    onChange={e => setForm({ ...form, client_name: e.target.value })}
                    placeholder={t('Имя / компания')}
                  />
                  <div className="form-row">
                    <div className="form-group" style={{ marginBottom: 8 }}>
                      <label>{t('Телефон')}</label>
                      <input value={form.client_phone} onChange={e => setForm({ ...form, client_phone: e.target.value })} />
                    </div>
                    <div className="form-group" style={{ marginBottom: 8 }}>
                      <label>Email</label>
                      <input value={form.client_email} onChange={e => setForm({ ...form, client_email: e.target.value })} />
                    </div>
                  </div>
                  <div className="form-group" style={{ marginBottom: 0 }}>
                    <label>{t('Адрес клиента')}</label>
                    <input
                      value={form.client_address}
                      onChange={e => setForm({ ...form, client_address: e.target.value })}
                      placeholder={t('Если пусто — возьмётся адрес объекта')}
                    />
                  </div>
                </>
              )}
            </div>

            <div className="form-group">
              <label>{t('Амортизация (+5% от работ)')}</label>
              <select
                value={form.include_amortization ? '1' : '0'}
                onChange={e => setForm({ ...form, include_amortization: e.target.value === '1' })}
              >
                <option value="0">{t('Нет')}</option>
                <option value="1">{t('Да')}</option>
              </select>
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShowModal(false)}>{t('Отмена')}</button>
              <button
                className="btn btn-primary"
                onClick={create}
                disabled={
                  !form.name
                  || (form.client_mode === 'new' && !form.client_name.trim())
                }
              >{t('Создать и рассчитать')}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
