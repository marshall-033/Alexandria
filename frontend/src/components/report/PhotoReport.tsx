import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, type ReportData, type ReportPhoto, type ReportState, type ReportTarget } from '../../api'
import { useSyncReload } from '../../realtime'
import { isNativeApp } from '../../config'
import AuthImage from '../AuthImage'
import { t } from '../../i18n'

const PlanEditor = lazy(() => import('../plan/PlanEditor'))
const InAppPdfViewer = lazy(() => import('../InAppPdfViewer'))

const STATE_LABEL: Record<ReportState, string> = {
  none: t('Нет фото'),
  pending: t('Ждёт проверки'),
  fixed: t('Исправлено, ждёт проверки'),
  ok: t('Принято'),
  rework: t('На доработке'),
}
// порядок в общем списке: сначала то, что требует действий
const STATE_ORDER: ReportState[] = ['rework', 'none', 'fixed', 'pending', 'ok']
const SYNC_ENTITIES = ['projects']
const MAX_SIDE = 2560

interface Props {
  projectId: number
  projectName: string
  status: string
  /** менеджер/директор: проверяет и возвращает; иначе — монтажник */
  canReview: boolean
  userId: number | null
  discipline?: string
  /** статус объекта мог измениться (сдан / возвращён) */
  onProjectChanged: () => void
}

/** Ужать фото с телефона перед отправкой: 12 Мп → 2560 px, в разы меньше трафика. Поворот EXIF учитывается. */
async function shrink(file: File): Promise<Blob> {
  if (!/^image\/(jpeg|png|webp)$/.test(file.type) || file.size < 900_000) return file
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' })
    const k = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(bmp.width * k)
    canvas.height = Math.round(bmp.height * k)
    canvas.getContext('2d')!.drawImage(bmp, 0, 0, canvas.width, canvas.height)
    bmp.close()
    const blob = await new Promise<Blob | null>(res => canvas.toBlob(res, 'image/jpeg', 0.86))
    return blob && blob.size < file.size ? blob : file
  } catch {
    return file
  }
}

const fmtDate = (iso: string | null) => {
  if (!iso) return ''
  const d = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`)
  return d.toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export default function PhotoReport({ projectId, projectName, status, canReview, userId, discipline, onProjectChanged }: Props) {
  const [data, setData] = useState<ReportData | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [selKey, setSelKey] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [viewer, setViewer] = useState<ReportPhoto | null>(null)
  const [pdf, setPdf] = useState<Blob | null>(null)
  const native = isNativeApp()
  const panelRef = useRef<HTMLDivElement>(null)

  const load = useCallback(async () => {
    try {
      setData(await api.report.get(projectId))
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : t('Не удалось загрузить фотоотчёт'))
    }
  }, [projectId])
  useEffect(() => { void load() }, [load])
  useSyncReload(load, SYNC_ENTITIES)

  const targets = data?.targets ?? []
  const byKey = useMemo(() => new Map(targets.map(tt => [tt.key, tt])), [targets])
  const states = useMemo(() => {
    const m: Record<string, ReportState> = {}
    for (const tt of targets) if (tt.point_id) m[tt.point_id] = tt.state
    return m
  }, [targets])
  const hasPlanPoints = targets.some(tt => tt.point_id)
  const sel = selKey ? byKey.get(selKey) ?? null : null

  const closed = status === 'completed' || status === 'archived'
  const inReview = status === 'review'
  const canUpload = canReview ? !closed : !closed && !inReview

  const select = useCallback((key: string | null) => {
    setSelKey(key)
    if (key && window.innerWidth < 900) {
      window.setTimeout(() => {
        const el = panelRef.current?.querySelector('.plan-panel') ?? panelRef.current
        el?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }, 50)
    }
  }, [])

  const run = async (tag: string, fn: () => Promise<unknown>) => {
    setBusy(tag)
    try {
      await fn()
      await load()
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Ошибка'))
    } finally {
      setBusy(null)
    }
  }

  if (error) {
    return (
      <div className="empty">
        {error} <button type="button" className="btn btn-secondary btn-sm" onClick={() => void load()}>{t('Повторить')}</button>
      </div>
    )
  }
  if (!data) return <div className="empty" style={{ border: 'none' }}>{t('Загрузка фотоотчёта…')}</div>

  const c = data.counts
  const done = c.total - c.none - c.rework
  const reworkCount = c.rework
  const toReview = c.pending + c.fixed

  const submit = () => {
    if (!confirm(t('Сдать монтаж на проверку? Менеджер получит сообщение, фото до его решения менять нельзя.'))) return
    void run('submit', async () => {
      await api.projects.submitReview(projectId)
      onProjectChanged()
    })
  }

  const makePdf = () => run('pdf', async () => {
    const doc = await api.projects.previewDoc(projectId, 'photo_report')
    if (native) {
      setPdf(doc.blob)
    } else {
      const a = document.createElement('a')
      a.href = doc.blobUrl
      a.download = t('Фотоотчёт — {v0}.pdf', { v0: projectName })
      a.click()
    }
  })

  const panel = sel
    ? <TargetPanel key={sel.key} t={sel} projectId={projectId} canReview={canReview} canUpload={canUpload}
        closed={closed} inReview={inReview} userId={userId} busy={busy} run={run}
        onBack={() => select(null)} onOpen={setViewer} />
    : <TargetList projectId={projectId} targets={targets} orphans={data.orphans} onSelect={select} onOpen={setViewer} />

  return (
    <div className="rep">
      <div className="rep-head">
        <div className="rep-progress">
          <div className="rep-progress-text">
            <b>{t('Фото есть у')} {done} {t('из')} {c.total}</b>
            <span className="rep-chips">
              {c.ok > 0 && <span className="rep-chip rep-chip-ok">{t('принято')} {c.ok}</span>}
              {toReview > 0 && <span className="rep-chip rep-chip-pending">{t('ждёт проверки')} {toReview}</span>}
              {reworkCount > 0 && <span className="rep-chip rep-chip-rework">{t('на доработке')} {reworkCount}</span>}
              {c.none > 0 && <span className="rep-chip rep-chip-none">{t('без фото')} {c.none}</span>}
            </span>
          </div>
          <div className="rep-bar" aria-hidden>
            <span className="rep-bar-ok" style={{ width: `${(c.ok / Math.max(1, c.total)) * 100}%` }} />
            <span className="rep-bar-pending" style={{ width: `${(toReview / Math.max(1, c.total)) * 100}%` }} />
            <span className="rep-bar-rework" style={{ width: `${(reworkCount / Math.max(1, c.total)) * 100}%` }} />
          </div>
        </div>
        <div className="rep-actions">
          {!canReview && !closed && !inReview && (
            <button type="button" className="btn btn-primary" disabled={!data.can_submit || busy === 'submit'} onClick={submit}
              title={data.can_submit ? '' : t('Сначала добавьте фото к каждой точке и щиту')}>
              {busy === 'submit' ? '…' : t('Сдать на проверку')}
            </button>
          )}
          {!canReview && inReview && <span className="status-badge status-review">{t('На проверке у менеджера')}</span>}
          {canReview && !closed && toReview > 0 && (
            <button type="button" className="btn btn-secondary" disabled={!!busy}
              onClick={() => { if (confirm(t('Принять {v0} точ. с фото, которые ещё не проверены?', { v0: toReview }))) void run('accept', () => api.report.acceptAll(projectId)) }}>
              {t('Принять всё непроверенное (')}{toReview})
            </button>
          )}
          {canReview && !closed && reworkCount > 0 && (
            <button type="button" className="btn btn-danger" disabled={!!busy}
              onClick={() => {
                if (confirm(t('Вернуть монтаж на доработку? Объект перейдёт в «В работе», бригада получит список из {v0} точ. с замечаниями.', { v0: reworkCount }))) {
                  void run('return', async () => {
                    const r = await api.report.returnRework(projectId)
                    onProjectChanged()
                    if (!r.notified) alert(t('В составе бригады никого нет — сообщение никому не ушло. Добавьте монтажника в «Состав бригады».'))
                  })
                }
              }}>
              {t('Вернуть на доработку (')}{reworkCount})
            </button>
          )}
          <button type="button" className="btn btn-secondary" disabled={busy === 'pdf'} onClick={makePdf}>
            {busy === 'pdf' ? t('Формирую…') : t('PDF отчёта')}
          </button>
        </div>
      </div>

      {hasPlanPoints ? (
        <Suspense fallback={<div className="empty" style={{ border: 'none' }}>{t('Загрузка плана…')}</div>}>
          <div ref={panelRef} className="rep-plan">
            <PlanEditor projectId={projectId} canEdit={false} discipline={discipline}
              report={{
                states,
                selected: sel?.point_id ?? null,
                onSelect: id => { if (id) select(`pt:${id}`); else if (sel?.point_id) setSelKey(null) },
                panel,
              }} />
          </div>
        </Suspense>
      ) : (
        <div className="rep-noplan" ref={panelRef}>
          <p className="rep-hint">{t('На плане нет точек — отчёт только по щиту. Нарисуйте план во вкладке «План», чтобы снимать каждую точку.')}</p>
          <div className="plan-panel">{panel}</div>
        </div>
      )}

      <p className="rep-legend">
        <span><i className="rep-dot rep-dot-none" /> {t('нет фото')}</span>
        <span><i className="rep-dot rep-dot-pending" /> {t('ждёт проверки')}</span>
        <span><i className="rep-dot rep-dot-ok" /> {t('принято')}</span>
        <span><i className="rep-dot rep-dot-rework" /> {t('на доработке')}</span>
      </p>

      {viewer && (
        <div className="rep-viewer" role="dialog" aria-label={t('Фото')} onClick={() => setViewer(null)}>
          <AuthImage src={`/api/files/photos/${projectId}/${viewer.filename}`} alt={viewer.caption || ''} />
          <div className="rep-viewer-cap">
            {viewer.caption && <b>{viewer.caption}</b>}
            <span>{[viewer.uploaded_by_name, fmtDate(viewer.uploaded_at)].filter(Boolean).join(' · ')}</span>
          </div>
          <button type="button" className="rep-viewer-close" aria-label={t('Закрыть')}>×</button>
        </div>
      )}
      {pdf && (
        <div className="rep-viewer rep-viewer-pdf" role="dialog" aria-label={t('PDF фотоотчёта')}>
          <button type="button" className="rep-viewer-close" aria-label={t('Закрыть')} onClick={() => setPdf(null)}>×</button>
          <Suspense fallback={<div className="empty" style={{ border: 'none' }}>{t('Загрузка просмотрщика…')}</div>}>
            <InAppPdfViewer blob={pdf} />
          </Suspense>
        </div>
      )}
    </div>
  )
}

function TargetList({ projectId, targets, orphans, onSelect, onOpen }: {
  projectId: number
  targets: ReportTarget[]
  orphans: ReportPhoto[]
  onSelect: (key: string) => void
  onOpen: (p: ReportPhoto) => void
}) {
  const sorted = [...targets].sort((a, b) => STATE_ORDER.indexOf(a.state) - STATE_ORDER.indexOf(b.state))
  return (
    <div className="plan-panel-body">
      <h3>{t('Точки отчёта')}</h3>
      <p className="plan-panel-hint">{t('Нажмите точку на плане или в списке, чтобы добавить фото. Щит снимается отдельно.')}</p>
      <div className="rep-list">
        {sorted.map(tt => (
          <button key={tt.key} type="button" className="rep-row" onClick={() => onSelect(tt.key)}>
            <i className={`rep-dot rep-dot-${tt.state === 'fixed' ? 'pending' : tt.state}`} />
            <span className="rep-row-main">
              <b>{tt.label}</b>
              <small>{[tt.floor_name, tt.room, tt.line].filter(Boolean).join(' · ') || (tt.kind === 'panel' ? t('щит') : '')}</small>
            </span>
            <span className="rep-row-count">{tt.photos.length ? t('{v0} фото', { v0: tt.photos.length }) : ''}</span>
          </button>
        ))}
      </div>
      {orphans.length > 0 && (
        <>
          <h3>{t('Фото удалённых с плана точек')}</h3>
          <div className="rep-grid">
            {orphans.map(p => (
              <button key={p.id} type="button" className="rep-thumb" onClick={() => onOpen(p)}>
                <AuthImage src={`/api/files/photos/${projectId}/${p.filename}`} alt={p.caption || ''} />
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  )
}

function TargetPanel({ t: tt, projectId, canReview, canUpload, closed, inReview, userId, busy, run, onBack, onOpen }: {
  t: ReportTarget
  projectId: number
  canReview: boolean
  canUpload: boolean
  closed: boolean
  inReview: boolean
  userId: number | null
  busy: string | null
  run: (tag: string, fn: () => Promise<unknown>) => Promise<void>
  onBack: () => void
  onOpen: (p: ReportPhoto) => void
}) {
  const [caption, setCaption] = useState('')
  const [note, setNote] = useState(tt.mark?.status === 'rework' ? tt.mark.note ?? '' : '')
  const [askNote, setAskNote] = useState(false)
  const [progress, setProgress] = useState<string | null>(null)
  const camRef = useRef<HTMLInputElement>(null)
  const galRef = useRef<HTMLInputElement>(null)

  const upload = async (files: FileList | null) => {
    if (!files?.length) return
    const list = Array.from(files)
    await run('upload', async () => {
      for (let i = 0; i < list.length; i++) {
        setProgress(list.length > 1 ? t('Загрузка {v0} из {v1}…', { v0: i + 1, v1: list.length }) : t('Загрузка…'))
        await api.report.upload(projectId, tt.key, await shrink(list[i]), caption.trim())
      }
      setCaption('')
    })
    setProgress(null)
    if (camRef.current) camRef.current.value = ''
    if (galRef.current) galRef.current.value = ''
  }

  const canEditPhoto = (p: ReportPhoto) => canReview || (p.uploaded_by === userId && !closed && !inReview)
  const where = [tt.floor_name, tt.room, tt.line].filter(Boolean).join(' · ')

  return (
    <div className="plan-panel-body rep-panel">
      <button type="button" className="rep-back" onClick={onBack}>{t('← Все точки')}</button>
      <div>
        <h3>{tt.label}</h3>
        {where && <div className="rep-where">{where}</div>}
      </div>
      <span className={`rep-state rep-state-${tt.state}`}>{STATE_LABEL[tt.state]}</span>

      {tt.mark?.status === 'rework' && tt.mark.note && (
        <div className="rep-note">
          <b>{t('Замечание')}{tt.mark.by ? ` · ${tt.mark.by}` : ''}</b>
          <span>{tt.mark.note}</span>
        </div>
      )}

      {tt.photos.length > 0 ? (
        <div className="rep-grid">
          {tt.photos.map(p => (
            <figure key={p.id} className="rep-photo">
              <button type="button" className="rep-thumb" onClick={() => onOpen(p)} aria-label={t('Открыть фото')}>
                <AuthImage src={`/api/files/photos/${projectId}/${p.filename}`} alt={p.caption || ''} />
              </button>
              <figcaption>
                {p.caption && <span className="rep-cap">{p.caption}</span>}
                <small>{[p.uploaded_by_name, fmtDate(p.uploaded_at)].filter(Boolean).join(' · ')}</small>
                {canEditPhoto(p) && (
                  <span className="rep-photo-actions">
                    <button type="button" onClick={() => {
                      const next = prompt(t('Комментарий к фото'), p.caption ?? '')
                      if (next !== null) void run('cap', () => api.report.caption(projectId, p.id, next))
                    }}>{t('Комментарий')}</button>
                    <button type="button" onClick={() => {
                      if (confirm(t('Удалить фото?'))) void run('del', () => api.report.deletePhoto(projectId, p.id))
                    }}>{t('Удалить')}</button>
                  </span>
                )}
              </figcaption>
            </figure>
          ))}
        </div>
      ) : (
        <p className="plan-panel-hint">{t('Фото ещё нет')}{canUpload ? t(' — нужно хотя бы одно.') : '.'}</p>
      )}

      {canUpload && (
        <div className="rep-upload">
          <input placeholder={t('Комментарий к фото (необязательно)')} value={caption} maxLength={500}
            onChange={e => setCaption(e.target.value)} />
          <div className="rep-upload-btns">
            <button type="button" className="btn btn-primary" disabled={busy === 'upload'} onClick={() => camRef.current?.click()}>
              {t('Сфотографировать')}
            </button>
            <button type="button" className="btn btn-secondary" disabled={busy === 'upload'} onClick={() => galRef.current?.click()}>
              {t('Из галереи')}
            </button>
          </div>
          {progress && <small className="rep-where">{progress}</small>}
          <input ref={camRef} type="file" accept="image/*" capture="environment" hidden onChange={e => void upload(e.target.files)} />
          <input ref={galRef} type="file" accept="image/jpeg,image/png,image/webp" multiple hidden onChange={e => void upload(e.target.files)} />
        </div>
      )}

      {canReview && !closed && tt.photos.length > 0 && (
        <div className="rep-review">
          {!askNote ? (
            <div className="rep-upload-btns">
              <button type="button" className="btn btn-primary" disabled={!!busy || tt.state === 'ok'}
                onClick={() => void run('mark', () => api.report.mark(projectId, tt.key, 'ok'))}>{t('Принять')}</button>
              <button type="button" className="btn btn-danger" disabled={!!busy} onClick={() => setAskNote(true)}>
                {tt.state === 'rework' ? t('Изменить замечание') : t('На доработку')}
              </button>
              {tt.mark && (
                <button type="button" className="btn btn-secondary" disabled={!!busy}
                  onClick={() => void run('mark', () => api.report.mark(projectId, tt.key, null))}>{t('Снять отметку')}</button>
              )}
            </div>
          ) : (
            <>
              <textarea rows={3} autoFocus placeholder={t('Что переделать — монтажник увидит это у точки')}
                value={note} maxLength={1000} onChange={e => setNote(e.target.value)} />
              <div className="rep-upload-btns">
                <button type="button" className="btn btn-danger" disabled={!note.trim() || !!busy}
                  onClick={() => void run('mark', async () => {
                    await api.report.mark(projectId, tt.key, 'rework', note.trim())
                    setAskNote(false)
                  })}>{t('Вернуть точку')}</button>
                <button type="button" className="btn btn-secondary" onClick={() => setAskNote(false)}>{t('Отмена')}</button>
              </div>
              <p className="plan-panel-hint">{t('Отметьте все точки с замечаниями, затем нажмите «Вернуть на доработку» сверху — бригада получит список.')}</p>
            </>
          )}
        </div>
      )}
    </div>
  )
}
