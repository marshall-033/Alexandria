import { useEffect, useState } from 'react'
import { authHeaders, coverageApi, CoverageDocument, EstimateItem, House } from '../coverageApi'
import { getApiBase } from '../config'
import { t } from '../i18n'

export const money = (n: number) =>
  n.toLocaleString('ru-RU', { minimumFractionDigits: 0, maximumFractionDigits: 2 }) + ' ₽'

export const isImage = (d: CoverageDocument) => (d.content_type || '').startsWith('image/')

/** Миниатюра картинки: файл берётся с авторизацией, поэтому через blob. */
export function DocThumb({ doc }: { doc: CoverageDocument }) {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    if (!isImage(doc)) return
    let objectUrl: string | null = null
    let cancelled = false
    fetch(`${getApiBase()}/coverage/documents/${doc.id}/file`, { headers: authHeaders() })
      .then(r => (r.ok ? r.blob() : Promise.reject()))
      .then(b => {
        if (cancelled) return
        objectUrl = URL.createObjectURL(b)
        setUrl(objectUrl)
      })
      .catch(() => {})
    return () => {
      cancelled = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [doc])
  if (url) return <img src={url} alt="" onError={() => setUrl(null)} />
  const ext = (doc.original_name || '').split('.').pop()?.slice(0, 4).toUpperCase() || 'ФАЙЛ'
  return <span className="coverage-tile-ext">{ext}</span>
}

export function EstimateTab({
  house,
  canEdit,
  onChange,
  startWithRow = false,
}: {
  house: House
  canEdit: boolean
  onChange: (h: House) => void
  startWithRow?: boolean // новая смета: сразу одна пустая строка
}) {
  const [items, setItems] = useState<EstimateItem[]>(
    house.estimate_items.length || !startWithRow ? house.estimate_items : [{ name: '', unit: 'шт', quantity: 1, price: 0 }],
  )
  const [saving, setSaving] = useState(false)
  const total = items.reduce((s, i) => s + (Number(i.quantity) || 0) * (Number(i.price) || 0), 0)
  const dirty = JSON.stringify(items) !== JSON.stringify(house.estimate_items)

  const update = (idx: number, patch: Partial<EstimateItem>) =>
    setItems(items.map((it, i) => (i === idx ? { ...it, ...patch } : it)))

  const save = async () => {
    setSaving(true)
    try {
      const h = await coverageApi.saveEstimate(house.id, items)
      setItems(h.estimate_items)
      onChange(h)
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось сохранить смету'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div>
      {items.length === 0 && <div className="coverage-empty">{t('Смета пустая.')}</div>}
      {items.length > 0 && (
        <table className="coverage-estimate">
          <thead>
            <tr>
              <th>{t('Позиция')}</th>
              <th>{t('Ед.')}</th>
              <th>{t('Кол-во')}</th>
              <th>{t('Цена')}</th>
              <th>{t('Сумма')}</th>
              {canEdit && <th />}
            </tr>
          </thead>
          <tbody>
            {items.map((it, i) => (
              <tr key={it.id ?? `n${i}`}>
                <td><input disabled={!canEdit} value={it.name} onChange={e => update(i, { name: e.target.value })} /></td>
                <td><input disabled={!canEdit} value={it.unit} onChange={e => update(i, { unit: e.target.value })} className="w-unit" /></td>
                <td><input disabled={!canEdit} inputMode="decimal" value={it.quantity} onChange={e => update(i, { quantity: Number(e.target.value.replace(',', '.')) || 0 })} className="w-num" /></td>
                <td><input disabled={!canEdit} inputMode="decimal" value={it.price} onChange={e => update(i, { price: Number(e.target.value.replace(',', '.')) || 0 })} className="w-num" /></td>
                <td className="num">{money((it.quantity || 0) * (it.price || 0))}</td>
                {canEdit && (
                  <td><button type="button" className="row-delete" onClick={() => setItems(items.filter((_, j) => j !== i))}>✕</button></td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="coverage-estimate-total">{t('Итого:')} <strong>{money(total)}</strong></div>
      {canEdit && (
        <div className="coverage-upload">
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => setItems([...items, { name: '', unit: 'шт', quantity: 1, price: 0 }])}>
            {t('+ Строка')}
          </button>
          <button type="button" className="btn btn-primary btn-sm" disabled={!dirty || saving} onClick={save}>
            {saving ? t('Сохраняю…') : t('Сохранить смету')}
          </button>
        </div>
      )}
    </div>
  )
}
