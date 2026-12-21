import { useState } from 'react'
import { api } from '../../api'
import RegionCatalogPicker from '../../components/RegionCatalogPicker'
import { CatalogRegion } from '../../types'
import { t } from '../../i18n'

export default function CoverageStep({ onNext }: { onNext: () => void }) {
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const toggle = (r: CatalogRegion) => {
    setSelected(s => {
      const next = new Set(s)
      if (next.has(r.id)) next.delete(r.id)
      else next.add(r.id)
      return next
    })
  }

  const submit = async () => {
    setBusy(true)
    setError('')
    try {
      await api.onboarding.coverage(Array.from(selected))
      onNext()
    } catch (e) {
      setError(e instanceof Error ? e.message : t('Не удалось запустить загрузку'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <h2 className="onboarding-step-title">{t('Регионы покрытия')}</h2>
      <RegionCatalogPicker
        selected={selected}
        onToggle={toggle}
        hint={t('Карта и адреса каждого региона загрузятся в фоне, пока вы проходите остальные шаги. Можно пропустить и добавить регион позже в Настройках.')}
        source="onboarding"
      />
      {error && <div className="onboarding-error">{error}</div>}
      <div className="onboarding-actions">
        <button className="btn btn-primary" disabled={busy} onClick={submit}>
          {busy ? t('Запуск…') : selected.size ? t('Загрузить выбранное ({v0})', { v0: selected.size }) : t('Пропустить')}
        </button>
      </div>
    </div>
  )
}
