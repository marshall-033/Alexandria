import { t } from '../../i18n'
// Модель плана объекта (версия 1) — зеркало backend/app/schemas/plan.py.
// Метры, X вправо, Y вниз. Рёбра контура помещения — его стены: ребро i идёт от вершины i к i+1.
import type { PlanPointType } from './PlanSymbols'

export type { PlanPointType }
export type Vec = [number, number]

export interface PlanFloor { id: string; name: string; elevation: number }
export interface PlanRoom { id: string; floor: string; name: string; height: number; wall: number; poly: Vec[] }
export interface PlanOpening {
  id: string; room: string; kind: 'door' | 'window' | 'opening'
  edge: number; offset: number; width: number; height: number; sill: number; hinge_end?: boolean
}
export interface PlanPoint {
  id: string; room: string; type: PlanPointType
  name?: string | null; power_w: number; qty: number
  mount: 'wall' | 'ceiling'
  edge?: number | null; offset?: number | null
  z: number; x?: number | null; y?: number | null
  note?: string | null
}
/** Стояк: вертикальный канал между этажами, одна точка в плане — есть на всех этажах */
export interface PlanRiser { id: string; name: string; x: number; y: number }
/** Место на стене: помещение, ребро, отступ от начала ребра */
export interface WallPos { room: string; edge: number; offset: number }
/** Ручная правка трассы линии: точки, через которые она обязана пройти, и места коробок */
export interface RouteOverride { line: string; via: WallPos[]; boxes: (WallPos | null)[] }
export interface PlanDoc {
  version: 1; floors: PlanFloor[]; rooms: PlanRoom[]; openings: PlanOpening[]; points: PlanPoint[]
  risers?: PlanRiser[]; route_overrides?: RouteOverride[]
}
export interface PlanState {
  project_id: number; rev: number; data: PlanDoc
  rooms_map: Record<string, number>; points_map: Record<string, number>; updated_at?: string | null
}

/** Трасса кабеля точки от щита (GET /projects/:id/plan/routes) */
export interface PointRoute {
  reachable: boolean
  length: number | null // м, уже на всё количество
  group: string | null // линия: «r1:socket», «r1:light», «net:p5»…
  path: Vec[]
  reason: 'no_panel' | 'unreachable' | null
  box: string | null // распаечная коробка «РК-n»
  floors?: string[] // этажи, по которым идёт трасса (через стояки), по порядку
  legs?: { floor: string; path: Vec[] }[] // ломаная трассы по этажам
  manual?: boolean // трасса линии поправлена вручную
}
/** Распаечная коробка: на стене в зоне под потолком, от неё — точки линии */
export interface JunctionBox { id: string; room: string; group: string; z: number; pos: Vec; points: string[]; manual?: boolean }
export interface PlanRoutes { rev: number; points: Record<string, PointRoute>; boxes: JunctionBox[] }

export interface PointMeta {
  label: string; mount: 'wall' | 'ceiling'; z: number; power: number; net: boolean
}

export const POINT_META: Record<PlanPointType, PointMeta> = {
  outlet: { label: t('Розетка'), mount: 'wall', z: 0.3, power: 350, net: false },
  outlet_double: { label: t('Розетка двойная'), mount: 'wall', z: 0.3, power: 700, net: false },
  switch: { label: t('Выключатель'), mount: 'wall', z: 0.9, power: 0, net: false },
  light: { label: t('Светильник'), mount: 'ceiling', z: 2.7, power: 60, net: false },
  appliance: { label: t('Техника (отдельная линия)'), mount: 'wall', z: 0.6, power: 2000, net: false },
  panel: { label: t('Щит'), mount: 'wall', z: 1.6, power: 0, net: false },
  lan: { label: t('Розетка RJ-45'), mount: 'wall', z: 0.3, power: 0, net: true },
  camera: { label: t('IP-камера'), mount: 'wall', z: 2.5, power: 0, net: true },
  wifi: { label: t('Точка Wi-Fi'), mount: 'ceiling', z: 2.7, power: 0, net: true },
  access: { label: t('СКУД (дверь)'), mount: 'wall', z: 1.0, power: 0, net: true },
  panel_weak: { label: t('Слаботочный шкаф'), mount: 'wall', z: 1.5, power: 0, net: true },
}

export const POWER_POINT_TYPES: PlanPointType[] = ['outlet', 'outlet_double', 'switch', 'light', 'appliance', 'panel']
export const NET_POINT_TYPES: PlanPointType[] = ['lan', 'wifi', 'camera', 'access', 'panel_weak']

export const ROOM_NAME_HINTS = [
  'Прихожая', 'Коридор', 'Кухня', 'Кухня-гостиная', 'Гостиная', 'Спальня', 'Детская', 'Кабинет',
  'Санузел', 'Ванная', 'Туалет', 'Гардероб', 'Кладовая', 'Балкон', 'Лоджия', 'Котельная',
  'Серверная', 'Офис', 'Переговорная', 'Холл', 'Склад', 'Тамбур',
]

export const OPENING_LABELS: Record<PlanOpening['kind'], string> = {
  door: 'Дверь', window: 'Окно', opening: 'Проём',
}

export function emptyDoc(): PlanDoc {
  return { version: 1, floors: [{ id: 'f1', name: 'Этаж 1', elevation: 0 }], rooms: [], openings: [], points: [] }
}

export function newId(prefix: string): string {
  const rnd = Math.random().toString(36).slice(2, 10)
  return `${prefix}_${Date.now().toString(36).slice(-4)}${rnd}`
}

// ── числа ─────────────────────────────────────────────────────────────────────

export const round = (v: number, step = 0.01) => Math.round(v / step) * step
export const r3 = (v: number) => Math.round(v * 1000) / 1000
export const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))

/** «4,2» / «4.2» / «420 см» / «4200мм» → метры (NaN, если не число) */
export function parseLen(raw: string): number {
  const s = raw.trim().toLowerCase().replace(',', '.').replace(/\s+/g, '')
  const m = s.match(/^(-?\d+(?:\.\d+)?)(мм|mm|см|cm|м|m)?$/)
  if (!m) return NaN
  const v = Number(m[1])
  if (m[2] === 'мм' || m[2] === 'mm') return v / 1000
  if (m[2] === 'см' || m[2] === 'cm') return v / 100
  return v
}

export const fmtM = (v: number) => (Math.round(v * 100) / 100).toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

// ── геометрия ─────────────────────────────────────────────────────────────────

export function signedArea(poly: Vec[]): number {
  let s = 0
  for (let i = 0; i < poly.length; i++) {
    const [x1, y1] = poly[i]
    const [x2, y2] = poly[(i + 1) % poly.length]
    s += x1 * y2 - x2 * y1
  }
  return s / 2
}

export const polygonArea = (poly: Vec[]) => Math.abs(signedArea(poly))

export function centroid(poly: Vec[]): Vec {
  const a = signedArea(poly)
  if (Math.abs(a) < 1e-9) {
    const n = poly.length
    return [poly.reduce((s, p) => s + p[0], 0) / n, poly.reduce((s, p) => s + p[1], 0) / n]
  }
  let cx = 0
  let cy = 0
  for (let i = 0; i < poly.length; i++) {
    const [x1, y1] = poly[i]
    const [x2, y2] = poly[(i + 1) % poly.length]
    const f = x1 * y2 - x2 * y1
    cx += (x1 + x2) * f
    cy += (y1 + y2) * f
  }
  return [cx / (6 * a), cy / (6 * a)]
}

export function pointInPolygon([x, y]: Vec, poly: Vec[]): boolean {
  let inside = false
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i]
    const [xj, yj] = poly[j]
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside
  }
  return inside
}

export interface EdgeInfo { a: Vec; b: Vec; len: number; dir: Vec; normal: Vec }

/** Ребро i: начало, конец, длина, единичное направление и нормаль внутрь помещения */
export function edgeInfo(poly: Vec[], i: number): EdgeInfo {
  const a = poly[i]
  const b = poly[(i + 1) % poly.length]
  const dx = b[0] - a[0]
  const dy = b[1] - a[1]
  const len = Math.hypot(dx, dy) || 1e-9
  const dir: Vec = [dx / len, dy / len]
  // при Y вниз и положительной «экранной» площади обход — по часовой: внутрь смотрит (-dy, dx)
  const s = signedArea(poly) >= 0 ? 1 : -1
  const normal: Vec = [-dir[1] * s, dir[0] * s]
  return { a, b, len, dir, normal }
}

export function edgeLength(poly: Vec[], i: number): number {
  return edgeInfo(poly, i).len
}

export function pointOnEdge(poly: Vec[], edge: number, offset: number): Vec {
  const { a, dir } = edgeInfo(poly, edge)
  return [a[0] + dir[0] * offset, a[1] + dir[1] * offset]
}

/** Угол (в градусах) для символа на стене: локальная +Y символа смотрит внутрь помещения */
export function symbolAngle(normal: Vec): number {
  return (Math.atan2(-normal[0], normal[1]) * 180) / Math.PI
}

export interface EdgeHit { edge: number; offset: number; dist: number; pt: Vec }

/** Ближайшая к точке стена помещения: номер ребра, отступ вдоль него, расстояние */
export function nearestEdge(poly: Vec[], p: Vec): EdgeHit {
  let best: EdgeHit = { edge: 0, offset: 0, dist: Infinity, pt: poly[0] }
  for (let i = 0; i < poly.length; i++) {
    const { a, dir, len } = edgeInfo(poly, i)
    const t = clamp((p[0] - a[0]) * dir[0] + (p[1] - a[1]) * dir[1], 0, len)
    const q: Vec = [a[0] + dir[0] * t, a[1] + dir[1] * t]
    const d = Math.hypot(p[0] - q[0], p[1] - q[1])
    if (d < best.dist) best = { edge: i, offset: t, dist: d, pt: q }
  }
  return best
}

export function bbox(poly: Vec[]): { x0: number; y0: number; x1: number; y1: number } {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
  for (const [x, y] of poly) {
    x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y)
  }
  return { x0, y0, x1, y1 }
}

/** Прямоугольник, выровненный по осям (4 вершины, все рёбра горизонтальны/вертикальны) */
export function isAxisRect(poly: Vec[]): boolean {
  if (poly.length !== 4) return false
  for (let i = 0; i < 4; i++) {
    const a = poly[i]
    const b = poly[(i + 1) % 4]
    if (Math.abs(a[0] - b[0]) > 1e-6 && Math.abs(a[1] - b[1]) > 1e-6) return false
  }
  return true
}

export function rectPoly(x: number, y: number, w: number, h: number): Vec[] {
  return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]].map(([a, b]) => [r3(a), r3(b)] as Vec)
}

function segmentsCross(a: Vec, b: Vec, c: Vec, d: Vec): boolean {
  const o = (p: Vec, q: Vec, r: Vec) => {
    const v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return Math.abs(v) < 1e-9 ? 0 : v > 0 ? 1 : -1
  }
  const o1 = o(a, b, c), o2 = o(a, b, d), o3 = o(c, d, a), o4 = o(c, d, b)
  return o1 !== o2 && o3 !== o4 && o1 !== 0 && o2 !== 0 && o3 !== 0 && o4 !== 0
}

/** Ошибка контура (как проверяет сервер) или null */
export function polyProblem(poly: Vec[]): string | null {
  if (poly.length < 3) return t('нужно минимум 3 угла')
  for (let i = 0; i < poly.length; i++) if (edgeLength(poly, i) < 0.05) return `стена ${i + 1} короче 5 см`
  if (polygonArea(poly) < 0.25) return t('площадь меньше 0,25 м²')
  const n = poly.length
  for (let i = 0; i < n; i++) {
    for (let j = i + 2; j < n; j++) {
      if (i === 0 && j === n - 1) continue
      if (segmentsCross(poly[i], poly[(i + 1) % n], poly[j], poly[(j + 1) % n])) return t('контур пересекает сам себя')
    }
  }
  return null
}

// ── операции над документом (чистые функции: вернуть новый документ) ────────────

/** Привести проёмы и настенные точки помещения к допустимым отступам после правки контура */
export function clampAttachments(doc: PlanDoc, roomId: string): PlanDoc {
  const room = doc.rooms.find(r => r.id === roomId)
  if (!room) return doc
  const n = room.poly.length
  return {
    ...doc,
    openings: doc.openings.map(o => {
      if (o.room !== roomId) return o
      const edge = Math.min(o.edge, n - 1)
      const len = edgeLength(room.poly, edge)
      const width = Math.min(o.width, Math.max(0.2, len))
      const height = Math.min(o.height, room.height - o.sill)
      return { ...o, edge, width: r3(width), height: r3(Math.max(0.2, height)), offset: r3(clamp(o.offset, 0, Math.max(0, len - width))) }
    }),
    points: doc.points.map(p => {
      if (p.room !== roomId) return p
      const z = Math.min(p.z, room.height)
      if (p.mount !== 'wall') {
        if (p.x != null && p.y != null && !pointInPolygon([p.x, p.y], room.poly)) {
          const c = centroid(room.poly)
          return { ...p, z, x: r3(c[0]), y: r3(c[1]) }
        }
        return { ...p, z }
      }
      const edge = Math.min(p.edge ?? 0, n - 1)
      return { ...p, z, edge, offset: r3(clamp(p.offset ?? 0, 0, edgeLength(room.poly, edge))) }
    }),
  }
}

/** Мировые координаты привязанных к стенам элементов помещения (для перепривязки после смены топологии) */
function attachmentsWorld(doc: PlanDoc, room: PlanRoom) {
  const ops = doc.openings.filter(o => o.room === room.id).map(o => ({
    id: o.id, center: pointOnEdge(room.poly, o.edge, o.offset + o.width / 2),
  }))
  const pts = doc.points.filter(p => p.room === room.id && p.mount === 'wall').map(p => ({
    id: p.id, pos: pointOnEdge(room.poly, p.edge ?? 0, p.offset ?? 0),
  }))
  return { ops, pts }
}

/** Заменить контур помещения: вершины добавлены/удалены — проёмы и точки перепривязываются к ближайшим стенам */
export function replacePoly(doc: PlanDoc, roomId: string, poly: Vec[]): PlanDoc {
  const room = doc.rooms.find(r => r.id === roomId)
  if (!room) return doc
  const before = attachmentsWorld(doc, room)
  const next: PlanDoc = { ...doc, rooms: doc.rooms.map(r => (r.id === roomId ? { ...r, poly } : r)) }
  const opPos = new Map(before.ops.map(o => [o.id, o.center]))
  const ptPos = new Map(before.pts.map(p => [p.id, p.pos]))
  next.openings = next.openings.map(o => {
    const c = opPos.get(o.id)
    if (!c) return o
    const hit = nearestEdge(poly, c)
    return { ...o, edge: hit.edge, offset: r3(hit.offset - o.width / 2) }
  })
  next.points = next.points.map(p => {
    const c = ptPos.get(p.id)
    if (!c) return p
    const hit = nearestEdge(poly, c)
    return { ...p, edge: hit.edge, offset: r3(hit.offset) }
  })
  return clampAttachments(next, roomId)
}

/** Сдвинуть помещение целиком (потолочные точки едут вместе с ним) */
export function moveRoom(doc: PlanDoc, roomId: string, dx: number, dy: number): PlanDoc {
  return {
    ...doc,
    rooms: doc.rooms.map(r => (r.id === roomId ? { ...r, poly: r.poly.map(([x, y]) => [r3(x + dx), r3(y + dy)] as Vec) } : r)),
    points: doc.points.map(p => (p.room === roomId && p.mount === 'ceiling' && p.x != null && p.y != null
      ? { ...p, x: r3(p.x + dx), y: r3(p.y + dy) } : p)),
  }
}

export function deleteRoom(doc: PlanDoc, roomId: string): PlanDoc {
  return {
    ...doc,
    rooms: doc.rooms.filter(r => r.id !== roomId),
    openings: doc.openings.filter(o => o.room !== roomId),
    points: doc.points.filter(p => p.room !== roomId),
  }
}

/** Привязка к соседним помещениям: подтянуть dx/dy, если вершины почти совпадают по осям */
export function snapDelta(moving: Vec[], others: Vec[], dx: number, dy: number, tol: number): Vec {
  let bx = dx, by = dy, ex = tol, ey = tol
  for (const [mx, my] of moving) {
    for (const [ox, oy] of others) {
      const ddx = ox - (mx + dx)
      const ddy = oy - (my + dy)
      if (Math.abs(ddx) < ex) { ex = Math.abs(ddx); bx = dx + ddx }
      if (Math.abs(ddy) < ey) { ey = Math.abs(ddy); by = dy + ddy }
    }
  }
  return [bx, by]
}

/** Привязка одной точки: к вершинам/осям других помещений, иначе к сетке */
export function snapPoint(p: Vec, others: Vec[], tol: number, grid: number): Vec {
  let x = round(p[0], grid)
  let y = round(p[1], grid)
  let ex = tol, ey = tol
  for (const [ox, oy] of others) {
    if (Math.abs(ox - p[0]) < ex) { ex = Math.abs(ox - p[0]); x = ox }
    if (Math.abs(oy - p[1]) < ey) { ey = Math.abs(oy - p[1]); y = oy }
  }
  return [r3(x), r3(y)]
}

/** Проёмы на той же стене, что и точка, — ближайший край проёма (для «от двери») */
export function nearestOpeningEdge(doc: PlanDoc, p: PlanPoint): { opening: PlanOpening; side: 'before' | 'after'; dist: number } | null {
  if (p.mount !== 'wall' || p.edge == null || p.offset == null) return null
  let best: { opening: PlanOpening; side: 'before' | 'after'; dist: number } | null = null
  for (const o of doc.openings) {
    if (o.room !== p.room || o.edge !== p.edge) continue
    const end = o.offset + o.width
    const cand = p.offset >= end
      ? { opening: o, side: 'after' as const, dist: p.offset - end }
      : p.offset <= o.offset
        ? { opening: o, side: 'before' as const, dist: o.offset - p.offset }
        : null
    if (cand && (!best || cand.dist < best.dist)) best = cand
  }
  return best
}

export function pointLabel(p: PlanPoint): string {
  return (p.name || '').trim() || POINT_META[p.type].label
}

// ── ручные правки трасс ──────────────────────────────────────────────────────

export function getOverride(doc: PlanDoc, line: string): RouteOverride | undefined {
  return (doc.route_overrides ?? []).find(o => o.line === line)
}

/** Меняет правку линии; пустая правка (нет точек трассы и коробок) удаляется */
export function setOverride(doc: PlanDoc, line: string, patch: Partial<Omit<RouteOverride, 'line'>> | null): PlanDoc {
  const list = (doc.route_overrides ?? []).filter(o => o.line !== line)
  if (patch) {
    const cur = getOverride(doc, line) ?? { line, via: [], boxes: [] }
    const next: RouteOverride = { ...cur, ...patch, line }
    while (next.boxes.length && next.boxes[next.boxes.length - 1] == null) next.boxes = next.boxes.slice(0, -1)
    if (next.via.length || next.boxes.some(Boolean)) list.push(next)
  }
  return { ...doc, route_overrides: list }
}

/** Комната линии: «r2:socket» → «r2»; у слаботочки («net:p5») комнаты нет */
export const lineRoom = (line: string): string | null => (line.startsWith('net:') ? null : line.split(':')[0])
