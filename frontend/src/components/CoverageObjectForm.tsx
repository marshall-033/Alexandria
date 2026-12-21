import { useState } from 'react'
import { HOUSE_KIND, HOUSE_STATUS, HouseKind, HouseStatus, HouseUpdate } from '../coverageApi'
import { t } from '../i18n'

const toInt = (v: string): number | null => (v.trim() === '' ? null : Math.max(0, parseInt(v, 10) || 0))

/**
 * Анкета нового объекта — второй шаг после контура на карте.
 * Точка объекта уже посчитана по центру контура, адрес задаёт пользователь (у стройки его может не быть в OSM).
 */
export default function CoverageObjectForm({
  lat,
  lng,
  nearby,
  onBack,
  onCancel,
  onSave,
}: {
  lat: number
  lng: number
  nearby?: string
  onBack: () => void
  onCancel: () => void
  onSave: (draft: HouseUpdate) => Promise<void>
}) {
  const [form, setForm] = useState<HouseUpdate>({ kind: 'private', status: 'connected' })
  const [busy, setBusy] = useState(false)

  const save = async () => {
    setBusy(true)
    try {
      await onSave({ ...form, address: form.address?.trim() || undefined, name: form.name?.trim() || null })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={busy ? undefined : onCancel}>
      <div className="modal coverage-object-form" onClick={e => e.stopPropagation()}>
        <div className="modal-title">{t('Новый объект')}</div>
        <p className="coverage-empty" style={{ marginTop: 0 }}>
          {t('Точка объекта поставлена по центру контура:')} {lat.toFixed(6)}, {lng.toFixed(6)}
        </p>

        <div className="form-group">
          <label>{t('Тип здания')}</label>
          <div className="coverage-kind-switch">
            {(Object.keys(HOUSE_KIND) as HouseKind[]).map(k => (
              <button
                key={k}
                type="button"
                className={`coverage-kind-btn${form.kind === k ? ' is-active' : ''}${k === 'commercial' ? ' is-commercial' : ''}`}
                onClick={() => setForm({ ...form, kind: k })}
              >
                {HOUSE_KIND[k].label}
              </button>
            ))}
          </div>
        </div>
        <div className="form-group">
          <label>{t('Адрес')}</label>
          <input
            autoFocus
            value={form.address || ''}
            onChange={e => setForm({ ...form, address: e.target.value })}
            placeholder={t('улица Ленина, 12 или «ЖК Солнечный, корпус 3»')}
          />
          {nearby && !form.address && (
            <button type="button" className="coverage-link" onClick={() => setForm({ ...form, address: nearby })}>
              {t('Рядом:')} {nearby}{t('. Подставить')}
            </button>
          )}
        </div>
        <div className="form-group">
          <label>{t('Название объекта')}</label>
          <input
            value={form.name || ''}
            onChange={e => setForm({ ...form, name: e.target.value })}
            placeholder={form.kind === 'commercial' ? t('ТЦ «Галерея», офис «Ромашка»') : t('Дом Иванова')}
          />
        </div>
        <div className="form-row">
          <div className="form-group">
            <label>{t('Статус')}</label>
            <select value={form.status || 'connected'} onChange={e => setForm({ ...form, status: e.target.value as HouseStatus })}>
              {(Object.keys(HOUSE_STATUS) as HouseStatus[]).map(s => (
                <option key={s} value={s}>{HOUSE_STATUS[s].label}</option>
              ))}
            </select>
          </div>
          <div className="form-group">
            <label>{t('Этажей')}</label>
            <input inputMode="numeric" value={form.floors ?? ''} onChange={e => setForm({ ...form, floors: toInt(e.target.value) })} />
          </div>
        </div>
        <div className="form-row">
          <div className="form-group">
            <label>{t('Контакт')}</label>
            <input value={form.contact_name || ''} onChange={e => setForm({ ...form, contact_name: e.target.value })} />
          </div>
          <div className="form-group">
            <label>{t('Телефон')}</label>
            <input type="tel" value={form.contact_phone || ''} onChange={e => setForm({ ...form, contact_phone: e.target.value })} />
          </div>
        </div>
        <div className="form-group">
          <label>{t('Заметки')}</label>
          <textarea rows={3} value={form.notes || ''} onChange={e => setForm({ ...form, notes: e.target.value })} />
        </div>
        <div className="modal-actions">
          <button className="btn btn-secondary" onClick={onBack} disabled={busy}>{t('← Изменить контур')}</button>
          <button className="btn btn-primary" onClick={save} disabled={busy}>{busy ? t('Сохраняю…') : t('Создать объект')}</button>
        </div>
      </div>
    </div>
  )
}
