import { useEffect, useRef, useState } from 'react'
import { AddressHit, coverageApi } from '../coverageApi'
import CoverageDrawDialog, { DrawnBuilding } from './CoverageDrawDialog'
import { t } from '../i18n'

/**
 * Адрес объекта из базы адресов (дома края на офлайн-карте).
 * Нет адреса в базе (стройка) — «Нарисовать на карте»: здание обводится сразу, точка — центр контура.
 */
export default function AddressPicker({
  value,
  onChange,
  picked,
  onPick,
  drawn,
  onDraw,
}: {
  value: string
  onChange: (text: string) => void
  picked: AddressHit | null
  onPick: (hit: AddressHit | null) => void
  drawn: DrawnBuilding | null
  onDraw: (b: DrawnBuilding | null) => void
}) {
  const [hits, setHits] = useState<AddressHit[]>([])
  const [open, setOpen] = useState(false)
  const [showDraw, setShowDraw] = useState(false)
  const boxRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open || value.trim().length < 3) { setHits([]); return }
    const tt = setTimeout(() => {
      coverageApi.addresses(value).then(setHits).catch(() => setHits([]))
    }, 250)
    return () => clearTimeout(tt)
  }, [value, open])

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false)
    }
    window.addEventListener('mousedown', close)
    return () => window.removeEventListener('mousedown', close)
  }, [])

  const label = (h: AddressHit) => [h.city_name, h.address].filter(Boolean).join(', ')

  return (
    <div className="address-picker" ref={boxRef}>
      <input
        value={value}
        onChange={e => { onChange(e.target.value); onPick(null); setOpen(true) }}
        onFocus={() => setOpen(true)}
        placeholder={t('Начните вводить: пятигорск гагарина 14')}
        autoComplete="off"
      />
      {open && value.trim().length >= 3 && (
        <div className="address-picker-list">
          {hits.map(h => (
            <button
              key={h.id}
              type="button"
              onClick={() => { onPick(h); onDraw(null); onChange(label(h)); setOpen(false) }}
            >
              {label(h)}
              {h.name ? <small>{h.name}</small> : null}
              {h.project_id ? <small>{t('уже связан с объектом')}</small> : null}
            </button>
          ))}
          {hits.length === 0 && <div className="coverage-empty" style={{ padding: '8px 12px' }}>{t('В базе адресов не найдено.')}</div>}
          <button type="button" className="address-picker-draw" onClick={() => { setOpen(false); setShowDraw(true) }}>
            {t('Нет в базе (стройка): нарисовать здание на карте')}
          </button>
        </div>
      )}
      <div className="address-picker-state">
        {picked && <span><b>{t('✓ Из базы адресов')}</b>{t(': дом на карте покрытия, геоточка подставлена')}</span>}
        {drawn && (
          <span>
            <b>{t('✓ Здание нарисовано')}</b>{t(': точка')} {drawn.lat.toFixed(6)}, {drawn.lng.toFixed(6)}
          </span>
        )}
        {(drawn || !picked) && (
          <button type="button" className="coverage-link" onClick={() => setShowDraw(true)}>
            {drawn ? t('Изменить контур') : t('Нарисовать здание на карте')}
          </button>
        )}
        {drawn && (
          <button type="button" className="coverage-link" onClick={() => onDraw(null)}>{t('Убрать')}</button>
        )}
      </div>
      {showDraw && (
        <CoverageDrawDialog
          initial={drawn}
          onCancel={() => setShowDraw(false)}
          onDone={b => { onDraw(b); onPick(null); setShowDraw(false) }}
        />
      )}
    </div>
  )
}
