import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, Rack, RackCatalogItem, RackEquip, RackOverride, RackSpec, RacksData } from '../../api'
import { t } from '../../i18n'

const KIND_RU: Record<string, string> = {
  lan: t('Розетка RJ-45'),
  access: 'СКУД',
  wifi: 'Wi-Fi',
  camera: t('Камера'),
}

const EQ_RU: Record<string, string> = {
  patch: t('Патч-панель'),
  organizer: t('Органайзер'),
  switch: t('Коммутатор'),
  router: t('Маршрутизатор'),
  nvr: t('Видеорегистратор'),
  wlc: t('Контроллер Wi-Fi'),
  ups: 'ИБП',
  pdu: t('Блок розеток'),
  shelf: t('Полка'),
  odf: t('Оптический кросс'),
}

type Tab = 'cross' | 'links' | 'power'

const BOTTOM = new Set(['ups', 'pdu'])
const SWITCHY = new Set(['switch'])

type Draft = {
  mode: 'replace' | 'add'
  key?: string          // позиция автосостава (замена)
  extraId?: string      // добавленная вручную (правка)
  kind: string
  materialId: number | null
  customer: boolean
  name: string
  units: number
  ports: number
  poe: number
  sfp: number
  power: number
}

function specOf(d: Draft): RackSpec {
  return {
    kind: d.kind,
    material_id: d.customer ? null : d.materialId,
    name: d.customer ? d.name.trim() : undefined,
    customer: d.customer,
    units: d.units,
    ports: d.ports,
    poe_ports: d.poe,
    sfp: d.sfp,
    power_w: d.power,
  }
}

/** Окно замены / добавления оборудования: позиция каталога или своё (поставка заказчика). */
function EquipDialog({ draft, catalog, busy, onClose, onSave }: {
  draft: Draft; catalog: RackCatalogItem[]; busy: boolean; onClose: () => void; onSave: (d: Draft) => void
}) {
  const [d, setD] = useState<Draft>(draft)
  const options = useMemo(
    () => catalog.filter(c => d.mode === 'add' || c.kind === d.kind || (d.kind === 'other')),
    [catalog, d.kind, d.mode],
  )
  const pick = (id: number) => {
    const c = catalog.find(x => x.id === id)
    if (!c) return
    setD(prev => ({
      ...prev, materialId: c.id, kind: prev.mode === 'add' ? c.kind : prev.kind, customer: false,
      units: c.units, ports: c.ports, poe: c.poe_ports, sfp: c.sfp, power: c.power_w,
    }))
  }
  const num = (v: string) => Math.max(0, Math.min(96, Math.round(Number(v) || 0)))
  const ok = d.customer ? d.name.trim().length > 0 : d.materialId != null
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <div className="modal-title">{d.mode === 'add' ? t('Добавить оборудование') : t('Заменить модель')}</div>
        {d.mode === 'add' && (
          <div className="settings-segmented" style={{ marginBottom: 12 }}>
            <button type="button" className={!d.customer ? 'active' : ''} onClick={() => setD({ ...d, customer: false })}>{t('Из каталога')}</button>
            <button type="button" className={d.customer ? 'active' : ''} onClick={() => setD({ ...d, customer: true, materialId: null })}>{t('Оборудование заказчика')}</button>
          </div>
        )}
        {d.customer ? (
          <>
            <div className="form-group">
              <label>{t('Название')}</label>
              <input value={d.name} maxLength={120} placeholder={t('Сервер, СХД, АТС…')} onChange={e => setD({ ...d, name: e.target.value })} />
            </div>
            <div className="form-group">
              <label>{t('Что это')}</label>
              <select value={d.kind} onChange={e => setD({ ...d, kind: e.target.value })}>
                <option value="other">{t('Прочее (сервер, СХД, АТС…)')}</option>
                <option value="switch">{t('Коммутатор (к нему подключатся линии)')}</option>
                <option value="router">{t('Маршрутизатор')}</option>
                <option value="nvr">{t('Видеорегистратор')}</option>
              </select>
            </div>
          </>
        ) : (
          <div className="form-group">
            <label>{t('Позиция каталога')}</label>
            <select value={d.materialId ?? ''} onChange={e => pick(Number(e.target.value))}>
              <option value="" disabled>{t('— выберите —')}</option>
              {options.map(c => (
                <option key={c.id} value={c.id}>{c.name}{c.brand ? ` · ${c.brand}` : ''}{c.sku ? ` · ${c.sku}` : ''}</option>
              ))}
            </select>
            {!options.length && <div className="racks-hint">{t('В каталоге нет подходящих позиций — добавьте их в «Каталог материалов».')}</div>}
          </div>
        )}
        <div className="form-row racks-spec">
          <div className="form-group">
            <label>{t('Высота, U')}</label>
            <input type="number" min={0} max={12} value={d.units} onChange={e => setD({ ...d, units: Math.min(12, num(e.target.value)) })} />
          </div>
          {(SWITCHY.has(d.kind) || d.kind === 'router' || d.kind === 'patch') && (
            <div className="form-group">
              <label>{t('Портов RJ-45')}</label>
              <input type="number" min={0} max={96} value={d.ports} onChange={e => setD({ ...d, ports: num(e.target.value) })} />
            </div>
          )}
          {SWITCHY.has(d.kind) && (
            <>
              <div className="form-group">
                <label>{t('Из них PoE')}</label>
                <input type="number" min={0} max={96} value={d.poe} onChange={e => setD({ ...d, poe: num(e.target.value) })} />
              </div>
              <div className="form-group">
                <label>SFP</label>
                <input type="number" min={0} max={8} value={d.sfp} onChange={e => setD({ ...d, sfp: num(e.target.value) })} />
              </div>
            </>
          )}
          <div className="form-group">
            <label>{t('Мощность, Вт')}</label>
            <input type="number" min={0} max={5000} value={d.power}
              onChange={e => setD({ ...d, power: Math.max(0, Math.min(5000, Number(e.target.value) || 0)) })} />
          </div>
        </div>
        <div className="racks-hint">
          {d.units === 0 ? t('Высота 0 — ставится на полку. ') : ''}
          {t('Характеристики подставлены из каталога — проверьте по паспорту. Порты коммутаторов перераспределятся автоматически.')}
          {d.customer ? t(' Оборудование заказчика попадает на схемы и в спецификацию с пометкой, но не в смету.') : ''}
        </div>
        <div className="modal-actions">
          <button type="button" className="btn btn-secondary" onClick={onClose}>{t('Отмена')}</button>
          <button type="button" className="btn btn-primary" disabled={!ok || busy} onClick={() => onSave(d)}>{t('Сохранить')}</button>
        </div>
      </div>
    </div>
  )
}

function fmtLen(v: number) {
  return v ? v.toLocaleString('ru-RU', { maximumFractionDigits: 1 }) : '—'
}

/** Фасад шкафа: юниты снизу вверх, оборудование — цветными плашками по типу. */
function RackFront({ rack }: { rack: Rack }) {
  const U = 18
  const W = 250
  const pad = 26
  const h = rack.size_u * U
  const byDes = new Map(rack.equipment.map(e => [e.des, e]))
  const placed = rack.equipment.filter(e => e.u_from > 0)
  const label = (e: RackEquip) => {
    if (e.kind === 'shelf') {
      const on = e.hosts.map(d => byDes.get(d)).filter(Boolean) as RackEquip[]
      return on.length ? t('Полка: {v0}', { v0: on.map(x => `${x.des} ${x.sku}`).join(', ') }) : t('Полка')
    }
    if (e.kind === 'organizer') return t('Органайзер')
    if (e.kind === 'pdu') return t('{v0} Блок розеток', { v0: e.des })
    return `${e.des ? e.des + ' ' : ''}${e.kind === 'patch' || e.kind === 'odf' ? EQ_RU[e.kind] : e.sku}`
  }
  return (
    <svg className="rack-front" viewBox={`0 0 ${W + pad * 2} ${h + 24}`} role="img" aria-label={t('Фасад шкафа {v0}', { v0: rack.name })}>
      <rect x={pad - 10} y={4} width={W + 20} height={h + 16} rx={10} className="rack-body" />
      {Array.from({ length: rack.size_u }, (_, i) => {
        const u = i + 1
        const y = 12 + h - u * U
        return (
          <g key={u}>
            <line x1={pad} x2={pad + W} y1={y + U} y2={y + U} className="rack-u-line" />
            <text x={pad - 14} y={y + U / 2 + 4} className="rack-u-num">{u}</text>
          </g>
        )
      })}
      {placed.map(e => {
        const units = Math.max(e.units, 1)
        const y = 12 + h - (e.u_from + units - 1) * U
        return (
          <g key={`${e.kind}-${e.u_from}`}>
            <rect x={pad + 3} y={y + 2} width={W - 6} height={units * U - 4} rx={5} className={`rack-eq rack-eq-${e.kind}`} />
            <text x={pad + W / 2} y={y + (units * U) / 2 + 4} className="rack-eq-text">{label(e)}</text>
          </g>
        )
      })}
    </svg>
  )
}

export default function RacksView({ projectId, canEdit }: { projectId: number; canEdit: boolean }) {
  const [data, setData] = useState<RacksData | null>(null)
  const [error, setError] = useState('')
  const [sel, setSel] = useState<string>('')
  const [tab, setTab] = useState<Tab>('cross')
  const [busy, setBusy] = useState(false)
  const [name, setName] = useState('')

  const load = useCallback(async () => {
    try {
      const d = await api.racks.get(projectId)
      setData(d)
      setError('')
      setSel(prev => (d.racks.some(r => r.id === prev) ? prev : d.racks[0]?.id || ''))
    } catch (e) {
      setError(e instanceof Error ? e.message : t('Не удалось загрузить шкафы'))
    }
  }, [projectId])

  useEffect(() => { void load() }, [load])

  const rack = useMemo(() => data?.racks.find(r => r.id === sel) || null, [data, sel])
  useEffect(() => { setName(rack?.name || '') }, [rack?.id, rack?.name])

  const [draft, setDraft] = useState<Draft | null>(null)

  const save = async (body: { name?: string | null; sku?: string | null; reset?: boolean } & RackOverride) => {
    if (!rack) return
    setBusy(true)
    try {
      setData(await api.racks.update(projectId, rack.id, body))
      setDraft(null)
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось сохранить'))
    } finally {
      setBusy(false)
    }
  }

  if (error) return <div className="card"><div className="empty">{error}</div></div>
  if (!data) return <div className="card"><div className="empty">{t('Загрузка…')}</div></div>
  const total = data.racks.reduce((n, r) => n + r.ports.length, 0)
  if (!total) {
    return (
      <div className="card">
        <div className="empty">
          {t('Слаботочных линий пока нет. Поставьте на плане точки RJ-45, камер, Wi-Fi или СКУД и «Слаботочный шкаф» (их может быть несколько — серверная и кроссовые), затем пересчитайте объект.')}
        </div>
      </div>
    )
  }

  const usedSwitch = rack ? rack.equipment.filter(e => e.kind === 'switch') : []
  const ov: RackOverride = rack?.override || {}
  const items = ov.items || {}
  const extra = ov.extra || []
  const stackKeys = rack
    ? rack.equipment.filter(e => e.u_from > 0 && !BOTTOM.has(e.kind)).sort((a, b) => b.u_from - a.u_from).map(e => e.key)
    : []
  const rows = rack
    ? [...rack.equipment].sort((a, b) => {
        const ua = a.u_from || (rack.equipment.find(s => s.hosts.includes(a.des || a.name))?.u_from ?? 0) - 0.5
        const ub = b.u_from || (rack.equipment.find(s => s.hosts.includes(b.des || b.name))?.u_from ?? 0) - 0.5
        return ub - ua
      })
    : []

  const move = (key: string, dir: -1 | 1) => {
    const order = [...stackKeys]
    const i = order.indexOf(key)
    const j = i + dir
    if (i < 0 || j < 0 || j >= order.length) return
    ;[order[i], order[j]] = [order[j], order[i]]
    void save({ order })
  }
  const remove = (e: RackEquip) => {
    if (e.key.startsWith('extra:')) {
      void save({ extra: extra.filter(x => `extra:${x.id}` !== e.key) })
      return
    }
    void save({ items: { ...items, [e.key]: { remove: true, name: `${e.des ? e.des + ' ' : ''}${e.name}` } } })
  }
  const restore = (key: string) => {
    const next = { ...items }
    delete next[key]
    void save({ items: next })
  }
  const openReplace = (e: RackEquip) => setDraft({
    mode: e.key.startsWith('extra:') ? 'add' : 'replace', key: e.key,
    extraId: e.key.startsWith('extra:') ? e.key.slice(6) : undefined,
    kind: e.kind, materialId: e.material_id, customer: e.customer, name: e.customer ? e.name : '',
    units: e.units, ports: e.ports, poe: e.poe_ports, sfp: e.sfp, power: e.power_w,
  })
  const saveDraft = (d: Draft) => {
    if (d.extraId || d.mode === 'add') {
      const spec = { ...specOf(d), id: d.extraId || Math.random().toString(36).slice(2, 10) }
      const list = d.extraId ? extra.map(x => (x.id === d.extraId ? spec : x)) : [...extra, spec]
      void save({ extra: list })
    } else if (d.key) {
      void save({ items: { ...items, [d.key]: specOf(d) } })
    }
  }
  const power = rack ? rack.outlets.reduce((n, o) => n + o.w, 0) : 0

  return (
    <div className="racks">
      <div className="racks-head card">
        <div className="racks-chips">
          {data.racks.map(r => (
            <button
              key={r.id}
              type="button"
              className={`racks-chip${r.id === sel ? ' active' : ''}`}
              onClick={() => setSel(r.id)}
            >
              <strong>{r.name}</strong>
              <span>{r.place}</span>
              {r.main && <em>{t('главный')}</em>}
            </button>
          ))}
        </div>
        <div className="racks-summary">
          {data.racks.length > 1 ? t('{v0} шкафа · ', { v0: data.racks.length }) : ''}{total} {t('линий СКС ·')}
          {' '}{t('каждая линия идёт к ближайшему шкафу по трассам плана')}
        </div>
      </div>

      {rack && (
        <div className="racks-body">
          <div className="card racks-front-card">
            {rack.kind === 'rack' ? (
              <>
                <div className="racks-front-title">{rack.model}</div>
                <div className="racks-front-sub">{t('занято')} {rack.used_u} {t('из')} {rack.size_u}U · {rack.mount === 'floor' ? t('напольный') : t('настенный')}</div>
                <RackFront rack={rack} />
              </>
            ) : (
              <>
                <div className="racks-front-title">{t('Слаботочный щит')} {rack.name}</div>
                <div className="racks-front-sub">{t('Квартира / дом: без 19" стойки, кабели обжимаются вилкой RJ-45. Состав щита считается автоматически.')}</div>
                <ul className="racks-box-list">
                  {rack.equipment.map(e => <li key={e.des || e.sku}><b>{e.des}</b> {e.name}</li>)}
                </ul>
              </>
            )}
          </div>

          <div className="racks-side">
            <div className="card">
              <div className="card-header">{t('Шкаф')}</div>
              <div className="form-row">
                <div className="form-group">
                  <label>{t('Обозначение')}</label>
                  <input value={name} disabled={!canEdit || busy} maxLength={20}
                    onChange={e => setName(e.target.value)}
                    onBlur={() => { if (name.trim() !== rack.name) void save({ name: name.trim() || null }) }} />
                </div>
                {rack.kind === 'rack' && (
                  <div className="form-group">
                    <label>{t('Типоразмер')}</label>
                    <select value={rack.sku} disabled={!canEdit || busy} onChange={e => void save({ sku: e.target.value })}>
                      {data.models.map(m => (
                        <option key={m.sku} value={m.sku} disabled={m.units < rack.used_u}>
                          {m.units}U {m.mount === 'floor' ? t('напольный') : t('настенный')}{m.units < rack.used_u ? t(' — мал') : ''}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
              </div>
              <div className="racks-facts">
                <div><span>{t('Место')}</span><b>{rack.place}</b></div>
                <div><span>{t('Линий')}</span><b>{rack.ports.length}</b></div>
                <div><span>{t('Коммутаторы')}</span><b>{usedSwitch.map(s => s.sku).join(', ') || '—'}</b></div>
                <div><span>{t('Питание')}</span><b>≈ {power} {t('Вт')}</b></div>
                {rack.trunk && (
                  <div>
                    <span>{t('Магистраль до')} {rack.trunk.to}</span>
                    <b>
                      {rack.trunk.medium === 'ОВ' ? t('оптика') : 'UTP'}
                      {rack.trunk.length ? t(', {v0} м', { v0: fmtLen(rack.trunk.length) }) : t(', длина по месту')}
                    </b>
                  </div>
                )}
              </div>
              <div className="racks-hint">
                {t('Состав считается по линиям шкафа; ручные правки ниже. Смета и РД сетей связи берут тот же состав.')}
              </div>
            </div>
          </div>
        </div>
      )}

      {rack && rack.kind === 'rack' && (
        <div className="card racks-equip">
          <div className="racks-equip-head">
            <div className="card-header" style={{ margin: 0, border: 'none', padding: 0 }}>{t('Оборудование шкафа')}</div>
            {canEdit && (
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {rack.edited && (
                  <button type="button" className="btn btn-secondary btn-sm" disabled={busy}
                    onClick={() => { if (confirm(t('Вернуть автоматический состав шкафа? Ручные правки будут удалены.'))) void save({ reset: true }) }}>
                    {t('Вернуть автосостав')}
                  </button>
                )}
                <button type="button" className="btn btn-primary btn-sm" disabled={busy}
                  onClick={() => setDraft({ mode: 'add', kind: 'other', materialId: null, customer: false, name: '', units: 1, ports: 0, poe: 0, sfp: 0, power: 0 })}>
                  {t('+ Добавить')}
                </button>
              </div>
            )}
          </div>
          <div className="racks-equip-list">
            {rows.map(e => {
              const onShelf = !e.u_from
              const top = stackKeys.indexOf(e.key)
              return (
                <div key={e.key} className={`racks-equip-row${onShelf ? ' on-shelf' : ''}`}>
                  <div className="racks-equip-u">{e.u_from ? (e.units > 1 ? `${e.u_from}–${e.u_from + e.units - 1}` : e.u_from) : t('полка')}</div>
                  <div className="racks-equip-main">
                    <div className="racks-equip-name">
                      {e.des && <b>{e.des}</b>} {e.name}
                    </div>
                    <div className="racks-equip-meta">
                      {EQ_RU[e.kind] || t('Оборудование')}
                      {e.kind === 'switch' && t(' · {v0} портов{v1}{v2}', { v0: e.ports, v1: e.poe_ports ? `, PoE ${e.poe_ports}` : '', v2: e.sfp ? `, SFP ${e.sfp}` : '' })}
                      {e.customer ? t(' · заказчика') : !e.auto ? t(' · изменено') : ''}
                      {e.note && !e.customer ? ` · ${e.note}` : ''}
                    </div>
                  </div>
                  {canEdit && (
                    <div className="racks-equip-actions">
                      {top >= 0 && (
                        <>
                          <button type="button" className="btn btn-secondary btn-sm btn-icon" title={t('Выше')} disabled={busy || top === 0} onClick={() => move(e.key, -1)}>↑</button>
                          <button type="button" className="btn btn-secondary btn-sm btn-icon" title={t('Ниже')} disabled={busy || top === stackKeys.length - 1} onClick={() => move(e.key, 1)}>↓</button>
                        </>
                      )}
                      {!e.key.startsWith('switch:more') && (
                        <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => openReplace(e)}>
                          {e.key.startsWith('extra:') ? t('Изменить') : t('Заменить')}
                        </button>
                      )}
                      {e.kind !== 'patch' && !e.key.startsWith('switch:more') && (
                        <button type="button" className="btn btn-danger btn-sm btn-icon" title={t('Убрать')} disabled={busy} onClick={() => remove(e)}>✕</button>
                      )}
                    </div>
                  )}
                </div>
              )
            })}
            {rack.removed.map(x => (
              <div key={x.key} className="racks-equip-row removed">
                <div className="racks-equip-u">—</div>
                <div className="racks-equip-main">
                  <div className="racks-equip-name">{x.name}</div>
                  <div className="racks-equip-meta">{t('убрано вручную')}</div>
                </div>
                {canEdit && (
                  <div className="racks-equip-actions">
                    <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => restore(x.key)}>{t('Вернуть')}</button>
                  </div>
                )}
              </div>
            ))}
          </div>
          <div className="racks-hint">
            {t('Патч-панели убрать нельзя — на них приходят линии, но их можно заменить (например, на 48 портов). Если после правок линиям не хватает портов, коммутатор добавляется сам.')}
          </div>
        </div>
      )}

      {draft && data && (
        <EquipDialog draft={draft} catalog={data.catalog} busy={busy} onClose={() => setDraft(null)} onSave={saveDraft} />
      )}

      {rack && (
        <div className="card racks-tables">
          <div className="settings-segmented racks-tabs">
            <button type="button" className={tab === 'cross' ? 'active' : ''} onClick={() => setTab('cross')}>{t('Кроссировка')}</button>
            <button type="button" className={tab === 'links' ? 'active' : ''} onClick={() => setTab('links')}>{t('Соединения')}</button>
            <button type="button" className={tab === 'power' ? 'active' : ''} onClick={() => setTab('power')}>{t('Питание')}</button>
          </div>
          <div className="table-wrap">
            {tab === 'cross' && (
              <table>
                <thead>
                  <tr><th>{t('Патч-панель')}</th><th>{t('Линия')}</th><th>{t('Помещение')}</th><th>{t('Точка')}</th><th>{t('Коммутатор')}</th><th className="num">{t('Длина, м')}</th></tr>
                </thead>
                <tbody>
                  {rack.ports.map(p => (
                    <tr key={p.line}>
                      <td>{p.panel ? `${p.panel}:${p.panel_port}` : '—'}</td>
                      <td><b>{p.line}</b></td>
                      <td>{p.room || '—'}</td>
                      <td>{KIND_RU[p.kind] || p.kind}</td>
                      <td>{p.switch ? `${p.switch}:${p.switch_port}` : '—'}</td>
                      <td className="num">{fmtLen(p.length)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {tab === 'links' && (
              <table>
                <thead><tr><th>{t('Откуда')}</th><th>{t('Куда')}</th><th>{t('Среда')}</th><th>{t('Назначение')}</th></tr></thead>
                <tbody>
                  {rack.links.filter(l => !l.a.startsWith('X')).map((l, i) => (
                    <tr key={i}>
                      <td>{l.a}:{l.a_port}</td>
                      <td>{l.b_port && l.b_port !== '—' ? `${l.b}:${l.b_port}` : l.b}</td>
                      <td>{l.medium}</td>
                      <td>{l.note}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {tab === 'power' && (
              <table>
                <thead><tr><th>{t('Розетка')}</th><th>{t('Потребитель')}</th><th className="num">{t('Мощность, Вт')}</th></tr></thead>
                <tbody>
                  {rack.outlets.map((o, i) => (
                    <tr key={o.des}><td>{t('Р')}{i + 1}</td><td>{o.des} {o.name}</td><td className="num">{o.w}</td></tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
