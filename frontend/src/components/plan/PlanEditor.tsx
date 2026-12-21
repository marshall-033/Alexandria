import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { PointerEvent as RPointerEvent, ReactNode } from 'react'
import { api } from '../../api'
import { PlanSymbol } from './PlanSymbols'
import {
  NET_POINT_TYPES, OPENING_LABELS, POINT_META, POWER_POINT_TYPES, ROOM_NAME_HINTS,
  bbox, centroid, clamp, clampAttachments, deleteRoom, edgeInfo, edgeLength, emptyDoc, fmtM,
  getOverride, isAxisRect, lineRoom, moveRoom, nearestEdge, nearestOpeningEdge, newId, parseLen, pointInPolygon, pointLabel,
  pointOnEdge, polyProblem, polygonArea, r3, rectPoly, replacePoly, setOverride, snapDelta, snapPoint, symbolAngle,
} from './planModel'
import type { PlanDoc, PlanOpening, PlanPoint, PlanPointType, PlanRiser, PlanRoom, PlanRoutes, PointRoute, Vec } from './planModel'
import { t } from '../../i18n'
import './plan.css'

type Tool = 'select' | 'rect' | 'poly' | 'door' | 'window' | 'opening' | 'riser' | 'via' | `pt:${PlanPointType}`
// via / box: id = «линия#номер» (точка трассы / коробка линии по порядку)
type Sel = { kind: 'room' | 'opening' | 'point' | 'riser' | 'via' | 'box'; id: string } | null
type SaveState = 'idle' | 'dirty' | 'saving' | 'saved' | 'error' | 'conflict'
interface View { x0: number; y0: number; scale: number }

type Drag =
  | { kind: 'pan'; sx: number; sy: number; view: View }
  | { kind: 'room'; id: string; start: Vec; snap: PlanDoc; moved: boolean; sx: number; sy: number }
  | { kind: 'vertex'; id: string; index: number; snap: PlanDoc }
  | { kind: 'point'; id: string; snap: PlanDoc; moved: boolean; sx: number; sy: number }
  | { kind: 'opening'; id: string; snap: PlanDoc; moved: boolean; sx: number; sy: number }
  | { kind: 'riser'; id: string; snap: PlanDoc; moved: boolean; sx: number; sy: number }
  | { kind: 'via' | 'box'; id: string; snap: PlanDoc; moved: boolean; sx: number; sy: number }
  | { kind: 'rect'; start: Vec; end: Vec }
  | { kind: 'pinch'; dist: number; center: Vec; view: View }

const GRID = 0.05
const HISTORY = 100
const MIN_SCALE = 4
const MAX_SCALE = 600

interface Props {
  projectId: number
  canEdit: boolean
  discipline?: string
  /** вызывается после успешного сохранения — таблица «Комнаты» и расчёты обновились */
  onSynced?: () => void
  /** режим фотоотчёта: план только для просмотра, у точек — отметки, справа — панель отчёта */
  report?: PlanReportMode
}

export type ReportState = 'none' | 'pending' | 'ok' | 'rework' | 'fixed'

export interface PlanReportMode {
  /** состояние по id точки плана */
  states: Record<string, ReportState>
  selected: string | null
  onSelect: (pointId: string | null) => void
  /** содержимое правой панели (для выбранной точки или общий список) */
  panel: ReactNode
}

export default function PlanEditor({ projectId, canEdit, discipline, onSynced, report }: Props) {
  const [loaded, setLoaded] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [doc, setDocState] = useState<PlanDoc>(emptyDoc)
  const docRef = useRef<PlanDoc>(doc)
  const revRef = useRef(0)
  const past = useRef<PlanDoc[]>([])
  const future = useRef<PlanDoc[]>([])
  const [, setHistTick] = useState(0)
  const [floorId, setFloorId] = useState('f1')
  const [sel, setSel] = useState<Sel>(null)
  const [tool, setTool] = useState<Tool>('select')
  const [editLine, setEditLine] = useState<string | null>(null) // линия, в которую добавляем точки трассы
  const [view, setView] = useState<View>({ x0: -1, y0: -1, scale: 60 })
  const [size, setSize] = useState({ w: 0, h: 0 }) // 0 — ещё не измерен
  const [cursor, setCursor] = useState<Vec | null>(null)
  const [draft, setDraft] = useState<Vec[] | null>(null)
  const [lenInput, setLenInput] = useState('')
  const [saveState, setSaveState] = useState<SaveState>('idle')
  const [message, setMessage] = useState<string | null>(null)
  const [routes, setRoutes] = useState<PlanRoutes | null>(null)
  const [showRoutes, setShowRoutes] = useState(true)
  const wrapRef = useRef<HTMLDivElement>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const dragRef = useRef<Drag | null>(null)
  const pointers = useRef(new Map<number, Vec>())
  const savingRef = useRef(false)
  const pendingRef = useRef(false)
  const dirtyRef = useRef(false)
  const fittedRef = useRef(false)
  const lenRef = useRef<HTMLInputElement>(null)
  const readOnly = !canEdit || !!report
  const onSyncedRef = useRef(onSynced)
  onSyncedRef.current = onSynced

  const setDoc = useCallback((next: PlanDoc) => {
    docRef.current = next
    setDocState(next)
  }, [])

  // ── загрузка ────────────────────────────────────────────────────────────────
  const loadRoutes = useCallback(async () => {
    try {
      setRoutes(await api.projects.planRoutes(projectId))
    } catch {
      setRoutes(null) // трассы — подсказка, без них план работает
    }
  }, [projectId])

  const load = useCallback(async () => {
    try {
      const st = await api.projects.plan(projectId)
      revRef.current = st.rev
      past.current = []
      future.current = []
      dirtyRef.current = false
      setDoc(st.data)
      setFloorId(f => (st.data.floors.some(fl => fl.id === f) ? f : st.data.floors[0].id))
      setSaveState('idle')
      setLoadError(null)
      setLoaded(true)
      void loadRoutes()
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : t('Не удалось загрузить план'))
    }
  }, [projectId, setDoc, loadRoutes])

  useEffect(() => { void load() }, [load])

  // фотоотчёт: выбор точки снаружи (список целей) ↔ выбор на плане
  const reportSelected = report?.selected ?? null
  const reportOnSelect = report?.onSelect
  useEffect(() => {
    if (!report || !loaded) return
    if (!reportSelected) {
      setSel(s => (s?.kind === 'point' ? null : s))
      return
    }
    const p = docRef.current.points.find(x => x.id === reportSelected)
    if (!p) return
    const fl = docRef.current.rooms.find(r => r.id === p.room)?.floor
    if (fl) setFloorId(prev => (prev === fl ? prev : fl))
    setSel(s => (s?.kind === 'point' && s.id === p.id ? s : { kind: 'point', id: p.id }))
  }, [reportSelected, loaded]) // eslint-disable-line react-hooks/exhaustive-deps
  const selPointId = sel?.kind === 'point' ? sel.id : null
  useEffect(() => {
    if (reportOnSelect && selPointId !== reportSelected) reportOnSelect(selPointId)
  }, [selPointId]) // eslint-disable-line react-hooks/exhaustive-deps

  // ── размеры холста ──────────────────────────────────────────────────────────
  useLayoutEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const ro = new ResizeObserver(() => {
      const r = el.getBoundingClientRect()
      if (r.width > 0 && r.height > 0) setSize({ w: Math.max(200, r.width), h: Math.max(200, r.height) })
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [loaded])

  const floorRooms = useMemo(() => doc.rooms.filter(r => r.floor === floorId), [doc.rooms, floorId])
  const floorRoomIds = useMemo(() => new Set(floorRooms.map(r => r.id)), [floorRooms])

  const fit = useCallback(() => {
    const rooms = docRef.current.rooms.filter(r => r.floor === floorId)
    let b = { x0: 0, y0: 0, x1: 8, y1: 6 }
    if (rooms.length) b = bbox(rooms.flatMap(r => r.poly))
    const pad = 1
    const w = b.x1 - b.x0 + pad * 2
    const h = b.y1 - b.y0 + pad * 2
    const scale = clamp(Math.min(size.w / w, size.h / h), MIN_SCALE, MAX_SCALE)
    setView({
      scale,
      x0: b.x0 - pad - (size.w / scale - w) / 2,
      y0: b.y0 - pad - (size.h / scale - h) / 2,
    })
  }, [floorId, size.w, size.h])

  // Телефон: свойства точки выезжают снизу и закрывают низ плана — сдвигаем план так,
  // чтобы выбранная точка оказалась в верхней, видимой части.
  useEffect(() => {
    if (!selPointId || !size.h || !window.matchMedia('(max-width: 900px)').matches) return
    const d = docRef.current
    const p = d.points.find(x => x.id === selPointId)
    const room = p && d.rooms.find(r => r.id === p.room)
    if (!p || !room) return
    const { pos } = pointPose(p, room)
    setView(v => {
      const sy = (pos[1] - v.y0) * v.scale
      const sx = (pos[0] - v.x0) * v.scale
      if (sy > 40 && sy < size.h * 0.4 && sx > 30 && sx < size.w - 30) return v
      return { ...v, x0: pos[0] - size.w / 2 / v.scale, y0: pos[1] - (size.h * 0.25) / v.scale }
    })
  }, [selPointId, size.w, size.h])

  useEffect(() => {
    if (loaded && !fittedRef.current && size.w > 0) {
      fittedRef.current = true
      fit()
    }
  }, [loaded, size.w, fit])

  // ── история и сохранение ─────────────────────────────────────────────────────
  const save = useCallback(async () => {
    if (readOnly || !dirtyRef.current) return
    if (savingRef.current) { pendingRef.current = true; return }
    const sent = docRef.current
    const problem = docProblem(sent)
    if (problem) { setSaveState('error'); setMessage(problem); return }
    savingRef.current = true
    setSaveState('saving')
    try {
      const st = await api.projects.savePlan(projectId, revRef.current, sent)
      revRef.current = st.rev
      if (docRef.current === sent) {
        dirtyRef.current = false
        setSaveState('saved')
      }
      setMessage(null)
      void loadRoutes()
      onSyncedRef.current?.()
    } catch (e) {
      const status = (e as { status?: number }).status
      if (status === 409) {
        setSaveState('conflict')
        setMessage(t('План изменили в другом окне или в таблице «Комнаты». Загрузите свежую версию — ваши последние правки не сохранятся.'))
      } else {
        setSaveState('error')
        setMessage(e instanceof Error ? e.message : t('Не удалось сохранить план'))
      }
    } finally {
      savingRef.current = false
      if (pendingRef.current) { pendingRef.current = false; void save() }
    }
  }, [projectId, readOnly])

  useEffect(() => {
    if (saveState !== 'dirty') return
    const tt = window.setTimeout(() => { void save() }, 900)
    return () => window.clearTimeout(tt)
  }, [doc, saveState, save])

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (dirtyRef.current || savingRef.current) { e.preventDefault(); e.returnValue = '' }
    }
    window.addEventListener('beforeunload', warn)
    return () => {
      window.removeEventListener('beforeunload', warn)
      if (dirtyRef.current && !savingRef.current) void save()
    }
  }, [save])

  const markDirty = () => {
    dirtyRef.current = true
    setSaveState(s => (s === 'conflict' ? s : 'dirty'))
  }

  /** Записать изменение в историю (prev — состояние до него) */
  const commit = useCallback((next: PlanDoc, prev: PlanDoc = docRef.current) => {
    if (readOnly || next === prev) return
    past.current.push(prev)
    if (past.current.length > HISTORY) past.current.shift()
    future.current = []
    setDoc(next)
    setHistTick(tt => tt + 1)
    markDirty()
  }, [readOnly, setDoc])

  const undo = useCallback(() => {
    const prev = past.current.pop()
    if (!prev) return
    future.current.push(docRef.current)
    setDoc(prev)
    setSel(s => (s && exists(prev, s) ? s : null))
    setHistTick(tt => tt + 1)
    markDirty()
  }, [setDoc])

  const redo = useCallback(() => {
    const next = future.current.pop()
    if (!next) return
    past.current.push(docRef.current)
    setDoc(next)
    setSel(s => (s && exists(next, s) ? s : null))
    setHistTick(tt => tt + 1)
    markDirty()
  }, [setDoc])

  // ── координаты ─────────────────────────────────────────────────────────────
  const toWorld = useCallback((clientX: number, clientY: number): Vec => {
    const r = svgRef.current!.getBoundingClientRect()
    return [view.x0 + (clientX - r.left) / view.scale, view.y0 + (clientY - r.top) / view.scale]
  }, [view])

  const px = (n: number) => n / view.scale // экранные пиксели → метры

  const otherVertices = useCallback((exceptRoom?: string): Vec[] => (
    docRef.current.rooms.filter(r => r.floor === floorId && r.id !== exceptRoom).flatMap(r => r.poly)
  ), [floorId])

  // ── создание элементов ──────────────────────────────────────────────────────
  const roomAt = (p: Vec): PlanRoom | undefined => {
    const rooms = docRef.current.rooms.filter(r => r.floor === floorId)
    // при вложенных контурах берём самый маленький
    return rooms.filter(r => pointInPolygon(p, r.poly)).sort((a, b) => polygonArea(a.poly) - polygonArea(b.poly))[0]
  }

  const wallAt = (p: Vec, tol: number): { room: PlanRoom; edge: number; offset: number } | null => {
    const inside = roomAt(p)
    if (inside) {
      const hit = nearestEdge(inside.poly, p)
      return { room: inside, edge: hit.edge, offset: hit.offset }
    }
    let best: { room: PlanRoom; edge: number; offset: number; dist: number } | null = null
    for (const r of docRef.current.rooms) {
      if (r.floor !== floorId) continue
      const hit = nearestEdge(r.poly, p)
      if (hit.dist < tol && (!best || hit.dist < best.dist)) best = { room: r, edge: hit.edge, offset: hit.offset, dist: hit.dist }
    }
    return best
  }

  const nextRoomName = () => {
    const n = docRef.current.rooms.length + 1
    return t('Помещение {v0}', { v0: n })
  }

  const addRoom = (poly: Vec[], name?: string) => {
    const problem = polyProblem(poly)
    if (problem) { setMessage(t('Контур не создан: {v0}', { v0: problem })); return }
    const room: PlanRoom = { id: newId('r'), floor: floorId, name: name || nextRoomName(), height: 2.7, wall: 0.12, poly }
    const d = docRef.current
    commit({ ...d, rooms: [...d.rooms, room] })
    setSel({ kind: 'room', id: room.id })
    setMessage(null)
  }

  const addRoomBySize = (w: number, h: number) => {
    const rooms = docRef.current.rooms.filter(r => r.floor === floorId)
    let x = 0, y = 0
    if (rooms.length) {
      const b = bbox(rooms.flatMap(r => r.poly))
      x = b.x1
      y = b.y0
    }
    addRoom(rectPoly(x, y, w, h))
    setTool('select')
    window.setTimeout(fit, 0)
  }

  const placeOpening = (kind: PlanOpening['kind'], p: Vec) => {
    const hit = wallAt(p, px(24))
    if (!hit) { setMessage(t('Нажмите на стену помещения')); return }
    const len = edgeLength(hit.room.poly, hit.edge)
    const width = Math.min(kind === 'window' ? 1.2 : 0.9, len)
    if (len < 0.25) { setMessage(t('Стена слишком короткая для проёма')); return }
    const height = Math.min(kind === 'window' ? 1.4 : 2.1, hit.room.height)
    const sill = kind === 'window' ? Math.min(0.9, hit.room.height - height) : 0
    const o: PlanOpening = {
      id: newId('o'), room: hit.room.id, kind, edge: hit.edge,
      offset: r3(clamp(Math.round((hit.offset - width / 2) / GRID) * GRID, 0, len - width)),
      width, height, sill, hinge_end: false,
    }
    const d = docRef.current
    commit({ ...d, openings: [...d.openings, o] })
    setSel({ kind: 'opening', id: o.id })
    setMessage(null)
  }

  const placePoint = (type: PlanPointType, p: Vec) => {
    const meta = POINT_META[type]
    let pt: PlanPoint
    if (meta.mount === 'ceiling') {
      const room = roomAt(p)
      if (!room) { setMessage(t('Потолочную точку ставьте внутри помещения')); return }
      const [x, y] = snapPoint(p, [], 0, GRID)
      pt = { id: newId('p'), room: room.id, type, power_w: meta.power, qty: 1, mount: 'ceiling', x, y, z: room.height }
    } else {
      const hit = wallAt(p, px(30))
      if (!hit) { setMessage(t('Нажмите у стены помещения')); return }
      const len = edgeLength(hit.room.poly, hit.edge)
      const offset = r3(clamp(Math.round(hit.offset / GRID) * GRID, 0, len))
      pt = {
        id: newId('p'), room: hit.room.id, type, power_w: meta.power, qty: 1, mount: 'wall',
        edge: hit.edge, offset, z: Math.min(meta.z, hit.room.height),
      }
    }
    const d = docRef.current
    commit({ ...d, points: [...d.points, pt] })
    setSel({ kind: 'point', id: pt.id })
    setMessage(null)
  }

  const placeRiser = (p: Vec) => {
    const d = docRef.current
    if (!roomAt(p)) { setMessage(t('Стояк ставьте внутри помещения (шахта, ниша, угол комнаты)')); return }
    const [x, y] = snapPoint(p, [], 0, GRID)
    const n = (d.risers ?? []).length + 1
    const r = { id: newId('s'), name: `Стояк ${n}`, x, y }
    commit({ ...d, risers: [...(d.risers ?? []), r] })
    setSel({ kind: 'riser', id: r.id })
    setTool('select')
    setMessage(d.floors.length < 2 ? t('Стояк соединяет этажи — добавьте второй этаж (+ Этаж), он появится там на том же месте') : null)
  }

  const placeVia = (p: Vec) => {
    if (!editLine) { setTool('select'); return }
    const hit = wallAt(p, px(30))
    if (!hit) { setMessage(t('Нажмите у стены — кабель идёт по стенам под потолком')); return }
    const d = docRef.current
    const ov = getOverride(d, editLine)
    const via = [...(ov?.via ?? []), { room: hit.room.id, edge: hit.edge, offset: r3(Math.round(hit.offset / GRID) * GRID) }]
    commit(setOverride(d, editLine, { via }))
    setMessage(null)
  }

  const deleteSelected = useCallback(() => {
    if (!sel || readOnly) return
    const d = docRef.current
    if (sel.kind === 'room') commit(deleteRoom(d, sel.id))
    else if (sel.kind === 'opening') commit({ ...d, openings: d.openings.filter(o => o.id !== sel.id) })
    else if (sel.kind === 'riser') commit({ ...d, risers: (d.risers ?? []).filter(r => r.id !== sel.id) })
    else if (sel.kind === 'via' || sel.kind === 'box') {
      const [line, k] = splitRef(sel.id)
      const ov = getOverride(d, line)
      if (ov && sel.kind === 'via') commit(setOverride(d, line, { via: ov.via.filter((_, i) => i !== k) }))
      if (ov && sel.kind === 'box') commit(setOverride(d, line, { boxes: ov.boxes.map((b, i) => (i === k ? null : b)) }))
    }
    else commit({ ...d, points: d.points.filter(p => p.id !== sel.id) })
    setSel(null)
  }, [sel, readOnly, commit])

  // ── контур по размерам («4,2 → 3,1 ↓ …») ────────────────────────────────────
  const orthoEnd = (from: Vec, to: Vec, free: boolean): Vec => {
    if (free) return snapPoint(to, otherVertices(), px(10), GRID)
    const dx = to[0] - from[0]
    const dy = to[1] - from[1]
    if (Math.abs(dx) >= Math.abs(dy)) {
      const [x] = snapPoint([to[0], from[1]], otherVertices(), px(10), GRID)
      return [x, from[1]]
    }
    const [, y] = snapPoint([from[0], to[1]], otherVertices(), px(10), GRID)
    return [from[0], y]
  }

  const finishPoly = (pts: Vec[]) => {
    setDraft(null)
    setLenInput('')
    if (pts.length < 3) { setMessage(t('Нужно минимум 3 угла')); return }
    addRoom(pts.map(([x, y]) => [r3(x), r3(y)] as Vec))
  }

  const draftAdd = (p: Vec) => {
    const pts = draft ?? []
    if (pts.length >= 3 && Math.hypot(p[0] - pts[0][0], p[1] - pts[0][1]) < Math.max(0.02, px(12))) {
      finishPoly(pts)
      return
    }
    const last = pts[pts.length - 1]
    if (last && Math.hypot(p[0] - last[0], p[1] - last[1]) < 0.05) return
    setDraft([...pts, p])
  }

  const draftByLength = (dir: Vec) => {
    const len = parseLen(lenInput)
    if (!draft?.length || !Number.isFinite(len) || len <= 0) {
      setMessage(t('Введите длину стены, например 4,2'))
      return
    }
    const last = draft[draft.length - 1]
    draftAdd([r3(last[0] + dir[0] * len), r3(last[1] + dir[1] * len)])
    setLenInput('')
    lenRef.current?.focus()
  }

  // ── указатель ───────────────────────────────────────────────────────────────
  const onPointerDown = (e: RPointerEvent<SVGSVGElement>) => {
    const svg = svgRef.current
    if (!svg) return
    svg.setPointerCapture(e.pointerId)
    pointers.current.set(e.pointerId, [e.clientX, e.clientY])
    if (pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()]
      dragRef.current = {
        kind: 'pinch', dist: Math.hypot(a[0] - b[0], a[1] - b[1]),
        center: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], view,
      }
      return
    }
    if (pointers.current.size > 2) return
    const w = toWorld(e.clientX, e.clientY)
    const target = (e.target as Element).closest('[data-kind]') as SVGElement | null
    const kind = target?.dataset.kind
    const id = target?.dataset.id

    if (e.button === 1 || e.button === 2) {
      dragRef.current = { kind: 'pan', sx: e.clientX, sy: e.clientY, view }
      return
    }
    if (readOnly || tool === 'select') {
      if (!readOnly && kind === 'vertex' && id) {
        dragRef.current = { kind: 'vertex', id, index: Number(target!.dataset.index), snap: docRef.current }
        return
      }
      if (!readOnly && kind === 'midpoint' && id) {
        const room = docRef.current.rooms.find(r => r.id === id)
        if (!room) return
        const i = Number(target!.dataset.index)
        const a = room.poly[i]
        const b = room.poly[(i + 1) % room.poly.length]
        const mid: Vec = [r3((a[0] + b[0]) / 2), r3((a[1] + b[1]) / 2)]
        const poly = [...room.poly.slice(0, i + 1), mid, ...room.poly.slice(i + 1)]
        const before = docRef.current
        const next = replacePoly(before, id, poly)
        commit(next, before)
        dragRef.current = { kind: 'vertex', id, index: i + 1, snap: next }
        return
      }
      if (readOnly) {
        // просмотр: тап по точке выбирает её, а тянуть можно за что угодно — план двигается
        if (kind === 'point' && id) setSel({ kind: 'point', id })
        else if (!report && (kind === 'room' || kind === 'opening' || kind === 'riser' || kind === 'via' || kind === 'box') && id) setSel({ kind, id })
        else setSel(null)
        dragRef.current = { kind: 'pan', sx: e.clientX, sy: e.clientY, view }
        return
      }
      if ((kind === 'riser' || kind === 'via' || kind === 'box') && id) {
        setSel({ kind, id })
        if (!readOnly) dragRef.current = { kind, id, snap: docRef.current, moved: false, sx: e.clientX, sy: e.clientY }
        return
      }
      if (kind === 'point' && id) {
        setSel({ kind: 'point', id })
        if (!readOnly) dragRef.current = { kind: 'point', id, snap: docRef.current, moved: false, sx: e.clientX, sy: e.clientY }
        return
      }
      if (kind === 'opening' && id) {
        setSel({ kind: 'opening', id })
        if (!readOnly) dragRef.current = { kind: 'opening', id, snap: docRef.current, moved: false, sx: e.clientX, sy: e.clientY }
        return
      }
      if (kind === 'room' && id) {
        setSel({ kind: 'room', id })
        if (!readOnly) dragRef.current = { kind: 'room', id, start: w, snap: docRef.current, moved: false, sx: e.clientX, sy: e.clientY }
        return
      }
      setSel(null)
      dragRef.current = { kind: 'pan', sx: e.clientX, sy: e.clientY, view }
      return
    }
    if (tool === 'rect') {
      const s = snapPoint(w, otherVertices(), px(10), GRID)
      dragRef.current = { kind: 'rect', start: s, end: s }
      return
    }
    if (tool === 'poly') {
      const last = draft?.[draft.length - 1]
      draftAdd(last ? orthoEnd(last, w, e.shiftKey) : snapPoint(w, otherVertices(), px(10), GRID))
      return
    }
    if (tool === 'door' || tool === 'window' || tool === 'opening') { placeOpening(tool, w); return }
    if (tool === 'riser') { placeRiser(w); return }
    if (tool === 'via') { placeVia(w); return }
    if (tool.startsWith('pt:')) placePoint(tool.slice(3) as PlanPointType, w)
  }

  const onPointerMove = (e: RPointerEvent<SVGSVGElement>) => {
    if (pointers.current.has(e.pointerId)) pointers.current.set(e.pointerId, [e.clientX, e.clientY])
    const w = toWorld(e.clientX, e.clientY)
    setCursor(w)
    const drag = dragRef.current
    if (!drag) return
    const d = docRef.current
    switch (drag.kind) {
      case 'pinch': {
        if (pointers.current.size < 2) return
        const [a, b] = [...pointers.current.values()]
        const dist = Math.hypot(a[0] - b[0], a[1] - b[1])
        const center: Vec = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]
        const scale = clamp(drag.view.scale * (dist / Math.max(1, drag.dist)), MIN_SCALE, MAX_SCALE)
        const r = svgRef.current!.getBoundingClientRect()
        const wx = drag.view.x0 + (drag.center[0] - r.left) / drag.view.scale
        const wy = drag.view.y0 + (drag.center[1] - r.top) / drag.view.scale
        setView({ scale, x0: wx - (center[0] - r.left) / scale, y0: wy - (center[1] - r.top) / scale })
        return
      }
      case 'pan':
        setView({ ...drag.view, x0: drag.view.x0 - (e.clientX - drag.sx) / drag.view.scale, y0: drag.view.y0 - (e.clientY - drag.sy) / drag.view.scale })
        return
      case 'rect':
        dragRef.current = { ...drag, end: snapPoint(w, otherVertices(), px(10), GRID) }
        setDraft(rectFrom(drag.start, dragRef.current.end))
        return
      case 'room': {
        if (!drag.moved && Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) < 5) return
        drag.moved = true
        const room = drag.snap.rooms.find(r => r.id === drag.id)
        if (!room) return
        const [dx, dy] = snapDelta(room.poly, otherVertices(drag.id), r3(round5(w[0] - drag.start[0])), r3(round5(w[1] - drag.start[1])), px(10))
        setDoc(moveRoom(drag.snap, drag.id, dx, dy))
        return
      }
      case 'vertex': {
        const room = drag.snap.rooms.find(r => r.id === drag.id)
        if (!room) return
        const own = room.poly.filter((_, i) => i !== drag.index)
        const p = snapPoint(w, [...otherVertices(drag.id), ...own], px(10), GRID)
        const poly = room.poly.map((v, i) => (i === drag.index ? p : v))
        setDoc(clampAttachments({ ...drag.snap, rooms: drag.snap.rooms.map(r => (r.id === drag.id ? { ...r, poly } : r)) }, drag.id))
        return
      }
      case 'point': {
        if (!drag.moved && Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) < 5) return
        drag.moved = true
        const pt = d.points.find(p => p.id === drag.id)
        const room = pt && d.rooms.find(r => r.id === pt.room)
        if (!pt || !room) return
        let next: PlanPoint
        if (pt.mount === 'ceiling') {
          const q = snapPoint(w, [], 0, GRID)
          if (!pointInPolygon(q, room.poly)) return
          next = { ...pt, x: q[0], y: q[1] }
        } else {
          const hit = nearestEdge(room.poly, w)
          next = { ...pt, edge: hit.edge, offset: r3(clamp(Math.round(hit.offset / GRID) * GRID, 0, edgeLength(room.poly, hit.edge))) }
        }
        setDoc({ ...d, points: d.points.map(p => (p.id === pt.id ? next : p)) })
        return
      }
      case 'riser': {
        if (!drag.moved && Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) < 5) return
        drag.moved = true
        const [x, y] = snapPoint(w, [], 0, GRID)
        setDoc({ ...d, risers: (d.risers ?? []).map(r => (r.id === drag.id ? { ...r, x, y } : r)) })
        return
      }
      case 'via': {
        if (!drag.moved && Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) < 5) return
        drag.moved = true
        const [line, k] = splitRef(drag.id)
        const ov = getOverride(d, line)
        const hit = wallAt(w, px(40))
        if (!ov || !hit) return
        const pos = { room: hit.room.id, edge: hit.edge, offset: r3(Math.round(hit.offset / GRID) * GRID) }
        setDoc(setOverride(d, line, { via: ov.via.map((v, i) => (i === k ? pos : v)) }))
        return
      }
      case 'box': {
        if (!drag.moved && Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) < 5) return
        drag.moved = true
        const [line, k] = splitRef(drag.id)
        // линия света идёт через несколько помещений — коробка остаётся в своём
        const roomId = (routes?.boxes ?? []).filter(b => b.group === line)[k]?.room ?? lineRoom(line)
        const room = roomId ? d.rooms.find(r => r.id === roomId) : undefined
        if (!room) return
        const hit = nearestEdge(room.poly, w)
        const pos = { room: room.id, edge: hit.edge, offset: r3(clamp(Math.round(hit.offset / GRID) * GRID, 0, edgeLength(room.poly, hit.edge))) }
        const boxes = [...(getOverride(d, line)?.boxes ?? [])]
        while (boxes.length <= k) boxes.push(null)
        boxes[k] = pos
        setDoc(setOverride(d, line, { boxes }))
        return
      }
      case 'opening': {
        if (!drag.moved && Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) < 5) return
        drag.moved = true
        const o = d.openings.find(x => x.id === drag.id)
        const room = o && d.rooms.find(r => r.id === o.room)
        if (!o || !room) return
        const hit = nearestEdge(room.poly, w)
        const len = edgeLength(room.poly, hit.edge)
        if (len < o.width) return
        const offset = r3(clamp(Math.round((hit.offset - o.width / 2) / GRID) * GRID, 0, len - o.width))
        setDoc({ ...d, openings: d.openings.map(x => (x.id === o.id ? { ...o, edge: hit.edge, offset } : x)) })
        return
      }
    }
  }

  const onPointerUp = (e: RPointerEvent<SVGSVGElement>) => {
    pointers.current.delete(e.pointerId)
    const drag = dragRef.current
    if (drag?.kind === 'pinch') {
      if (pointers.current.size === 0) dragRef.current = null
      return
    }
    dragRef.current = null
    if (!drag) return
    if (drag.kind === 'rect') {
      setDraft(null)
      const poly = rectFrom(drag.start, drag.end)
      if (Math.abs(drag.end[0] - drag.start[0]) < 0.3 || Math.abs(drag.end[1] - drag.start[1]) < 0.3) {
        setMessage(t('Протяните прямоугольник или задайте размеры справа'))
        return
      }
      addRoom(poly)
      return
    }
    if (drag.kind === 'vertex' || (drag.kind !== 'pan' && drag.moved)) {
      const cur = docRef.current
      if (drag.kind === 'vertex') {
        const room = cur.rooms.find(r => r.id === drag.id)
        const problem = room && polyProblem(room.poly)
        if (problem) {
          setDoc(drag.snap)
          setMessage(t('Угол не перенесён: {v0}', { v0: problem }))
          return
        }
      }
      if (cur !== drag.snap) {
        setDoc(drag.snap)
        commit(cur, drag.snap)
      }
    }
  }

  const onWheel = useCallback((e: WheelEvent) => {
    e.preventDefault()
    const r = svgRef.current!.getBoundingClientRect()
    setView(v => {
      const scale = clamp(v.scale * Math.exp(-e.deltaY * 0.0015), MIN_SCALE, MAX_SCALE)
      const wx = v.x0 + (e.clientX - r.left) / v.scale
      const wy = v.y0 + (e.clientY - r.top) / v.scale
      return { scale, x0: wx - (e.clientX - r.left) / scale, y0: wy - (e.clientY - r.top) / scale }
    })
  }, [])

  useEffect(() => {
    const svg = svgRef.current
    if (!svg) return
    svg.addEventListener('wheel', onWheel, { passive: false })
    return () => svg.removeEventListener('wheel', onWheel)
  }, [onWheel, loaded])

  // ── клавиатура ──────────────────────────────────────────────────────────────
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tt = e.target as HTMLElement
      const typing = tt && (tt.tagName === 'INPUT' || tt.tagName === 'TEXTAREA' || tt.tagName === 'SELECT')
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && !typing) {
        e.preventDefault()
        if (e.shiftKey) redo(); else undo()
        return
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y' && !typing) { e.preventDefault(); redo(); return }
      if (e.key === 'Escape') {
        if (draft) { setDraft(null); setLenInput('') } else if (tool !== 'select') { setTool('select'); setEditLine(null) } else setSel(null)
        return
      }
      if (tool === 'poly' && draft?.length && (tt === lenRef.current || !typing)) {
        const dirs: Record<string, Vec> = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }
        if (dirs[e.key]) { e.preventDefault(); draftByLength(dirs[e.key]); return }
        if (e.key === 'Enter' && !lenInput && draft.length >= 3) { e.preventDefault(); finishPoly(draft); return }
        if (!typing && /^[\d.,]$/.test(e.key)) { lenRef.current?.focus() }
      }
      if (typing) return
      if ((e.key === 'Delete' || e.key === 'Backspace') && sel) { e.preventDefault(); deleteSelected() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  // ── отрисовка ───────────────────────────────────────────────────────────────
  if (loadError) {
    return (
      <div className="plan-empty-state">
        <p>{loadError}</p>
        <button type="button" className="btn btn-secondary" onClick={() => void load()}>{t('Повторить')}</button>
      </div>
    )
  }
  if (!loaded) return <div className="plan-empty-state">{t('Загрузка плана…')}</div>

  const fs = (n: number) => n / view.scale
  const selRoom = sel?.kind === 'room' ? doc.rooms.find(r => r.id === sel.id) : undefined
  const selOpening = sel?.kind === 'opening' ? doc.openings.find(o => o.id === sel.id) : undefined
  const selPoint = sel?.kind === 'point' ? doc.points.find(p => p.id === sel.id) : undefined
  const selRiser = sel?.kind === 'riser' ? (doc.risers ?? []).find(r => r.id === sel.id) : undefined
  // линия, к которой относится выбранное: точка, точка трассы или коробка
  const selLine = sel?.kind === 'point' ? routes?.points[sel.id]?.group ?? null
    : sel?.kind === 'via' || sel?.kind === 'box' ? splitRef(sel.id)[0] : editLine
  const roomFloor = new Map(doc.rooms.map(r => [r.id, r.floor]))
  const vb = `${view.x0} ${view.y0} ${size.w / view.scale} ${size.h / view.scale}`
  const gridStep = view.scale > 40 ? 0.5 : view.scale > 12 ? 1 : 5
  const paletteTypes = discipline === 'network' ? [...NET_POINT_TYPES, ...POWER_POINT_TYPES] : [...POWER_POINT_TYPES, ...NET_POINT_TYPES]
  const lastDraft = draft?.[draft.length - 1]
  const rubber = tool === 'poly' && lastDraft && cursor ? orthoEnd(lastDraft, cursor, false) : null

  const statusText: Record<SaveState, string> = {
    idle: '', dirty: t('Есть несохранённые правки'), saving: t('Сохранение…'), saved: t('Сохранено'),
    error: t('Не сохранено'), conflict: t('Конфликт версий'),
  }

  const toolTitle: Record<string, string> = {
    rect: t('Помещение: протяните прямоугольник'), poly: t('Помещение по размерам стен: длина + стрелка'),
    door: t('Дверь: нажмите на стену'), window: t('Окно: нажмите на стену'),
    opening: t('Проём без двери: нажмите на стену'), riser: t('Стояк'), via: t('Точки трассы'),
  }
  const toolChip = tool === 'select' ? null
    : tool.startsWith('pt:') ? POINT_META[tool.slice(3) as PlanPointType]?.label ?? null
    : toolTitle[tool] ?? null

  const toolBtn = (tt: Tool, label: ReactNode, title: string) => (
    <button
      type="button"
      className={`plan-tool${tool === tt ? ' active' : ''}`}
      title={title}
      aria-pressed={tool === tt}
      onClick={() => { setTool(tt); setDraft(null); setLenInput(''); setMessage(null) }}
    >{label}</button>
  )

  return (
    <div className="plan-editor">
      <div className="plan-floors">
        {doc.floors.map(f => (
          <button key={f.id} type="button" className={`plan-floor${f.id === floorId ? ' active' : ''}`}
            onClick={() => { setFloorId(f.id); setSel(null); window.setTimeout(fit, 0) }}>{f.name}</button>
        ))}
        {!readOnly && (
          <button type="button" className="plan-floor plan-floor-add" onClick={() => {
            const d = docRef.current
            const n = d.floors.length + 1
            const f = { id: newId('f'), name: `Этаж ${n}`, elevation: r3((n - 1) * 3) }
            commit({ ...d, floors: [...d.floors, f] })
            setFloorId(f.id)
            setSel(null)
          }}>{t('+ Этаж')}</button>
        )}
        <span className={`plan-save plan-save-${saveState}`}>{statusText[saveState]}</span>
      </div>

      {!readOnly && (
        <div className="plan-toolbar" role="toolbar" aria-label={t('Инструменты плана')}>
          <div className="plan-tool-group">
            {toolBtn('select', <IconCursor />, t('Выбор и перемещение (Esc)'))}
            {toolBtn('rect', <span className="plan-tool-glyph">▭</span>, t('Помещение: протяните прямоугольник'))}
            {toolBtn('poly', <span className="plan-tool-glyph">⌐</span>, t('Помещение по размерам стен: длина + стрелка'))}
          </div>
          <div className="plan-tool-group">
            {toolBtn('door', t('Дверь'), t('Дверь: нажмите на стену'))}
            {toolBtn('window', t('Окно'), t('Окно: нажмите на стену'))}
            {toolBtn('opening', t('Проём'), t('Проём без двери: нажмите на стену'))}
            {toolBtn('riser', t('Стояк'), t('Стояк между этажами: нажмите внутри помещения — он появится на всех этажах в том же месте'))}
          </div>
          <div className="plan-tool-group plan-palette">
            {paletteTypes.map(tt => toolBtn(`pt:${tt}`, <SymbolIcon type={tt} />, POINT_META[tt].label))}
          </div>
          <div className="plan-tool-group plan-tool-right">
            <button type="button" className="plan-tool" title={t('Отменить (Ctrl+Z)')} disabled={!past.current.length} onClick={undo}>↶</button>
            <button type="button" className="plan-tool" title={t('Повторить (Ctrl+Shift+Z)')} disabled={!future.current.length} onClick={redo}>↷</button>
            <button type="button" className={`plan-tool plan-tool-text${showRoutes ? ' active' : ''}`} title={t('Трассы кабеля от щита')}
              aria-pressed={showRoutes} onClick={() => setShowRoutes(v => !v)}>{t('Трассы')}</button>
            <button type="button" className="plan-tool" title={t('Показать весь этаж')} onClick={fit}>⤢</button>
          </div>
        </div>
      )}

      {message && (
        <div className={`plan-message${saveState === 'conflict' ? ' plan-message-conflict' : ''}`}>
          <span>{message}</span>
          {saveState === 'conflict'
            ? <button type="button" className="btn btn-primary btn-sm" onClick={() => { setMessage(null); void load() }}>{t('Загрузить свежую')}</button>
            : <button type="button" className="plan-message-close" aria-label={t('Закрыть')} onClick={() => setMessage(null)}>×</button>}
        </div>
      )}

      <div className="plan-body">
        <div className="plan-canvas" ref={wrapRef}>
          <svg
            ref={svgRef}
            className={`plan-svg plan-tool-${tool.startsWith('pt:') ? 'point' : tool}`}
            viewBox={vb}
            width={size.w}
            height={size.h}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp}
            onPointerLeave={() => setCursor(null)}
            onContextMenu={e => e.preventDefault()}
          >
            <defs>
              <pattern id={`plan-grid-${projectId}`} width={gridStep} height={gridStep} patternUnits="userSpaceOnUse">
                <path d={`M ${gridStep} 0 L 0 0 0 ${gridStep}`} className="plan-grid-line" />
              </pattern>
            </defs>
            <rect x={view.x0} y={view.y0} width={size.w / view.scale} height={size.h / view.scale} fill={`url(#plan-grid-${projectId})`} />

            {floorRooms.map(r => (
              <polygon key={r.id} data-kind="room" data-id={r.id}
                className={`plan-room${sel?.kind === 'room' && sel.id === r.id ? ' selected' : ''}`}
                points={r.poly.map(p => p.join(',')).join(' ')} />
            ))}
            {floorRooms.map(r => (
              <polygon key={`w-${r.id}`} className="plan-wall" strokeWidth={r.wall}
                points={r.poly.map(p => p.join(',')).join(' ')} />
            ))}

            {doc.openings.filter(o => floorRoomIds.has(o.room)).map(o => {
              const room = doc.rooms.find(r => r.id === o.room)!
              return <OpeningShape key={o.id} o={o} room={room} selected={sel?.kind === 'opening' && sel.id === o.id} />
            })}

            {floorRooms.map(r => {
              const [cx, cy] = centroid(r.poly)
              const s = fs(13)
              return (
                <g key={`l-${r.id}`} className="plan-room-label" pointerEvents="none">
                  <text x={cx} y={cy - s * 0.2} fontSize={s} textAnchor="middle">{r.name}</text>
                  <text x={cx} y={cy + s * 1.1} fontSize={s * 0.85} textAnchor="middle" className="plan-muted">{fmtM(polygonArea(r.poly))} {t('м²')}</text>
                </g>
              )
            })}

            {showRoutes && routes && (
              <RoutesLayer doc={doc} routes={routes} floorId={floorId} roomFloor={roomFloor} fs={fs}
                selGroup={selLine} sel={sel} readOnly={readOnly} part="lines" />
            )}

            {(doc.risers ?? []).map(r => {
              const s = Math.max(0.18, fs(16))
              const selected = sel?.kind === 'riser' && sel.id === r.id
              return (
                <g key={r.id} data-kind="riser" data-id={r.id} className={`plan-riser${selected ? ' selected' : ''}`}>
                  <circle cx={r.x} cy={r.y} r={s / 2} strokeWidth={fs(1.6)} />
                  <path d={`M ${r.x - s * 0.35} ${r.y + s * 0.35} L ${r.x + s * 0.35} ${r.y - s * 0.35}`} strokeWidth={fs(1.6)} />
                  <text x={r.x + s * 0.7} y={r.y + s * 0.2} fontSize={fs(11)} strokeWidth={fs(3)}>{r.name}</text>
                </g>
              )
            })}

            {doc.points.filter(p => floorRoomIds.has(p.room)).map(p => {
              const room = doc.rooms.find(r => r.id === p.room)!
              const { pos, angle } = pointPose(p, room)
              const selected = sel?.kind === 'point' && sel.id === p.id
              const net = POINT_META[p.type].net
              return (
                <g key={p.id} data-kind="point" data-id={p.id} className={`plan-point${net ? ' net' : ''}${selected ? ' selected' : ''}`}>
                  <circle cx={pos[0]} cy={pos[1]} r={Math.max(0.16, fs(14))} className="plan-hit" />
                  <PlanSymbol type={p.type} x={pos[0]} y={pos[1]} angle={angle} size={Math.max(0.22, fs(18))} selected={selected} />
                  {report && (() => {
                    const st = report.states[p.id] ?? 'none'
                    const r = Math.max(0.07, fs(5.5))
                    const off = Math.max(0.16, fs(13))
                    return (
                      <g className={`plan-rep plan-rep-${st}`} pointerEvents="none">
                        <circle cx={pos[0] + off} cy={pos[1] - off} r={r} strokeWidth={fs(1.5)} />
                        {(st === 'ok') && <path d={`M ${pos[0] + off - r * 0.5} ${pos[1] - off} l ${r * 0.4} ${r * 0.4} l ${r * 0.7} ${-r * 0.8}`} strokeWidth={fs(1.6)} className="plan-rep-mark" />}
                        {(st === 'rework') && <text x={pos[0] + off} y={pos[1] - off + r * 0.45} fontSize={r * 1.4} textAnchor="middle" className="plan-rep-text">!</text>}
                      </g>
                    )
                  })()}
                </g>
              )
            })}

            {showRoutes && routes && (
              <RoutesLayer doc={doc} routes={routes} floorId={floorId} roomFloor={roomFloor} fs={fs}
                selGroup={selLine} sel={sel} readOnly={readOnly} part="handles" />
            )}

            {selRoom && <RoomDims room={selRoom} fs={fs} />}
            {selRoom && !readOnly && tool === 'select' && selRoom.poly.map((v, i) => {
              const b = selRoom.poly[(i + 1) % selRoom.poly.length]
              return (
                <g key={`h-${i}`}>
                  <circle data-kind="midpoint" data-id={selRoom.id} data-index={i} className="plan-mid-handle"
                    cx={(v[0] + b[0]) / 2} cy={(v[1] + b[1]) / 2} r={fs(6)} />
                  <circle data-kind="vertex" data-id={selRoom.id} data-index={i} className="plan-vertex-handle"
                    cx={v[0]} cy={v[1]} r={fs(7)} />
                </g>
              )
            })}
            {selPoint && <PointDims doc={doc} p={selPoint} fs={fs} />}
            {selOpening && <OpeningDims doc={doc} o={selOpening} fs={fs} />}

            {draft && tool === 'rect' && (
              <polygon className="plan-draft" points={draft.map(p => p.join(',')).join(' ')} />
            )}
            {draft && tool === 'poly' && (
              <g className="plan-draft-poly" pointerEvents="none">
                <polyline points={[...draft, ...(rubber ? [rubber] : [])].map(p => p.join(',')).join(' ')} className="plan-draft" />
                {draft.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r={fs(i === 0 ? 6 : 4)} className={i === 0 ? 'plan-draft-start' : 'plan-draft-vertex'} />)}
                {rubber && lastDraft && (
                  <text x={(rubber[0] + lastDraft[0]) / 2} y={(rubber[1] + lastDraft[1]) / 2 - fs(8)} fontSize={fs(13)} textAnchor="middle" className="plan-dim-text" strokeWidth={fs(3)}>
                    {fmtM(Math.hypot(rubber[0] - lastDraft[0], rubber[1] - lastDraft[1]))}
                  </text>
                )}
              </g>
            )}
            {draft && tool === 'rect' && draft.length === 4 && (
              <text x={(draft[0][0] + draft[2][0]) / 2} y={(draft[0][1] + draft[2][1]) / 2} fontSize={fs(14)} textAnchor="middle" className="plan-dim-text" strokeWidth={fs(3)} pointerEvents="none">
                {fmtM(Math.abs(draft[1][0] - draft[0][0]))} × {fmtM(Math.abs(draft[2][1] - draft[1][1]))}
              </text>
            )}
          </svg>

          {tool === 'poly' && (
            <div className="plan-len-box">
              {!draft?.length
                ? <span>{t('Нажмите на плане, где начинается первая стена')}</span>
                : (
                  <>
                    <input ref={lenRef} inputMode="decimal" placeholder={t('длина, м')} value={lenInput}
                      onChange={e => setLenInput(e.target.value)} aria-label={t('Длина стены')} />
                    <div className="plan-len-arrows">
                      <button type="button" onClick={() => draftByLength([0, -1])} aria-label={t('Вверх')}>↑</button>
                      <button type="button" onClick={() => draftByLength([-1, 0])} aria-label={t('Влево')}>←</button>
                      <button type="button" onClick={() => draftByLength([1, 0])} aria-label={t('Вправо')}>→</button>
                      <button type="button" onClick={() => draftByLength([0, 1])} aria-label={t('Вниз')}>↓</button>
                    </div>
                    <button type="button" className="btn btn-secondary btn-sm" disabled={draft.length < 2}
                      onClick={() => setDraft(draft.slice(0, -1))}>{t('Шаг назад')}</button>
                    <button type="button" className="btn btn-primary btn-sm" disabled={draft.length < 3}
                      onClick={() => finishPoly(draft)}>{t('Замкнуть')}</button>
                  </>
                )}
            </div>
          )}

          {toolChip && (
            <button type="button" className="plan-tool-chip" onClick={() => { setTool('select'); setDraft(null) }}>
              {toolChip} <span aria-hidden>×</span>
            </button>
          )}

          {!floorRooms.length && tool === 'select' && (
            <div className="plan-canvas-hint">
              {readOnly ? t('План ещё не нарисован') : t('Начните с помещения: инструмент ▭ — протянуть прямоугольник, ⌐ — стены по размерам, или задайте размеры справа')}
            </div>
          )}
        </div>

        <aside className={`plan-panel${sel && !report ? ' plan-panel-sel' : ''}`}>
          {sel && !report && (
            <button type="button" className="plan-sheet-close" aria-label={t('Закрыть')} onClick={() => setSel(null)}>×</button>
          )}
          {report ? report.panel : <>
          {selRoom && (
            <RoomPanel key={selRoom.id} room={selRoom} doc={doc} readOnly={readOnly}
              onChange={next => commit(next)} onDelete={deleteSelected} />
          )}
          {selOpening && (
            <OpeningPanel key={selOpening.id} o={selOpening} doc={doc} readOnly={readOnly}
              onChange={next => commit(next)} onDelete={deleteSelected} />
          )}
          {selPoint && (
            <PointPanel key={selPoint.id} p={selPoint} doc={doc} readOnly={readOnly}
              route={routes?.points[selPoint.id] ?? null} routesStale={saveState === 'saving' || dirtyRef.current}
              onChange={next => commit(next)} onDelete={deleteSelected} />
          )}
          {selLine && routes && !selLine.startsWith('panel') && (sel?.kind !== 'point' || routes.points[sel.id]?.reachable) && (
            <RouteEditPanel line={selLine} doc={doc} routes={routes} readOnly={readOnly}
              adding={tool === 'via'} selKind={sel?.kind ?? null}
              onAddVia={() => { setShowRoutes(true); setEditLine(selLine); setTool('via'); setMessage(t('Нажимайте у стен по порядку от щита — кабель пройдёт через эти места. Esc — закончить')) }}
              onStopVia={() => { setTool('select'); setEditLine(null); setMessage(null) }}
              onReset={() => { commit(setOverride(docRef.current, selLine, null)); if (sel?.kind === 'via' || sel?.kind === 'box') setSel(null) }}
              onDeleteSel={deleteSelected} />
          )}
          {selRiser && (
            <RiserPanel key={selRiser.id} riser={selRiser} doc={doc} readOnly={readOnly}
              onChange={next => commit(next)} onDelete={deleteSelected} />
          )}
          {!sel && (
            <>
            <RoutesSummary doc={doc} routes={routes} />
            <OverviewPanel doc={doc} floorId={floorId} readOnly={readOnly}
              onSelectRoom={id => setSel({ kind: 'room', id })}
              onAddRect={addRoomBySize}
              onChange={next => commit(next)}
              onDeleteFloor={() => {
                const d = docRef.current
                const floors = d.floors.filter(f => f.id !== floorId)
                commit({ ...d, floors })
                setFloorId(floors[0].id)
              }} />
            </>
          )}
          </>}
        </aside>
      </div>
    </div>
  )
}

// ── вспомогательные функции ────────────────────────────────────────────────────

const round5 = (v: number) => Math.round(v / GRID) * GRID

function rectFrom(a: Vec, b: Vec): Vec[] {
  const x0 = Math.min(a[0], b[0]), x1 = Math.max(a[0], b[0])
  const y0 = Math.min(a[1], b[1]), y1 = Math.max(a[1], b[1])
  return rectPoly(x0, y0, x1 - x0, y1 - y0)
}

function exists(doc: PlanDoc, s: NonNullable<Sel>): boolean {
  if (s.kind === 'room') return doc.rooms.some(r => r.id === s.id)
  if (s.kind === 'opening') return doc.openings.some(o => o.id === s.id)
  if (s.kind === 'riser') return (doc.risers ?? []).some(r => r.id === s.id)
  if (s.kind === 'via') { const [line, k] = splitRef(s.id); return k < (getOverride(doc, line)?.via.length ?? 0) }
  if (s.kind === 'box') return true
  return doc.points.some(p => p.id === s.id)
}

function pointPose(p: PlanPoint, room: PlanRoom): { pos: Vec; angle: number } {
  if (p.mount === 'ceiling') return { pos: [p.x ?? 0, p.y ?? 0], angle: 0 }
  const edge = Math.min(p.edge ?? 0, room.poly.length - 1)
  const info = edgeInfo(room.poly, edge)
  const base = pointOnEdge(room.poly, edge, p.offset ?? 0)
  // символ стоит на внутренней грани стены
  const half = room.wall / 2
  return { pos: [base[0] + info.normal[0] * half, base[1] + info.normal[1] * half], angle: symbolAngle(info.normal) }
}

/** Проверка всего документа перед сохранением — те же правила, что на сервере */
function docProblem(doc: PlanDoc): string | null {
  const rooms = new Map(doc.rooms.map(r => [r.id, r]))
  for (const r of doc.rooms) {
    const p = polyProblem(r.poly)
    if (p) return `«${r.name}»: ${p}`
    if (!r.name.trim()) return t('У помещения нет названия')
  }
  for (const o of doc.openings) {
    const r = rooms.get(o.room)
    if (!r) return t('Проём без помещения')
    if (o.offset + o.width > edgeLength(r.poly, o.edge) + 1e-3) return t('«{v0}»: проём выходит за стену', { v0: r.name })
    if (o.sill + o.height > r.height + 1e-3) return t('«{v0}»: проём выше потолка', { v0: r.name })
  }
  for (const p of doc.points) {
    const r = rooms.get(p.room)
    if (!r) return t('Точка без помещения')
    if (p.z > r.height + 1e-3) return t('«{v0}»: {v1} выше потолка', { v0: r.name, v1: pointLabel(p) })
  }
  return null
}

// ── трассы ───────────────────────────────────────────────────────────────────

function splitRef(ref: string): [string, number] {
  const i = ref.lastIndexOf('#')
  return [ref.slice(0, i), Number(ref.slice(i + 1))]
}

function RoutesLayer({ doc, routes, floorId, roomFloor, fs, selGroup, sel, readOnly, part }: {
  doc: PlanDoc; routes: PlanRoutes; floorId: string; roomFloor: Map<string, string>; fs: (px: number) => number
  selGroup: string | null; sel: Sel; readOnly: boolean
  part: 'lines' | 'handles' // линии — под значками точек, коробки и точки трассы — поверх (их таскают)
}) {
  // участки трасс на этом этаже (трасса через стояк приходит с другого этажа)
  const legs: { key: string; net: boolean; group: string; pts: Vec[] }[] = []
  for (const p of doc.points) {
    const r = routes.points[p.id]
    if (!r?.reachable) continue
    const net = POINT_META[p.type].net
    const parts = r.legs?.length ? r.legs : [{ floor: roomFloor.get(p.room) ?? '', path: r.path }]
    parts.forEach((leg, i) => {
      if (leg.floor === floorId && leg.path.length >= 2) legs.push({ key: `${p.id}-${i}`, net, group: r.group ?? '', pts: leg.path })
    })
  }
  // выбранная линия поверх остальных
  legs.sort((a, b) => Number(a.group === selGroup) - Number(b.group === selGroup))
  const s = Math.max(0.14, fs(11))
  const placed: Vec[] = []
  const boxNo = new Map<string, number>()
  const vias = (doc.route_overrides ?? []).flatMap(ov => ov.via.map((v, i) => ({ line: ov.line, i, v })))
    .filter(({ v }) => roomFloor.get(v.room) === floorId)
  if (part === 'lines') return (
    <g className="plan-routes" pointerEvents="none">
        {legs.map(l => {
          const hot = selGroup != null && l.group === selGroup
          return (
            <polyline key={l.key} points={l.pts.map(v => v.join(',')).join(' ')}
              className={`plan-route${l.net ? ' net' : ''}${hot ? ' hot' : ''}${selGroup && !hot ? ' dim' : ''}`}
              strokeWidth={fs(hot ? 3 : 1.6)} />
          )
        })}
    </g>
  )
  return (
    <g className="plan-routes">
      {(routes.boxes ?? []).map(b => {
        const k = boxNo.get(b.group) ?? 0
        boxNo.set(b.group, k + 1)
        if (roomFloor.get(b.room) !== floorId) return null
        // перетаскиваемая коробка: место из правки (до пересчёта трасс) или с сервера
        const ov = getOverride(doc, b.group)?.boxes[k]
        const room = ov ? doc.rooms.find(r => r.id === ov.room) : undefined
        let [x, y] = room && ov!.edge < room.poly.length ? pointOnEdge(room.poly, ov!.edge, ov!.offset) : b.pos
        // коробки разных линий в одной точке (вход в помещение) — рисуем рядом, а не друг на друге
        if (!ov) while (placed.some(q => Math.hypot(q[0] - x, q[1] - y) < s * 1.2)) y += s * 1.6
        placed.push([x, y])
        const ref = `${b.group}#${k}`
        const hot = selGroup != null && b.group === selGroup
        const selected = sel?.kind === 'box' && sel.id === ref
        return (
          <g key={b.id} data-kind={readOnly ? undefined : 'box'} data-id={ref}
            className={`plan-jbox${hot ? ' hot' : ''}${selGroup && !hot ? ' dim' : ''}${ov ? ' manual' : ''}${selected ? ' selected' : ''}`}>
            <rect x={x - s / 2} y={y - s / 2} width={s} height={s} rx={s * 0.15} strokeWidth={fs(selected ? 2.5 : 1.5)} />
            <text x={x + s * 0.75} y={y + s * 0.35} fontSize={fs(11)} strokeWidth={fs(3)}>{b.id}</text>
          </g>
        )
      })}
      {vias.map(({ line, i, v }) => {
        const room = doc.rooms.find(r => r.id === v.room)
        if (!room || v.edge >= room.poly.length) return null
        const [x, y] = pointOnEdge(room.poly, v.edge, v.offset)
        const ref = `${line}#${i}`
        const hot = line === selGroup
        const selected = sel?.kind === 'via' && sel.id === ref
        const d = Math.max(0.1, fs(7))
        return (
          <g key={ref} data-kind={readOnly ? undefined : 'via'} data-id={ref}
            className={`plan-via${hot ? ' hot' : ''}${selGroup && !hot ? ' dim' : ''}${selected ? ' selected' : ''}`}>
            <path d={`M ${x} ${y - d} L ${x + d} ${y} L ${x} ${y + d} L ${x - d} ${y} Z`} strokeWidth={fs(1.5)} />
            {hot && <text x={x + d * 1.4} y={y - d * 0.8} fontSize={fs(10)} strokeWidth={fs(3)}>{i + 1}</text>}
          </g>
        )
      })}
    </g>
  )
}

function RouteEditPanel({ line, doc, routes, readOnly, adding, selKind, onAddVia, onStopVia, onReset, onDeleteSel }: {
  line: string; doc: PlanDoc; routes: PlanRoutes; readOnly: boolean; adding: boolean; selKind: string | null
  onAddVia: () => void; onStopVia: () => void; onReset: () => void; onDeleteSel: () => void
}) {
  const ov = getOverride(doc, line)
  const pts = Object.values(routes.points).filter(r => r.group === line && r.reachable)
  const total = pts.reduce((s, r) => s + (r.length ?? 0), 0)
  const floors = pts.find(r => (r.floors?.length ?? 0) > 1)?.floors
  const boxes = (routes.boxes ?? []).filter(b => b.group === line)
  const fname = (id: string) => doc.floors.find(f => f.id === id)?.name ?? id
  return (
    <div className="plan-panel-body plan-route-edit">
      <h3>{t('Трасса линии')}</h3>
      <div className="plan-summary-row"><span>{t('Кабель линии')}</span><b>{fmtM(total)} {t('м')}</b></div>
      {boxes.length > 0 && <div className="plan-summary-row"><span>{t('Коробки')}</span><b>{boxes.map(b => b.id).join(', ')}</b></div>}
      {floors && <div className="plan-summary-row"><span>{t('Через стояк')}</span><b>{floors.map(fname).join(' → ')}</b></div>}
      {ov && <p className="plan-muted-note">{t('Трасса поправлена вручную: точек трассы —')} {ov.via.length}{ov.boxes.some(Boolean) ? t(', коробки перенесены') : ''}.</p>}
      {!readOnly && (
        <>
          <p className="plan-muted-note">
            {t('Ромбики — точки, через которые кабель обязан пройти; их и коробки можно перетаскивать. Длины пересчитаются после сохранения.')}
          </p>
          <div className="plan-route-actions">
            {adding
              ? <button type="button" className="btn btn-primary btn-sm" onClick={onStopVia}>{t('Готово')}</button>
              : <button type="button" className="btn btn-secondary btn-sm" onClick={onAddVia}>{t('+ Точка трассы')}</button>}
            {(selKind === 'via' || selKind === 'box') && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={onDeleteSel}>
                {selKind === 'via' ? t('Убрать точку') : t('Коробку на место')}
              </button>
            )}
            {ov && <button type="button" className="btn btn-secondary btn-sm" onClick={onReset}>{t('Сбросить трассу')}</button>}
          </div>
        </>
      )}
    </div>
  )
}

function RiserPanel({ riser, doc, readOnly, onChange, onDelete }: {
  riser: PlanRiser; doc: PlanDoc; readOnly: boolean; onChange: (d: PlanDoc) => void; onDelete: () => void
}) {
  const set = (patch: Partial<PlanRiser>) => onChange({ ...doc, risers: (doc.risers ?? []).map(r => (r.id === riser.id ? { ...r, ...patch } : r)) })
  const floors = [...doc.floors].sort((a, b) => a.elevation - b.elevation)
  return (
    <div className="plan-panel-body">
      <h3>{riser.name}</h3>
      <TextField label={t('Название')} value={riser.name} disabled={readOnly}
        onCommit={v => v.trim() && set({ name: v.trim().slice(0, 60) })} />
      <p className="plan-muted-note">
        {t('Стояк есть на всех этажах в одном месте. Кабель между этажами идёт по нему: подъём по разнице отметок этажей плюс подход от стены к стояку.')}
      </p>
      {floors.map(f => (
        <NumField key={f.id} label={t('{v0} — отметка пола', { v0: f.name })} value={f.elevation} min={-50} max={500} disabled={readOnly}
          onCommit={v => onChange({ ...doc, floors: doc.floors.map(x => (x.id === f.id ? { ...x, elevation: v } : x)) })} />
      ))}
      {!readOnly && <button type="button" className="btn btn-danger btn-sm" onClick={onDelete}>{t('Удалить стояк')}</button>}
    </div>
  )
}

function RoutesSummary({ doc, routes }: { doc: PlanDoc; routes: PlanRoutes | null }) {
  if (!routes || doc.points.length === 0) return null
  let power = 0, net = 0, missing = 0
  const lines = new Set<string>()
  for (const p of doc.points) {
    const r = routes.points[p.id]
    if (!r) continue
    if (!r.reachable || r.length == null) { missing++; continue }
    if (POINT_META[p.type].net) net += r.length
    else power += r.length
    if (r.group) lines.add(r.group)
  }
  const hasPanel = doc.points.some(p => p.type === 'panel')
  return (
    <div className="plan-panel-body plan-routes-summary">
      <h3>{t('Трассы')}</h3>
      {!hasPanel && <p className="plan-route-info warn">{t('Поставьте щит на план — от него считаются трассы и длины кабеля.')}</p>}
      <div className="plan-summary-row"><span>{t('Силовой кабель')}</span><b>{fmtM(power)} {t('м')}</b></div>
      <div className="plan-summary-row"><span>{t('Слаботочный кабель')}</span><b>{fmtM(net)} {t('м')}</b></div>
      <div className="plan-summary-row"><span>{t('Линий')}</span><b>{lines.size}</b></div>
      <div className="plan-summary-row"><span>{t('Распаечных коробок')}</span><b>{routes.boxes?.length ?? 0}</b></div>
      {missing > 0 && <p className="plan-muted-note">{t('Без трассы:')} {missing} {t('— для них длина типовая.')}</p>}
      <p className="plan-muted-note">{t('Длины уже в смете. Длину точки можно поправить в «Комнатах» — тогда она не пересчитывается.')}</p>
    </div>
  )
}

// ── фигуры ───────────────────────────────────────────────────────────────────

function OpeningShape({ o, room, selected }: { o: PlanOpening; room: PlanRoom; selected: boolean }) {
  const info = edgeInfo(room.poly, o.edge)
  const p1 = pointOnEdge(room.poly, o.edge, o.offset)
  const p2 = pointOnEdge(room.poly, o.edge, o.offset + o.width)
  const tt = room.wall
  const n = info.normal
  const cls = `plan-opening ${o.kind}${selected ? ' selected' : ''}`
  const line = (a: Vec, b: Vec, k: string, extra?: string) => (
    <line key={k} x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} className={extra} />
  )
  const shift = (p: Vec, k: number): Vec => [p[0] + n[0] * k, p[1] + n[1] * k]
  let body: ReactNode = null
  if (o.kind === 'door') {
    const hinge = o.hinge_end ? p2 : p1
    const free = o.hinge_end ? p1 : p2
    const leafEnd: Vec = [hinge[0] + n[0] * o.width, hinge[1] + n[1] * o.width]
    const sweep = (o.hinge_end ? 1 : 0) ^ (signOf(info.dir, n) > 0 ? 0 : 1)
    body = (
      <>
        {line(hinge, leafEnd, 'leaf', 'plan-door-leaf')}
        <path className="plan-door-swing" d={`M ${leafEnd[0]} ${leafEnd[1]} A ${o.width} ${o.width} 0 0 ${sweep} ${free[0]} ${free[1]}`} />
      </>
    )
  } else if (o.kind === 'window') {
    body = (
      <>
        {line(shift(p1, -tt / 4), shift(p2, -tt / 4), 'w1', 'plan-window-line')}
        {line(shift(p1, tt / 4), shift(p2, tt / 4), 'w2', 'plan-window-line')}
      </>
    )
  }
  return (
    <g data-kind="opening" data-id={o.id} className={cls}>
      <line x1={p1[0]} y1={p1[1]} x2={p2[0]} y2={p2[1]} strokeWidth={tt + 0.03} className="plan-opening-gap" />
      <line x1={p1[0]} y1={p1[1]} x2={p2[0]} y2={p2[1]} strokeWidth={Math.max(tt, 0.3)} className="plan-hit-line" />
      {body}
    </g>
  )
}

/** Знак поворота от направления стены к нормали (для стороны дуги двери) */
function signOf(dir: Vec, n: Vec): number {
  return dir[0] * n[1] - dir[1] * n[0]
}

function DimLine({ a, b, n, off, fs, label }: { a: Vec; b: Vec; n: Vec; off: number; fs: (x: number) => number; label?: string }) {
  const len = Math.hypot(b[0] - a[0], b[1] - a[1])
  if (len < 0.02) return null
  const A: Vec = [a[0] + n[0] * off, a[1] + n[1] * off]
  const B: Vec = [b[0] + n[0] * off, b[1] + n[1] * off]
  const mid: Vec = [(A[0] + B[0]) / 2 + n[0] * fs(9), (A[1] + B[1]) / 2 + n[1] * fs(9)]
  let ang = (Math.atan2(B[1] - A[1], B[0] - A[0]) * 180) / Math.PI
  if (ang > 90) ang -= 180
  if (ang < -90) ang += 180
  const tick = fs(4)
  return (
    <g className="plan-dim" pointerEvents="none">
      <line x1={A[0]} y1={A[1]} x2={B[0]} y2={B[1]} />
      <line x1={A[0] - n[0] * tick} y1={A[1] - n[1] * tick} x2={A[0] + n[0] * tick} y2={A[1] + n[1] * tick} />
      <line x1={B[0] - n[0] * tick} y1={B[1] - n[1] * tick} x2={B[0] + n[0] * tick} y2={B[1] + n[1] * tick} />
      <text x={mid[0]} y={mid[1]} fontSize={fs(11.5)} textAnchor="middle" dominantBaseline="middle"
        transform={`rotate(${ang} ${mid[0]} ${mid[1]})`} className="plan-dim-text" strokeWidth={fs(3)}>{label ?? fmtM(len)}</text>
    </g>
  )
}

function RoomDims({ room, fs }: { room: PlanRoom; fs: (x: number) => number }) {
  return (
    <>
      {room.poly.map((_, i) => {
        const e = edgeInfo(room.poly, i)
        const out: Vec = [-e.normal[0], -e.normal[1]]
        return <DimLine key={i} a={e.a} b={e.b} n={out} off={room.wall / 2 + fs(14)} fs={fs} />
      })}
    </>
  )
}

function PointDims({ doc, p, fs }: { doc: PlanDoc; p: PlanPoint; fs: (x: number) => number }) {
  const room = doc.rooms.find(r => r.id === p.room)
  if (!room) return null
  if (p.mount === 'ceiling') {
    const b = bbox(room.poly)
    const x = p.x ?? 0, y = p.y ?? 0
    return (
      <>
        <DimLine a={[b.x0, y]} b={[x, y]} n={[0, -1]} off={0} fs={fs} />
        <DimLine a={[x, b.y0]} b={[x, y]} n={[1, 0]} off={0} fs={fs} />
      </>
    )
  }
  const edge = p.edge ?? 0
  const e = edgeInfo(room.poly, edge)
  const pos = pointOnEdge(room.poly, edge, p.offset ?? 0)
  const n = e.normal
  const off = room.wall / 2 + fs(26)
  return (
    <>
      <DimLine a={e.a} b={pos} n={n} off={off} fs={fs} />
      <DimLine a={pos} b={e.b} n={n} off={off} fs={fs} />
    </>
  )
}

function OpeningDims({ doc, o, fs }: { doc: PlanDoc; o: PlanOpening; fs: (x: number) => number }) {
  const room = doc.rooms.find(r => r.id === o.room)
  if (!room) return null
  const e = edgeInfo(room.poly, o.edge)
  const p1 = pointOnEdge(room.poly, o.edge, o.offset)
  const p2 = pointOnEdge(room.poly, o.edge, o.offset + o.width)
  const out: Vec = [-e.normal[0], -e.normal[1]]
  const off = room.wall / 2 + fs(14)
  return (
    <>
      <DimLine a={e.a} b={p1} n={out} off={off} fs={fs} />
      <DimLine a={p1} b={p2} n={out} off={off} fs={fs} />
      <DimLine a={p2} b={e.b} n={out} off={off} fs={fs} />
    </>
  )
}

function SymbolIcon({ type }: { type: PlanPointType }) {
  return (
    <svg className="plan-symbol-icon" viewBox="-0.19 -0.15 0.38 0.38" aria-hidden="true">
      <PlanSymbol type={type} x={0} y={POINT_META[type].mount === 'ceiling' ? 0.04 : -0.06} size={0.28} />
    </svg>
  )
}

function IconCursor() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
      <path d="M5 3l14 8-6 1.5L10 19z" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" />
    </svg>
  )
}

// ── поля ─────────────────────────────────────────────────────────────────────

function NumField({ label, value, onCommit, min = 0, max = 1000, disabled, unit = t('м'), hint }: {
  label: string; value: number; onCommit: (v: number) => void; min?: number; max?: number
  disabled?: boolean; unit?: string; hint?: string
}) {
  const shown = unit === 'м' ? fmtM(value) : String(value)
  const [text, setText] = useState(shown)
  const [focus, setFocus] = useState(false)
  const [bad, setBad] = useState(false)
  useEffect(() => { if (!focus) setText(shown) }, [shown, focus])
  const apply = () => {
    const v = unit === 'м' ? parseLen(text) : Number(text.replace(',', '.'))
    if (!Number.isFinite(v) || v < min - 1e-9 || v > max + 1e-9) { setBad(true); return }
    setBad(false)
    if (Math.abs(v - value) > 1e-6) onCommit(unit === 'м' ? r3(v) : Math.round(v))
  }
  return (
    <label className={`plan-field${bad ? ' bad' : ''}`}>
      <span>{label}</span>
      <span className="plan-field-input">
        <input inputMode="decimal" value={text} disabled={disabled}
          onFocus={() => setFocus(true)}
          onBlur={() => { setFocus(false); apply() }}
          onChange={e => { setText(e.target.value); setBad(false) }}
          onKeyDown={e => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur() }} />
        <em>{unit}</em>
      </span>
      {bad && <small>{t('Допустимо')} {unit === 'м' ? `${fmtM(min)}–${fmtM(max)}` : `${min}–${max}`}</small>}
      {hint && !bad && <small className="plan-field-hint">{hint}</small>}
    </label>
  )
}

function TextField({ label, value, onCommit, disabled, list, placeholder }: {
  label: string; value: string; onCommit: (v: string) => void; disabled?: boolean; list?: string; placeholder?: string
}) {
  const [text, setText] = useState(value)
  const [focus, setFocus] = useState(false)
  useEffect(() => { if (!focus) setText(value) }, [value, focus])
  return (
    <label className="plan-field">
      <span>{label}</span>
      <input value={text} disabled={disabled} list={list} placeholder={placeholder} maxLength={255}
        onFocus={() => setFocus(true)}
        onBlur={() => { setFocus(false); if (text !== value) onCommit(text) }}
        onChange={e => setText(e.target.value)}
        onKeyDown={e => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur() }} />
    </label>
  )
}

// ── панели свойств ──────────────────────────────────────────────────────────

interface PanelProps { doc: PlanDoc; readOnly: boolean; onChange: (next: PlanDoc) => void; onDelete: () => void }

function RoomPanel({ room, doc, readOnly, onChange, onDelete }: PanelProps & { room: PlanRoom }) {
  const set = (patch: Partial<PlanRoom>) => {
    const next = { ...doc, rooms: doc.rooms.map(r => (r.id === room.id ? { ...r, ...patch } : r)) }
    onChange(clampAttachments(next, room.id))
  }
  const rect = isAxisRect(room.poly)
  const b = bbox(room.poly)
  const resize = (w: number, h: number) => {
    const poly = room.poly.map(([x, y]) => [
      r3(Math.abs(x - b.x1) < 1e-6 ? b.x0 + w : x),
      r3(Math.abs(y - b.y1) < 1e-6 ? b.y0 + h : y),
    ] as Vec)
    onChange(clampAttachments({ ...doc, rooms: doc.rooms.map(r => (r.id === room.id ? { ...r, poly } : r)) }, room.id))
  }
  const perim = room.poly.reduce((s, _, i) => s + edgeLength(room.poly, i), 0)
  const pts = doc.points.filter(p => p.room === room.id)
  const minHeight = Math.max(
    1.5,
    ...doc.openings.filter(o => o.room === room.id).map(o => o.sill + o.height),
    ...pts.filter(p => p.mount === 'wall').map(p => p.z),
  )
  return (
    <div className="plan-panel-body">
      <h3>{t('Помещение')}</h3>
      <TextField label={t('Название')} value={room.name} list="plan-room-names" disabled={readOnly}
        onCommit={v => v.trim() && set({ name: v.trim() })} />
      <datalist id="plan-room-names">{ROOM_NAME_HINTS.map(n => <option key={n} value={n} />)}</datalist>
      {rect && (
        <div className="plan-field-row">
          <NumField label={t('Ширина')} value={r3(b.x1 - b.x0)} min={0.5} max={200} disabled={readOnly} onCommit={w => resize(w, b.y1 - b.y0)} />
          <NumField label={t('Длина')} value={r3(b.y1 - b.y0)} min={0.5} max={200} disabled={readOnly} onCommit={h => resize(b.x1 - b.x0, h)} />
        </div>
      )}
      <div className="plan-field-row">
        <NumField label={t('Высота потолка')} value={room.height} min={minHeight} max={12} disabled={readOnly} onCommit={v => set({ height: v })} />
        <NumField label={t('Толщина стен')} value={room.wall} min={0.03} max={1} disabled={readOnly} onCommit={v => set({ wall: v })} />
      </div>
      <dl className="plan-facts">
        <div><dt>{t('Площадь')}</dt><dd>{fmtM(polygonArea(room.poly))} {t('м²')}</dd></div>
        <div><dt>{t('Периметр')}</dt><dd>{fmtM(perim)} {t('м')}</dd></div>
        <div><dt>{t('Точек')}</dt><dd>{pts.reduce((s, p) => s + p.qty, 0)}</dd></div>
      </dl>
      {!rect && (
        <div className="plan-walls-list">
          {room.poly.map((_, i) => <span key={i}>{t('Стена')} {i + 1}: {fmtM(edgeLength(room.poly, i))} {t('м')}</span>)}
        </div>
      )}
      {!readOnly && (
        <p className="plan-panel-hint">{t('Тяните углы, чтобы изменить форму; кружок в середине стены добавляет угол. Само помещение перемещается перетаскиванием и прилипает к соседним.')}</p>
      )}
      {!readOnly && <button type="button" className="btn btn-danger btn-sm" onClick={onDelete}>{t('Удалить помещение')}</button>}
    </div>
  )
}

function OpeningPanel({ o, doc, readOnly, onChange, onDelete }: PanelProps & { o: PlanOpening }) {
  const room = doc.rooms.find(r => r.id === o.room)
  if (!room) return null
  const len = edgeLength(room.poly, o.edge)
  const set = (patch: Partial<PlanOpening>) => {
    onChange({ ...doc, openings: doc.openings.map(x => (x.id === o.id ? { ...x, ...patch } : x)) })
  }
  return (
    <div className="plan-panel-body">
      <h3>{OPENING_LABELS[o.kind]} · {room.name}</h3>
      <label className="plan-field">
        <span>{t('Вид')}</span>
        <select value={o.kind} disabled={readOnly} onChange={e => {
          const kind = e.target.value as PlanOpening['kind']
          set(kind === 'window' ? { kind, sill: Math.min(Math.max(o.sill, 0.9), room.height - o.height) } : { kind, sill: 0 })
        }}>
          {(Object.keys(OPENING_LABELS) as PlanOpening['kind'][]).map(k => <option key={k} value={k}>{OPENING_LABELS[k]}</option>)}
        </select>
      </label>
      <div className="plan-field-row">
        <NumField label={t('Ширина')} value={o.width} min={0.2} max={Math.min(6, len - o.offset)} disabled={readOnly} onCommit={v => set({ width: v })} />
        <NumField label={t('Высота')} value={o.height} min={0.2} max={room.height - o.sill} disabled={readOnly} onCommit={v => set({ height: v })} />
      </div>
      <div className="plan-field-row">
        <NumField label={t('От угла (начало)')} value={o.offset} min={0} max={len - o.width} disabled={readOnly} onCommit={v => set({ offset: v })} />
        <NumField label={t('До угла (конец)')} value={r3(len - o.offset - o.width)} min={0} max={len - o.width} disabled={readOnly}
          onCommit={v => set({ offset: r3(len - o.width - v) })} />
      </div>
      {o.kind === 'window' && (
        <NumField label={t('Низ окна от пола')} value={o.sill} min={0} max={room.height - o.height} disabled={readOnly} onCommit={v => set({ sill: v })} />
      )}
      {o.kind === 'door' && !readOnly && (
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => set({ hinge_end: !o.hinge_end })}>{t('Петли на другую сторону')}</button>
      )}
      <p className="plan-panel-hint">{t('Стена')} {o.edge + 1}{t(', длина')} {fmtM(len)} {t('м. Размеры на плане — от углов до краёв проёма.')}</p>
      {!readOnly && <button type="button" className="btn btn-danger btn-sm" onClick={onDelete}>{t('Удалить')}</button>}
    </div>
  )
}

function PointPanel({ p, doc, readOnly, onChange, onDelete, route, routesStale }: PanelProps & {
  p: PlanPoint; route: PointRoute | null; routesStale: boolean
}) {
  const room = doc.rooms.find(r => r.id === p.room)
  if (!room) return null
  const meta = POINT_META[p.type]
  const set = (patch: Partial<PlanPoint>) => {
    onChange({ ...doc, points: doc.points.map(x => (x.id === p.id ? { ...x, ...patch } : x)) })
  }
  const changeType = (type: PlanPointType) => {
    const m = POINT_META[type]
    if (m.mount === p.mount) { set({ type, power_w: p.power_w || m.power }); return }
    if (m.mount === 'ceiling') {
      const c = centroid(room.poly)
      set({ type, mount: 'ceiling', edge: null, offset: null, x: r3(c[0]), y: r3(c[1]), z: room.height, power_w: m.power })
    } else {
      const hit = nearestEdge(room.poly, [p.x ?? 0, p.y ?? 0])
      set({ type, mount: 'wall', edge: hit.edge, offset: r3(hit.offset), x: null, y: null, z: Math.min(m.z, room.height), power_w: m.power })
    }
  }
  const len = p.mount === 'wall' ? edgeLength(room.poly, p.edge ?? 0) : 0
  const near = nearestOpeningEdge(doc, p)
  const b = bbox(room.poly)
  const isPanel = p.type === 'panel' || p.type === 'panel_weak'
  return (
    <div className="plan-panel-body">
      <h3>{pointLabel(p)} · {room.name}</h3>
      {!(p.type === 'panel' || p.type === 'panel_weak') && route && (
        <div className={`plan-route-info${route.reachable ? '' : ' warn'}`}>
          {route.reachable && route.length != null
            ? <>{t('Кабель по трассе:')} <b>{fmtM(route.length)} {t('м')}</b>{route.box ? <> {t('· коробка')} <b>{route.box}</b></> : null}{routesStale ? t(' (обновится после сохранения)') : ''}</>
            : route.reason === 'no_panel'
              ? t('Нет {v0} на плане — длина кабеля типовая', { v0: POINT_META[p.type].net ? 'слаботочного шкафа или щита' : 'щита' })
              : t('Нет пути от щита: другой этаж без стояка (инструмент «Стояк») или помещение без проёмов и общих стен — длина кабеля типовая')}
        </div>
      )}
      <label className="plan-field">
        <span>{t('Вид точки')}</span>
        <select value={p.type} disabled={readOnly} onChange={e => changeType(e.target.value as PlanPointType)}>
          <optgroup label={t('Электрика')}>{POWER_POINT_TYPES.map(tt => <option key={tt} value={tt}>{POINT_META[tt].label}</option>)}</optgroup>
          <optgroup label={t('Слаботочка')}>{NET_POINT_TYPES.map(tt => <option key={tt} value={tt}>{POINT_META[tt].label}</option>)}</optgroup>
        </select>
      </label>
      <TextField label={t('Подпись')} value={p.name ?? ''} placeholder={meta.label} disabled={readOnly}
        onCommit={v => set({ name: v.trim() || null })} />
      {!meta.net && !isPanel && p.type !== 'switch' && (
        <div className="plan-field-row">
          <NumField label={t('Мощность')} unit={t('Вт')} value={p.power_w} min={0} max={200000} disabled={readOnly} onCommit={v => set({ power_w: v })} />
          <NumField label={t('Кол-во')} unit={t('шт')} value={p.qty} min={1} max={100} disabled={readOnly} onCommit={v => set({ qty: v })} />
        </div>
      )}
      <NumField label={p.mount === 'ceiling' ? t('Высота установки') : t('Высота от пола (центр)')} value={p.z} min={0} max={room.height}
        disabled={readOnly} onCommit={v => set({ z: v })} />
      {p.mount === 'wall' ? (
        <>
          <div className="plan-field-row">
            <NumField label={t('От угла (начало)')} value={p.offset ?? 0} min={0} max={len} disabled={readOnly} onCommit={v => set({ offset: v })} />
            <NumField label={t('До угла (конец)')} value={r3(len - (p.offset ?? 0))} min={0} max={len} disabled={readOnly}
              onCommit={v => set({ offset: r3(len - v) })} />
          </div>
          {near && (
            <NumField
              label={t('До {v0}', { v0: near.opening.kind === 'window' ? 'окна' : near.opening.kind === 'door' ? 'двери' : 'проёма' })}
              value={r3(near.dist)} min={0} max={len} disabled={readOnly}
              hint={t('от края проёма до центра изделия')}
              onCommit={v => {
                const off = near.side === 'after' ? near.opening.offset + near.opening.width + v : near.opening.offset - v
                if (off >= 0 && off <= len) set({ offset: r3(off) })
              }} />
          )}
          <p className="plan-panel-hint">{t('Стена')} {(p.edge ?? 0) + 1}{t(', длина')} {fmtM(len)} {t('м. Перетащите значок вдоль стены или на другую стену.')}</p>
        </>
      ) : (
        <div className="plan-field-row">
          <NumField label={t('От левой стены')} value={r3((p.x ?? 0) - b.x0)} min={0} max={b.x1 - b.x0} disabled={readOnly}
            onCommit={v => { const x = r3(b.x0 + v); if (pointInPolygon([x, p.y ?? 0], room.poly)) set({ x }) }} />
          <NumField label={t('От верхней стены')} value={r3((p.y ?? 0) - b.y0)} min={0} max={b.y1 - b.y0} disabled={readOnly}
            onCommit={v => { const y = r3(b.y0 + v); if (pointInPolygon([p.x ?? 0, y], room.poly)) set({ y }) }} />
        </div>
      )}
      {!readOnly && <button type="button" className="btn btn-danger btn-sm" onClick={onDelete}>{t('Удалить точку')}</button>}
    </div>
  )
}

function OverviewPanel({ doc, floorId, readOnly, onSelectRoom, onAddRect, onChange, onDeleteFloor }: {
  doc: PlanDoc; floorId: string; readOnly: boolean
  onSelectRoom: (id: string) => void
  onAddRect: (w: number, h: number) => void
  onChange: (next: PlanDoc) => void
  onDeleteFloor: () => void
}) {
  const [w, setW] = useState('4')
  const [h, setH] = useState('3')
  const floor = doc.floors.find(f => f.id === floorId)
  const rooms = doc.rooms.filter(r => r.floor === floorId)
  const roomIds = new Set(rooms.map(r => r.id))
  const pts = doc.points.filter(p => roomIds.has(p.room))
  const area = rooms.reduce((s, r) => s + polygonArea(r.poly), 0)
  const add = () => {
    const ww = parseLen(w), hh = parseLen(h)
    if (ww >= 0.5 && hh >= 0.5 && ww <= 200 && hh <= 200) onAddRect(r3(ww), r3(hh))
  }
  return (
    <div className="plan-panel-body">
      {floor && (
        <TextField label={t('Этаж')} value={floor.name} disabled={readOnly}
          onCommit={v => v.trim() && onChange({ ...doc, floors: doc.floors.map(f => (f.id === floorId ? { ...f, name: v.trim().slice(0, 60) } : f)) })} />
      )}
      {!readOnly && (
        <div className="plan-quick-room">
          <span>{t('Помещение по размерам')}</span>
          <div className="plan-quick-row">
            <input inputMode="decimal" value={w} onChange={e => setW(e.target.value)} aria-label={t('Ширина, м')} />
            <b>×</b>
            <input inputMode="decimal" value={h} onChange={e => setH(e.target.value)} aria-label={t('Длина, м')} onKeyDown={e => e.key === 'Enter' && add()} />
            <button type="button" className="btn btn-primary btn-sm" onClick={add}>{t('Добавить')}</button>
          </div>
          <small>{t('Встанет справа от остальных — потом перетащите на место, стены прилипнут.')}</small>
        </div>
      )}
      <dl className="plan-facts">
        <div><dt>{t('Помещений')}</dt><dd>{rooms.length}</dd></div>
        <div><dt>{t('Площадь')}</dt><dd>{fmtM(area)} {t('м²')}</dd></div>
        <div><dt>{t('Точек')}</dt><dd>{pts.reduce((s, p) => s + p.qty, 0)}</dd></div>
      </dl>
      {rooms.length > 0 && (
        <ul className="plan-room-list">
          {rooms.map(r => (
            <li key={r.id}>
              <button type="button" onClick={() => onSelectRoom(r.id)}>
                <span>{r.name}</span><em>{fmtM(polygonArea(r.poly))} {t('м²')}</em>
              </button>
            </li>
          ))}
        </ul>
      )}
      {!readOnly && doc.floors.length > 1 && rooms.length === 0 && (
        <button type="button" className="btn btn-danger btn-sm" onClick={onDeleteFloor}>{t('Удалить пустой этаж')}</button>
      )}
      {!readOnly && (
        <p className="plan-panel-hint">
          {t('Точки ставятся тычком у стены: значок прилипает к ближайшей стене, высоту и отступы задайте справа. Светильники и Wi-Fi — на потолок. Всё, что на плане, само попадает в таблицу «Комнаты» и в расчёт.')}
        </p>
      )}
    </div>
  )
}
