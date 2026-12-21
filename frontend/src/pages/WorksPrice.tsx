import { useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { useMobileUI } from '../useMobileUI'
import { useAuth } from '../auth'
import { WorkPrice, fmtMoney } from '../types'
import { t } from '../i18n'

export default function WorksPrice() {
  const native = useMobileUI() // списки карточками на телефоне — и в приложении, и в браузере
  const [items, setItems] = useState<WorkPrice[]>([])
  const [sections, setSections] = useState<string[]>([])
  const [section, setSection] = useState('')
  const [search, setSearch] = useState('')
  const [showModal, setShowModal] = useState(false)
  const { can } = useAuth()
  const canEditCatalog = can('catalog.edit')
  const [editingPrices, setEditingPrices] = useState(false)
  const [savingId, setSavingId] = useState<number | null>(null)
  const [form, setForm] = useState({ section: 'Общие', name: '', unit: 'шт', price: 0 })

  const load = () => {
    api.works.list({ section: section || undefined, q: search || undefined }).then(setItems)
    api.works.sections().then(setSections)
  }

  useEffect(() => { load() }, [section])

  const grouped = useMemo(() => {
    const map = new Map<string, WorkPrice[]>()
    for (const w of items) {
      const key = w.section || t('Общие')
      if (!map.has(key)) map.set(key, [])
      map.get(key)!.push(w)
    }
    return [...map.entries()]
  }, [items])

  const create = async () => {
    if (!form.name.trim()) return
    await api.works.create({
      section: form.section.trim() || 'Общие',
      name: form.name.trim(),
      unit: form.unit.trim() || 'шт',
      price: form.price,
    })
    setShowModal(false)
    setForm({ section: form.section || 'Общие', name: '', unit: 'шт', price: 0 })
    load()
  }

  const remove = async (id: number) => {
    if (!confirm(t('Удалить позицию из прайса?'))) return
    await api.works.delete(id)
    load()
  }

  const savePrice = async (w: WorkPrice, raw: string) => {
    const value = Number(raw)
    if (!Number.isFinite(value) || value < 0) return
    if (w.price === value) return
    setSavingId(w.id)
    try {
      const updated = await api.works.update(w.id, { price: value })
      setItems(prev => prev.map(row => (row.id === w.id ? updated : row)))
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось сохранить цену'))
      load()
    } finally {
      setSavingId(null)
    }
  }

  return (
    <div>
      <div className="page-title" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <span>{t('Прайс работ')}</span>
        {canEditCatalog && (
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            className={`btn btn-sm ${editingPrices ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setEditingPrices(v => !v)}
          >
            {editingPrices ? t('Готово') : t('Изменить')}
          </button>
          <button className="btn btn-primary btn-sm" onClick={() => setShowModal(true)}>{t('+ Работа')}</button>
        </div>
        )}
      </div>
      <p style={{ color: 'var(--muted)', fontSize: '0.92rem', marginTop: -6, marginBottom: 14, maxWidth: '62ch' }}>
        {t('Наименование и стоимость работ для подстановки в смету объекта. Без тегов и уровней комплектации.')}
        {editingPrices ? t(' Режим правки: меняйте цену в таблице — сохраняется при уходе с поля.') : ''}
      </p>

      <div className="card" style={{ marginBottom: 14 }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
          <input
            className="input"
            placeholder={t('Поиск…')}
            value={search}
            onChange={e => setSearch(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter') load() }}
            style={{ maxWidth: 280 }}
          />
          <button className="btn btn-secondary btn-sm" onClick={load}>{t('Найти')}</button>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            <button
              type="button"
              className={`btn btn-sm type-chip ${!section ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setSection('')}
            >
              {t('Все')}
            </button>
            {sections.map(s => (
              <button
                key={s}
                type="button"
                className={`btn btn-sm type-chip ${section === s ? 'btn-primary' : 'btn-secondary'}`}
                onClick={() => setSection(s)}
              >
                {s}
              </button>
            ))}
          </div>
        </div>
      </div>

      {grouped.length === 0 ? (
        <div className="empty">{t('Прайса пока нет — добавьте первую работу')}</div>
      ) : (
        grouped.map(([sec, rows]) => (
          <div className="card" key={sec} style={{ marginBottom: 12, padding: native ? 0 : undefined }}>
            <div className="card-header" style={native ? { padding: '12px 14px', borderBottom: '2px solid var(--border-strong, var(--border))' } : undefined}>{sec}</div>
            {native ? (
              <div className="works-native-rows">
                {rows.map(w => (
                  <div key={w.id} className="works-native-row">
                    <div className="works-native-row-body">
                      <div className="works-native-row-name">{w.name}</div>
                      <div className="works-native-row-unit">{w.unit}</div>
                      <div className="works-native-row-price">
                        {editingPrices ? (
                          <input
                            key={`${w.id}-${w.price}`}
                            type="number"
                            className="price-edit-input price-edit-input-native"
                            defaultValue={w.price}
                            disabled={savingId === w.id}
                            onBlur={e => void savePrice(w, e.target.value)}
                            onKeyDown={e => {
                              if (e.key === 'Enter') (e.target as HTMLInputElement).blur()
                            }}
                          />
                        ) : (
                          fmtMoney(w.price)
                        )}
                      </div>
                    </div>
                    {canEditCatalog && <button type="button" className="btn btn-danger btn-sm btn-icon works-native-row-del" onClick={() => remove(w.id)}>✕</button>}
                  </div>
                ))}
              </div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>{t('Наименование работ')}</th>
                      <th style={{ width: 80 }}>{t('Ед.')}</th>
                      <th style={{ width: 140 }}>{t('Цена')}</th>
                      <th style={{ width: 70 }} />
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map(w => (
                      <tr key={w.id}>
                        <td>{w.name}</td>
                        <td>{w.unit}</td>
                        <td>
                          {editingPrices ? (
                            <input
                              key={`${w.id}-${w.price}`}
                              type="number"
                              className="price-edit-input"
                              defaultValue={w.price}
                              disabled={savingId === w.id}
                              onBlur={e => void savePrice(w, e.target.value)}
                              onKeyDown={e => {
                                if (e.key === 'Enter') (e.target as HTMLInputElement).blur()
                              }}
                            />
                          ) : (
                            fmtMoney(w.price)
                          )}
                        </td>
                        <td>
                          {canEditCatalog && <button type="button" className="row-delete" title={t('Удалить работу')} aria-label={t('Удалить работу')} onClick={() => remove(w.id)}>✕</button>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ))
      )}

      {showModal && (
        <div className="modal-overlay" onClick={() => setShowModal(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-title">{t('Новая работа в прайсе')}</div>
            <div className="form-group">
              <label>{t('Раздел')}</label>
              <input
                list="work-sections"
                value={form.section}
                onChange={e => setForm({ ...form, section: e.target.value })}
                placeholder={t('Монтаж кабеля')}
              />
              <datalist id="work-sections">
                {sections.map(s => <option key={s} value={s} />)}
              </datalist>
            </div>
            <div className="form-group">
              <label>{t('Наименование')}</label>
              <input value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} autoFocus />
            </div>
            <div className="form-row">
              <div className="form-group">
                <label>{t('Ед.')}</label>
                <input value={form.unit} onChange={e => setForm({ ...form, unit: e.target.value })} />
              </div>
              <div className="form-group">
                <label>{t('Цена')}</label>
                <input type="number" value={form.price || ''} onChange={e => setForm({ ...form, price: e.target.value === '' ? 0 : +e.target.value })} />
              </div>
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShowModal(false)}>{t('Отмена')}</button>
              <button className="btn btn-primary" disabled={!form.name.trim()} onClick={create}>{t('Добавить')}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
