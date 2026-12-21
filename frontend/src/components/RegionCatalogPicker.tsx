import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { CatalogRegion } from '../types'
import { t } from '../i18n'

export default function RegionCatalogPicker({
  selected,
  onToggle,
  hint,
  source = 'auth',
}: {
  selected: Set<number>
  onToggle: (r: CatalogRegion) => void
  hint?: string
  source?: 'auth' | 'onboarding'
}) {
  const [q, setQ] = useState('')
  const [regions, setRegions] = useState<CatalogRegion[] | null>(null)
  const [loadError, setLoadError] = useState('')
  const debounceRef = useRef<number | null>(null)

  const load = async (query: string) => {
    try {
      setLoadError('')
      const data = source === 'onboarding'
        ? await api.onboarding.catalog(query)
        : await api.regionCatalog.available(query)
      setRegions(data)
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : t('Каталог регионов недоступен'))
      setRegions([])
    }
  }

  useEffect(() => { load('') }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const onQueryChange = (val: string) => {
    setQ(val)
    if (debounceRef.current) window.clearTimeout(debounceRef.current)
    debounceRef.current = window.setTimeout(() => load(val), 300)
  }

  return (
    <div>
      {hint && <p className="onboarding-step-hint">{hint}</p>}
      <input
        placeholder={t('Поиск по названию региона…')}
        value={q}
        onChange={e => onQueryChange(e.target.value)}
        style={{ marginBottom: 12 }}
      />
      {loadError && <div className="onboarding-error">{loadError}</div>}
      <div className="onboarding-region-list">
        {regions === null && <div className="onboarding-muted">{t('Загрузка…')}</div>}
        {regions?.length === 0 && !loadError && (
          <div className="onboarding-muted">{t('Каталог регионов пока пуст.')}</div>
        )}
        {regions?.map(r => (
          <label key={r.id} className="onboarding-region-row">
            <input type="checkbox" checked={selected.has(r.id)} onChange={() => onToggle(r)} />
            <span className="onboarding-region-name">
              {r.name}
              {r.admin1 && r.admin1 !== r.name ? ` (${r.admin1})` : ''}
            </span>
          </label>
        ))}
      </div>
    </div>
  )
}
