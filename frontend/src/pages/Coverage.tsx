import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth'
import { api } from '../api'
import { coverageApi, CoverageRegion, HOUSE_STATUS, HouseStatus } from '../coverageApi'
import { RegionImportJob } from '../types'
import '../coverage.css'
import ObjectsTabs from '../components/ObjectsTabs'
import { t } from '../i18n'

const STATUS_ORDER: HouseStatus[] = ['connected', 'in_work', 'potential']

const JOB_STATUS_LABEL: Record<string, string> = {
  pending: t('В очереди'),
  downloading: t('Скачивание'),
  importing: t('Импорт'),
}

export default function Coverage() {
  const { can } = useAuth()
  const isManager = can('coverage.regions')
  const [regions, setRegions] = useState<CoverageRegion[] | null>(null)
  const [error, setError] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [jobs, setJobs] = useState<RegionImportJob[]>([])

  const load = useCallback(async () => {
    try {
      setRegions(await coverageApi.regions())
    } catch (e) {
      setError(e instanceof Error ? e.message : t('Не удалось загрузить регионы'))
    }
  }, [])
  useEffect(() => { load() }, [load])

  const loadJobs = useCallback(async () => {
    if (!isManager) return
    try {
      const data = await api.regionCatalog.jobs()
      setJobs(data)
      if (data.some(j => j.status === 'done')) load()
    } catch {
      /* самообслуживание регионов недоступно — молча не показываем прогресс */
    }
  }, [isManager, load])

  useEffect(() => {
    if (!regions || regions.length !== 0) return
    loadJobs()
    const id = window.setInterval(loadJobs, 3000)
    return () => window.clearInterval(id)
  }, [regions, loadJobs])

  const activeJobs = jobs.filter(j => j.status === 'pending' || j.status === 'downloading' || j.status === 'importing')

  const remove = async (r: CoverageRegion) => {
    if (!confirm(t('Удалить «{v0}» вместе с картой, домами ({v1}) и их документами?', { v0: r.name, v1: r.houses_total }))) return
    try {
      await coverageApi.deleteRegion(r.id)
      load()
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось удалить'))
    }
  }

  return (
    <div>
      <div className="card-header" style={{ marginBottom: 24 }}>
        <h1 className="page-title" style={{ margin: 0 }}>{t('Объекты')}</h1>
        {isManager && (
          <button className="btn btn-secondary" onClick={() => setShowModal(true)}>{t('+ Регион')}</button>
        )}
      </div>
      <ObjectsTabs />

      {error && <div className="empty">{error}</div>}

      {regions && regions.length === 0 && (
        <div className="empty empty-state">
          <img src="/alexandria-logo.png" alt="" className="empty-state-logo" />
          {activeJobs.length > 0 ? (
            <>
              <div className="empty-state-title">{t('Загружаем карту…')}</div>
              <div className="onboarding-job-list" style={{ textAlign: 'left', maxWidth: 420, margin: '12px auto 0' }}>
                {activeJobs.map(j => {
                  const pct = j.bytes_total ? Math.round((j.bytes_downloaded / j.bytes_total) * 100) : null
                  return (
                    <div key={j.id} className="android-update-progress" style={{ marginBottom: 8 }}>
                      <div className="android-update-progress-bar" style={{ width: `${pct ?? 8}%` }} />
                      <span>
                        {j.name} — {JOB_STATUS_LABEL[j.status] || j.status}
                        {pct != null ? ` (${pct}%)` : ''}
                      </span>
                    </div>
                  )
                })}
              </div>
            </>
          ) : (
            <>
              <div className="empty-state-title">{t('Карт пока нет')}</div>
              <div>{t('Офлайн-карта региона загружается один раз и хранится на вашем сервере.')}</div>
            </>
          )}
        </div>
      )}

      {regions?.map(r => (
        <section key={r.id} className="card coverage-region">
          <div className="coverage-region-head">
            <div>
              <Link to={`/projects/coverage/${r.id}`} className="coverage-region-name">{r.name}</Link>
              <div className="coverage-city-stats">
                <span className="coverage-stat-muted">{t('Домов:')} {r.houses_total.toLocaleString('ru-RU')}</span>
                {STATUS_ORDER.map(s => (
                  <span key={s} className="coverage-stat">
                    <i style={{ background: HOUSE_STATUS[s].color }} />
                    {HOUSE_STATUS[s].label}: {r.status_counts[s] || 0}
                  </span>
                ))}
              </div>
            </div>
            {isManager && (
              <button type="button" className="row-delete" title={t('Удалить регион')} onClick={() => remove(r)}>✕</button>
            )}
          </div>
          <div className="coverage-city-list">
            {r.cities.map(c => (
              <Link
                key={c.id}
                to={`/projects/coverage/${r.id}?city=${c.id}`}
                className={`coverage-city-chip${c.place === 'city' ? ' is-city' : ''}`}
              >
                {c.name}
              </Link>
            ))}
          </div>
        </section>
      ))}

      {showModal && <AddRegionModal onClose={() => setShowModal(false)} onDone={() => { setShowModal(false); load() }} />}
    </div>
  )
}

function AddRegionModal({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [name, setName] = useState('')
  const [files, setFiles] = useState<Record<string, File | null>>({})
  const [busy, setBusy] = useState(false)

  const pick = (key: string) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setFiles(f => ({ ...f, [key]: e.target.files?.[0] || null }))

  const submit = async () => {
    if (!name.trim() || !files.tiles) return
    const fd = new FormData()
    fd.append('name', name.trim())
    for (const [k, f] of Object.entries(files)) if (f) fd.append(k, f)
    setBusy(true)
    try {
      await coverageApi.uploadRegion(fd)
      onDone()
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось добавить регион'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={busy ? undefined : onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <div className="modal-title">{t('Новый регион')}</div>
        <p className="coverage-empty" style={{ marginTop: 0 }}>
          {t('Пакет готовит скрипт')} <code>scripts/coverage/prepare_region.py</code>{t('. Большой регион (край целиком) быстрее импортировать на сервере командой')} <code>python -m app.services.coverage_import</code>.
        </p>
        <div className="form-group">
          <label>{t('Название')}</label>
          <input value={name} onChange={e => setName(e.target.value)} placeholder={t('Ставропольский край')} />
        </div>
        <div className="form-group">
          <label>{t('Карта (tiles.pmtiles)')}</label>
          <input type="file" accept=".pmtiles" onChange={pick('tiles')} />
        </div>
        <div className="form-group">
          <label>{t('Дома (houses.ndjson), необязательно')}</label>
          <input type="file" accept=".ndjson,.geojson,.json" onChange={pick('houses')} />
        </div>
        <div className="form-row">
          <div className="form-group">
            <label>{t('Города (cities.json)')}</label>
            <input type="file" accept=".json" onChange={pick('cities')} />
          </div>
          <div className="form-group">
            <label>{t('Параметры (region.json)')}</label>
            <input type="file" accept=".json" onChange={pick('region_json')} />
          </div>
        </div>
        <div className="modal-actions">
          <button className="btn btn-secondary" onClick={onClose} disabled={busy}>{t('Отмена')}</button>
          <button className="btn btn-primary" onClick={submit} disabled={busy || !name.trim() || !files.tiles}>
            {busy ? t('Загружаю…') : t('Добавить')}
          </button>
        </div>
      </div>
    </div>
  )
}
