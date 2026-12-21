import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useAuth } from '../auth'
import {
  AlexandriaProject,
  coverageApi,
  CoverageDocument,
  House,
  HOUSE_KIND,
  HOUSE_STATUS,
  HouseKind,
  HouseStatus,
  HouseUpdate,
} from '../coverageApi'
import ObjectsTabs from '../components/ObjectsTabs'
import { DocThumb, EstimateTab, isImage, money } from '../components/coverageParts'
import { t } from '../i18n'
import '../coverage.css'

const toInt = (v: string): number | null => (v.trim() === '' ? null : Math.max(0, parseInt(v, 10) || 0))

// дата без времени: «2025-05-14» → «14.05.2025», без сдвига часового пояса
const fmtDate = (iso?: string | null) => (iso ? iso.slice(0, 10).split('-').reverse().join('.') : '')
// время с сервера без зоны — это UTC (now() в Postgres)
const fmtDateTime = (iso: string) =>
  new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })

/** Карточка объекта покрытия — отдельная страница, как карточка узла в UserSide. */
export default function CoverageObject() {
  const { regionId: regionParam, houseId: houseParam } = useParams()
  const regionId = Number(regionParam)
  const houseId = Number(houseParam)
  const navigate = useNavigate()
  const { can } = useAuth()
  const canEdit = can('coverage.edit')
  const isManager = can('coverage.delete')
  const [house, setHouse] = useState<House | null>(null)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(false)
  const [form, setForm] = useState<HouseUpdate>({})
  const [saving, setSaving] = useState(false)
  const [addEstimate, setAddEstimate] = useState(false)

  useEffect(() => {
    setHouse(null)
    coverageApi
      .house(houseId)
      .then(setHouse)
      .catch(e => setError(e instanceof Error ? e.message : t('Объект не найден')))
  }, [houseId])

  const mapUrl = `/projects/coverage/${regionId}`
  const startEdit = () => {
    if (!house) return
    setForm({
      name: house.name ?? '',
      kind: house.kind ?? null,
      status: house.status,
      address: house.address,
      floors: house.floors ?? null,
      entrances: house.entrances ?? null,
      flats: house.flats ?? null,
      contact_name: house.contact_name ?? '',
      contact_phone: house.contact_phone ?? '',
      work_date: house.work_date ?? null,
      notes: house.notes ?? '',
    })
    setEditing(true)
  }

  const save = async () => {
    setSaving(true)
    try {
      setHouse(await coverageApi.updateHouse(houseId, { ...form, work_date: form.work_date || null }))
      setEditing(false)
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось сохранить'))
    } finally {
      setSaving(false)
    }
  }

  const remove = async () => {
    if (!house || !confirm(t('Удалить объект «{v0}» вместе с файлами и сметой?', { v0: house.name || house.address }))) return
    try {
      await coverageApi.deleteHouse(houseId)
      navigate(mapUrl)
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось удалить'))
    }
  }

  if (error) {
    return (
      <div>
        <ObjectsTabs />
        <Link to={mapUrl} className="coverage-back">{t('← Вернуться к карте')}</Link>
        <div className="empty">{error}</div>
      </div>
    )
  }
  if (!house) return <div><ObjectsTabs /><div className="coverage-empty">{t('Загрузка…')}</div></div>

  const title = house.name ? `${house.address} (${house.name})` : house.address
  const place = house.locality || house.city_name
  const set = (patch: HouseUpdate) => setForm(f => ({ ...f, ...patch }))
  const hasEstimate = house.estimate_items.length > 0

  return (
    <div className="coverage-object">
      <ObjectsTabs />
      <div className="coverage-crumbs">
        <Link to="/projects/coverage">{t('Покрытие')}</Link> / <Link to={mapUrl}>{house.region_name}</Link>
        {place ? <> / {place}</> : null}
      </div>
      <h1 className="page-title coverage-object-title">{place ? `${place}, ${title}` : title}</h1>
      <Link to={`${mapUrl}?house=${house.id}`} className="coverage-back-link">{t('← Вернуться к карте')}</Link>

      <table className="coverage-props">
        <tbody>
          <Row label={t('Название')} show={editing || !!house.name}>
            {editing ? <input value={form.name || ''} onChange={e => set({ name: e.target.value })} placeholder={t('ТЦ «Галерея», дом Иванова')} /> : house.name || '—'}
          </Row>
          <Row label={t('Тип здания')} show={editing || !!house.kind}>
            {editing ? (
              <select value={form.kind || ''} onChange={e => set({ kind: (e.target.value || null) as HouseKind | null })}>
                <option value="">{t('не указан')}</option>
                {(Object.keys(HOUSE_KIND) as HouseKind[]).map(k => <option key={k} value={k}>{HOUSE_KIND[k].label}</option>)}
              </select>
            ) : house.kind ? (
              <span className={`coverage-kind-tag${house.kind === 'commercial' ? ' is-commercial' : ''}`}>{HOUSE_KIND[house.kind].label}</span>
            ) : (
              t('не указан')
            )}
          </Row>
          <Row label={t('Статус')}>
            {editing ? (
              <select value={form.status} onChange={e => set({ status: e.target.value as HouseStatus })}>
                {(Object.keys(HOUSE_STATUS) as HouseStatus[]).map(s => <option key={s} value={s}>{HOUSE_STATUS[s].label}</option>)}
              </select>
            ) : (
              <span className="coverage-status-tag" style={{ background: HOUSE_STATUS[house.status].color }}>
                {HOUSE_STATUS[house.status].label}
              </span>
            )}
          </Row>
          <Row label={t('Адрес')}>
            {editing ? (
              <input value={form.address || ''} onChange={e => set({ address: e.target.value })} />
            ) : (
              <Link to={`${mapUrl}?house=${house.id}`}>{place ? `${place}, ${house.address}` : house.address}</Link>
            )}
          </Row>
          <Row label={t('Координаты')}>
            <span className="coverage-coords">{house.lat.toFixed(6)}, {house.lng.toFixed(6)}</span>
            {canEdit && (
              <Link to={`${mapUrl}?edit=${house.id}`} className="coverage-inline-action">{t('✎ изменить покрытие')}</Link>
            )}
          </Row>
          <Row label={t('Этажей / подъездов / квартир')} show={editing || [house.floors, house.entrances, house.flats].some(v => v != null)}>
            {editing ? (
              <div className="coverage-props-inline">
                <input inputMode="numeric" value={form.floors ?? ''} onChange={e => set({ floors: toInt(e.target.value) })} placeholder={t('этажей')} />
                <input inputMode="numeric" value={form.entrances ?? ''} onChange={e => set({ entrances: toInt(e.target.value) })} placeholder={t('подъездов')} />
                <input inputMode="numeric" value={form.flats ?? ''} onChange={e => set({ flats: toInt(e.target.value) })} placeholder={t('квартир')} />
              </div>
            ) : (
              [house.floors, house.entrances, house.flats].map(v => v ?? '—').join(' / ')
            )}
          </Row>
          <Row label={t('Контакт')} show={editing || !!house.contact_name}>
            {editing ? <input value={form.contact_name || ''} onChange={e => set({ contact_name: e.target.value })} placeholder={t('владелец, УК, арендатор')} /> : house.contact_name || '—'}
          </Row>
          <Row label={t('Телефон')} show={editing || !!house.contact_phone}>
            {editing ? (
              <input type="tel" value={form.contact_phone || ''} onChange={e => set({ contact_phone: e.target.value })} />
            ) : house.contact_phone ? (
              <a href={`tel:${house.contact_phone}`}>{house.contact_phone}</a>
            ) : (
              '—'
            )}
          </Row>
          <Row label={t('Дата выполнения работ')} show={editing || !!house.work_date}>
            {editing ? <input type="date" value={form.work_date || ''} onChange={e => set({ work_date: e.target.value || null })} /> : fmtDate(house.work_date) || '—'}
          </Row>
          <Row label={t('Объект в Александрии')} show={!!house.project_id}>
            <Link to={`/projects/${house.project_id}`}>{house.project_name || `№${house.project_id}`}</Link>
            {house.project_discipline && (
              <span className="coverage-discipline-tag">
                {house.project_discipline === 'network' ? t('Сетевая инфраструктура') : t('Электромонтаж')}
              </span>
            )}
          </Row>
          <Row label={t('Заметки')} show={editing || !!house.notes}>
            {editing ? (
              <textarea rows={5} value={form.notes || ''} onChange={e => set({ notes: e.target.value })} />
            ) : (
              <div className="coverage-notes">{house.notes || '—'}</div>
            )}
          </Row>
        </tbody>
      </table>
      {editing && (
        <>
          <div className="coverage-object-editbar">
            <button className="btn btn-secondary" onClick={() => setEditing(false)} disabled={saving}>{t('Отмена')}</button>
            <button className="btn btn-primary" onClick={save} disabled={saving}>{saving ? t('Сохраняю…') : t('Сохранить')}</button>
          </div>
          {/* Необязательные разделы: появляются в карточке, только когда в них что-то есть */}
          <div className="coverage-object-add">
            <span>{t('Добавить в карточку:')}</span>
            {!hasEstimate && !addEstimate && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setAddEstimate(true)}>{t('+ Смета')}</button>
            )}
          </div>
        </>
      )}

      {(hasEstimate || addEstimate) && (
        <>
          <h2 className="coverage-section-title">{t('Смета')}{house.estimate_total ? ` · ${money(house.estimate_total)}` : ''}</h2>
          <div className="coverage-section">
            <EstimateTab
              key={`${house.updated_at}-${addEstimate}`}
              house={house}
              canEdit={canEdit}
              startWithRow={addEstimate}
              onChange={h => { setHouse(h); setAddEstimate(false) }}
            />
          </div>
        </>
      )}

      <h2 className="coverage-section-title">{t('Файлы')}</h2>
      <FilesPanel house={house} canEdit={canEdit} onChange={setHouse} />

      <ul className="coverage-actions">
        {canEdit && !editing && <li><button type="button" onClick={startEdit}>{t('✎ Редактировать')}</button></li>}
        {canEdit && <li><Link to={`${mapUrl}?edit=${house.id}`}>{t('⬡ Изменить покрытие')}</Link></li>}
        <li><Link to={`${mapUrl}?house=${house.id}`}>{t('⌖ Показать на карте')}</Link></li>
        {isManager && <li><button type="button" className="is-danger" onClick={remove}>{t('✕ Удалить объект')}</button></li>}
      </ul>
    </div>
  )
}

function Row({ label, show = true, children }: { label: string; show?: boolean; children: React.ReactNode }) {
  if (!show) return null
  return (
    <tr>
      <th>{label}:</th>
      <td>{children}</td>
    </tr>
  )
}

function FilesPanel({ house, canEdit, onChange }: { house: House; canEdit: boolean; onChange: (h: House) => void }) {
  const fileRef = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [showAttach, setShowAttach] = useState(false)

  const upload = async (files: FileList | null) => {
    if (!files?.length) return
    setBusy(true)
    try {
      for (const f of Array.from(files)) {
        await coverageApi.uploadDocument(house.id, f, f.name, f.type.startsWith('image/') ? 'photo' : 'other')
      }
      onChange(await coverageApi.house(house.id))
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось загрузить'))
    } finally {
      setBusy(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  const remove = async (d: CoverageDocument) => {
    if (!confirm(t('Удалить файл «{v0}»?', { v0: d.title }))) return
    await coverageApi.deleteDocument(d.id)
    onChange(await coverageApi.house(house.id))
  }

  const open = (d: CoverageDocument, download = false) => coverageApi.openDocument(d, download).catch(e => alert(e.message))

  return (
    <div className="coverage-files">
      {house.documents.length === 0 && <div className="coverage-empty">{t('Файлов пока нет.')}</div>}
      {house.documents.map(d => (
        <div key={d.id} className="coverage-file-row">
          <button type="button" className="coverage-file-thumb" onClick={() => open(d)}><DocThumb doc={d} /></button>
          <button type="button" className="coverage-file-name" onClick={() => open(d)}>{d.original_name || d.title}</button>
          <span className="coverage-file-meta">{fmtDateTime(d.created_at)}</span>
          <span className="coverage-file-meta">{d.uploader_name || ''}</span>
          <span className="coverage-file-actions">
            <button type="button" title={isImage(d) ? t('Открыть фото') : t('Открыть')} onClick={() => open(d)}>
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" /></svg>
            </button>
            <button type="button" title={t('Скачать')} onClick={() => open(d, true)}>
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden><path d="M12 4v11M7 10l5 5 5-5M5 20h14" /></svg>
            </button>
            {canEdit && (
              <button type="button" title={t('Удалить')} className="is-danger" onClick={() => remove(d)}>
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden><path d="M6 6l12 12M18 6L6 18" /></svg>
              </button>
            )}
          </span>
        </div>
      ))}
      {canEdit && (
        <div className="coverage-attach-row">
          <input ref={fileRef} type="file" multiple hidden onChange={e => upload(e.target.files)} />
          <button type="button" className="coverage-attach" disabled={busy} onClick={() => fileRef.current?.click()}>
            {busy ? t('Загружаю…') : t('+ Прикрепить файл')}
          </button>
          <button type="button" className="coverage-attach" onClick={() => setShowAttach(true)}>
            {t('+ Сметы и схемы из Александрии')}
          </button>
        </div>
      )}
      {showAttach && (
        <AttachModal house={house} onClose={() => setShowAttach(false)} onDone={h => { setShowAttach(false); onChange(h) }} />
      )}
    </div>
  )
}

const DOC_TYPE_LABEL: Record<string, string> = {
  estimate: t('Смета'),
  proposal: 'КП',
  contract: t('Договор'),
  act: t('Акт'),
  invoice: t('Счёт'),
  panel_scheme: t('Схема щита'),
  panel_scheme_weak: t('Схема слаботочки'),
  junction_scheme: t('Расключение коробок'),
  cable_journal: t('Кабельный журнал'),
}

/** Выбор документов, которые сделала сама Александрия (сметы, схемы), из основного списка объектов. */
function AttachModal({ house, onClose, onDone }: { house: House; onClose: () => void; onDone: (h: House) => void }) {
  const [q, setQ] = useState('')
  const [projects, setProjects] = useState<AlexandriaProject[] | null>(null)
  const [openId, setOpenId] = useState<number | null>(house.project_id ?? null)
  const [picked, setPicked] = useState<Set<number>>(new Set())
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const tt = setTimeout(() => {
      coverageApi.alexandriaProjects(q).then(setProjects).catch(() => setProjects([]))
    }, 250)
    return () => clearTimeout(tt)
  }, [q])

  const openProject = (p: AlexandriaProject) => {
    setOpenId(p.id)
    setPicked(new Set(p.documents.map(d => d.id)))
  }

  const attach = async () => {
    if (!openId) return
    setBusy(true)
    try {
      onDone(await coverageApi.attach(house.id, { document_ids: [...picked], project_id: openId }))
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось прикрепить'))
    } finally {
      setBusy(false)
    }
  }

  const current = projects?.find(p => p.id === openId)

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal coverage-attach-modal" onClick={e => e.stopPropagation()}>
        <div className="modal-title">{t('Документы из Александрии')}</div>
        <input autoFocus type="search" placeholder={t('Поиск объекта: название или адрес')} value={q} onChange={e => setQ(e.target.value)} />
        <div className="coverage-attach-list">
          {projects === null && <div className="coverage-empty">{t('Загрузка…')}</div>}
          {projects?.length === 0 && <div className="coverage-empty">{t('Объекты не найдены.')}</div>}
          {projects?.map(p => (
            <div key={p.id} className={`coverage-attach-project${p.id === openId ? ' is-open' : ''}`}>
              <button type="button" onClick={() => openProject(p)}>
                <b>{p.name}</b>
                <span>{[p.address, p.client_name].filter(Boolean).join(' · ')}</span>
                <span>{p.documents.length ? t('документов: {v0}', { v0: p.documents.length }) : t('документов нет')}</span>
              </button>
              {p.id === openId && (
                <div className="coverage-attach-docs">
                  {p.documents.length === 0 && <div className="coverage-empty">{t('Документы ещё не сформированы. Объект просто свяжется с домом.')}</div>}
                  {p.documents.map(d => (
                    <label key={d.id}>
                      <input
                        type="checkbox"
                        checked={picked.has(d.id)}
                        onChange={e => {
                          const next = new Set(picked)
                          if (e.target.checked) next.add(d.id)
                          else next.delete(d.id)
                          setPicked(next)
                        }}
                      />
                      <span className="coverage-doc-kind">{DOC_TYPE_LABEL[d.type] || d.type}</span>
                      {d.title}
                    </label>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
        <div className="modal-actions">
          <button className="btn btn-secondary" onClick={onClose}>{t('Отмена')}</button>
          <button className="btn btn-primary" disabled={!current || busy} onClick={attach}>
            {busy ? t('Прикрепляю…') : picked.size ? t('Прикрепить ({v0})', { v0: picked.size }) : t('Связать с объектом')}
          </button>
        </div>
      </div>
    </div>
  )
}
