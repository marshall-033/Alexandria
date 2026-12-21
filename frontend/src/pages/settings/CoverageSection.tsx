import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import RegionCatalogPicker from '../../components/RegionCatalogPicker'
import { coverageApi, CoverageRegion } from '../../coverageApi'
import { CatalogRegion, RegionCatalogUpdate, RegionImportJob } from '../../types'
import { t } from '../../i18n'

export default function CoverageSection() {
  const [showModal, setShowModal] = useState(false)
  return (
    <section className="card settings-card">
      <h2 className="settings-card-title">{t('Регионы покрытия')}</h2>
      <p className="settings-card-hint">
        {t('Офлайн-карта и адреса нового региона загружаются один раз в фоне и хранятся на вашем сервере.')}
      </p>
      <InstalledRegions reloadKey={showModal} />
      <button type="button" className="btn btn-secondary" onClick={() => setShowModal(true)}>
        {t('Добавить регион')}
      </button>
      <RegionUpdates />
      {showModal && <AddRegionModal onClose={() => setShowModal(false)} />}
    </section>
  )
}

const ACTIVE: RegionImportJob['status'][] = ['pending', 'downloading', 'importing']

function jobProgress(j: RegionImportJob): string {
  if (j.status === 'pending') return t('в очереди')
  if (j.status === 'importing') return t('импорт адресов…')
  const total = j.bytes_total || 0
  return total > 0 ? t('скачивание {v0}%', { v0: Math.floor((j.bytes_downloaded / total) * 100) }) : t('скачивание…')
}

/** Уже загруженные регионы + загрузки, которые идут прямо сейчас. */
function InstalledRegions({ reloadKey }: { reloadKey: unknown }) {
  const [regions, setRegions] = useState<CoverageRegion[] | null>(null)
  const [jobs, setJobs] = useState<RegionImportJob[]>([])

  const load = useCallback(async () => {
    const [r, j] = await Promise.all([
      coverageApi.regions().catch(() => null),
      api.regionCatalog.jobs().catch(() => [] as RegionImportJob[]),
    ])
    if (r) setRegions(r)
    setJobs(j)
    return j.some(x => ACTIVE.includes(x.status))
  }, [])

  useEffect(() => {
    let timer: number | undefined
    let stopped = false
    const tick = async () => {
      const busy = await load()
      if (!stopped && busy) timer = window.setTimeout(tick, 3000)
    }
    void tick()
    return () => { stopped = true; window.clearTimeout(timer) }
  }, [load, reloadKey])

  const active = jobs.filter(j => ACTIVE.includes(j.status))
  const failed = jobs.filter(j => j.status === 'failed' && !regions?.some(r => r.name === j.name))

  if (regions === null) return <p className="settings-card-hint">{t('Загрузка списка регионов…')}</p>

  return (
    <div className="settings-region-list">
      {regions.length === 0 && active.length === 0 && (
        <p className="settings-card-hint" style={{ margin: 0 }}>{t('Регионы ещё не загружены.')}</p>
      )}
      {regions.map(r => (
        <div key={r.id} className="settings-region-row">
          <div>
            <div className="settings-region-name">{r.name}</div>
            <div className="settings-region-meta">
              {r.houses_total.toLocaleString('ru-RU')} {t('домов ·')} {r.cities.length} {t('нас. пунктов ·')}
              {' '}{t('загружен')} {new Date(r.created_at).toLocaleDateString('ru-RU')}
            </div>
          </div>
          <Link to="/projects/coverage" className="btn btn-secondary btn-sm">{t('На карте')}</Link>
        </div>
      ))}
      {active.map(j => (
        <div key={`job-${j.id}`} className="settings-region-row">
          <div>
            <div className="settings-region-name">{j.name}</div>
            <div className="settings-region-meta">{t('Загружается:')} {jobProgress(j)}</div>
          </div>
        </div>
      ))}
      {failed.map(j => (
        <div key={`fail-${j.id}`} className="settings-region-row">
          <div>
            <div className="settings-region-name">{j.name}</div>
            <div className="settings-region-meta settings-region-error">{j.message || t('Ошибка загрузки')}{j.error ? `: ${j.error}` : ''}</div>
          </div>
        </div>
      ))}
    </div>
  )
}

function RegionUpdates() {
  const [updates, setUpdates] = useState<RegionCatalogUpdate[]>([])
  const [busy, setBusy] = useState<Set<number>>(new Set())
  const [done, setDone] = useState<Set<number>>(new Set())
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    api.regionCatalog.updates().then(r => { if (!cancelled) setUpdates(r) }).catch(() => null)
    return () => { cancelled = true }
  }, [])

  if (updates.length === 0) return null

  const apply = async (u: RegionCatalogUpdate) => {
    setError('')
    setBusy(s => new Set(s).add(u.catalog_region_id))
    try {
      await api.regionCatalog.import(u.catalog_region_id)
      setDone(s => new Set(s).add(u.catalog_region_id))
    } catch (e) {
      setError(e instanceof Error ? e.message : t('Не удалось запустить обновление'))
    } finally {
      setBusy(s => { const next = new Set(s); next.delete(u.catalog_region_id); return next })
    }
  }

  return (
    <div className="coverage-region-updates" style={{ marginTop: 12 }}>
      <p className="settings-card-hint" style={{ marginBottom: 6 }}>
        {t('Доступны обновлённые адреса/карта для уже загруженных регионов:')}
      </p>
      {updates.map(u => {
        const isBusy = busy.has(u.catalog_region_id)
        const isDone = done.has(u.catalog_region_id)
        return (
          <div
            key={u.catalog_region_id}
            style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}
          >
            <span>{u.name} (v{u.current_version ?? '—'} → v{u.latest_version})</span>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={isBusy || isDone}
              onClick={() => void apply(u)}
            >
              {isDone ? t('Запущено') : isBusy ? t('Запуск…') : t('Обновить')}
            </button>
          </div>
        )
      })}
      {error && <div className="onboarding-error">{error}</div>}
      {done.size > 0 && (
        <p className="coverage-empty" style={{ marginTop: 0 }}>
          {t('Обновление идёт в фоне, прогресс виден на вкладке «Объекты».')}
        </p>
      )}
    </div>
  )
}

function AddRegionModal({ onClose }: { onClose: () => void }) {
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [started, setStarted] = useState(false)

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
      for (const id of selected) await api.regionCatalog.import(id)
      setStarted(true)
    } catch (e) {
      setError(e instanceof Error ? e.message : t('Не удалось запустить загрузку'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={busy ? undefined : onClose}>
      <div className="modal" onClick={e => e.stopPropagation()} style={{ width: 'min(640px, 100%)' }}>
        <div className="modal-title">{t('Добавить регион покрытия')}</div>
        {started ? (
          <>
            <p className="coverage-empty" style={{ marginTop: 0 }}>
              {t('Загрузка запущена и идёт в фоне. Прогресс виден на вкладке «Объекты».')}
            </p>
            <div className="modal-actions">
              <button className="btn btn-primary" onClick={onClose}>{t('Готово')}</button>
            </div>
          </>
        ) : (
          <>
            <RegionCatalogPicker selected={selected} onToggle={toggle} />
            {error && <div className="onboarding-error">{error}</div>}
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={onClose} disabled={busy}>{t('Отмена')}</button>
              <button className="btn btn-primary" disabled={busy || selected.size === 0} onClick={submit}>
                {busy ? t('Запуск…') : t('Загрузить выбранное ({v0})', { v0: selected.size })}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
