import { GeoJSONSource, Map as MlMap, MapLayerMouseEvent, MapMouseEvent } from 'maplibre-gl'

type Pt = [number, number]
export type ContourGeometry = GeoJSON.Polygon | GeoJSON.MultiPolygon

const SRC = 'contour-edit'
const LAYERS = ['contour-fill', 'contour-line', 'contour-mid', 'contour-vertex'] as const
const COLOR = '#f0c418'

/**
 * Рисование и правка контура дома прямо на карте.
 * Контур — одна или несколько частей (многоугольников): корпуса, пристройки, разноуровневые блоки.
 * Клик — новая точка, перетаскивание — сдвиг точки, клик по середине стороны — вставка точки,
 * правый клик по точке — удаление.
 */
export class ContourEditor {
  private parts: Pt[][] = [[]]
  private active = 0
  private drag: { part: number; idx: number } | null = null
  private pickMode = false
  private onChange: () => void

  constructor(private map: MlMap, onChange: () => void, initial?: ContourGeometry | null) {
    this.onChange = onChange
    if (initial) {
      const polys = initial.type === 'Polygon' ? [initial.coordinates] : initial.coordinates
      this.parts = polys.map(p => (p[0] as Pt[]).slice(0, -1).map(c => [c[0], c[1]] as Pt))
      this.parts.push([])
      this.active = this.parts.length - 1
    }
    map.addSource(SRC, { type: 'geojson', data: this.data() })
    map.addLayer({ id: 'contour-fill', type: 'fill', source: SRC, filter: ['==', ['get', 'kind'], 'part'], paint: { 'fill-color': COLOR, 'fill-opacity': 0.25 } })
    map.addLayer({ id: 'contour-line', type: 'line', source: SRC, filter: ['in', ['get', 'kind'], ['literal', ['part', 'open']]], paint: { 'line-color': COLOR, 'line-width': 2 } })
    map.addLayer({
      id: 'contour-mid', type: 'circle', source: SRC, filter: ['==', ['get', 'kind'], 'mid'],
      paint: { 'circle-radius': 4, 'circle-color': '#ffffff', 'circle-opacity': 0.7, 'circle-stroke-color': COLOR, 'circle-stroke-width': 1 },
    })
    map.addLayer({
      id: 'contour-vertex', type: 'circle', source: SRC, filter: ['==', ['get', 'kind'], 'vertex'],
      paint: { 'circle-radius': 6, 'circle-color': ['case', ['get', 'first'], COLOR, '#ffffff'], 'circle-stroke-color': '#111816', 'circle-stroke-width': 1.5 },
    })
    map.doubleClickZoom.disable()
    map.on('click', this.handleClick)
    map.on('mousedown', 'contour-vertex', this.handleVertexDown)
    map.on('mousedown', 'contour-mid', this.handleMidDown)
    map.on('contextmenu', 'contour-vertex', this.handleVertexRemove)
    map.on('mouseenter', 'contour-vertex', this.pointer)
    map.on('mouseleave', 'contour-vertex', this.unpointer)
    map.on('mouseenter', 'contour-mid', this.pointer)
    map.on('mouseleave', 'contour-mid', this.unpointer)
    map.getCanvas().style.cursor = 'crosshair'
    // показать контур целиком справа от панели рисования
    const pts = this.parts.flat()
    if (pts.length) {
      const lngs = pts.map(p => p[0])
      const lats = pts.map(p => p[1])
      map.fitBounds(
        [[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]],
        { padding: { left: Math.min(400, map.getContainer().clientWidth / 2), top: 60, right: 60, bottom: 60 }, maxZoom: 19, duration: 400 },
      )
    }
    queueMicrotask(() => this.onChange())
  }

  destroy() {
    const m = this.map
    m.off('click', this.handleClick)
    m.off('mousedown', 'contour-vertex', this.handleVertexDown)
    m.off('mousedown', 'contour-mid', this.handleMidDown)
    m.off('contextmenu', 'contour-vertex', this.handleVertexRemove)
    m.off('mouseenter', 'contour-vertex', this.pointer)
    m.off('mouseleave', 'contour-vertex', this.unpointer)
    m.off('mouseenter', 'contour-mid', this.pointer)
    m.off('mouseleave', 'contour-mid', this.unpointer)
    m.off('mousemove', this.handleMove)
    m.off('mouseup', this.handleUp)
    for (const id of LAYERS) if (m.getLayer(id)) m.removeLayer(id)
    if (m.getSource(SRC)) m.removeSource(SRC)
    m.doubleClickZoom.enable()
    m.dragPan.enable()
    m.getCanvas().style.cursor = ''
  }

  /** Количество готовых частей (от трёх точек). */
  get partsCount() {
    return this.parts.filter(p => p.length >= 3).length
  }

  get picking() {
    return this.pickMode
  }

  /** Следующий клик по зданию подложки копирует его контур как новую часть. */
  setPickMode(on: boolean) {
    this.pickMode = on
    this.onChange()
  }

  undo() {
    const cur = this.parts[this.active]
    if (cur.length) cur.pop()
    else if (this.active > 0) {
      this.parts.splice(this.active, 1)
      this.active = this.parts.length - 1
      this.parts[this.active].pop()
    }
    this.refresh()
  }

  /** Закончить текущую часть и начать следующую (пристройка, другой корпус). */
  newPart() {
    if (this.parts[this.active].length < 3) return
    this.parts.push([])
    this.active = this.parts.length - 1
    this.refresh()
  }

  clear() {
    this.parts = [[]]
    this.active = 0
    this.refresh()
  }

  geometry(): ContourGeometry | null {
    const polys = this.parts.filter(p => p.length >= 3).map(p => [[...p, p[0]]])
    if (!polys.length) return null
    return polys.length === 1 ? { type: 'Polygon', coordinates: polys[0] } : { type: 'MultiPolygon', coordinates: polys }
  }

  private data(): GeoJSON.FeatureCollection {
    const features: GeoJSON.Feature[] = []
    this.parts.forEach((p, pi) => {
      if (p.length >= 3) {
        features.push({ type: 'Feature', properties: { kind: 'part' }, geometry: { type: 'Polygon', coordinates: [[...p, p[0]]] } })
      } else if (p.length === 2) {
        features.push({ type: 'Feature', properties: { kind: 'open' }, geometry: { type: 'LineString', coordinates: p } })
      }
      p.forEach((pt, i) => {
        features.push({ type: 'Feature', properties: { kind: 'vertex', part: pi, idx: i, first: i === 0 && pi === this.active }, geometry: { type: 'Point', coordinates: pt } })
        if (p.length >= 2 && (i < p.length - 1 || p.length >= 3)) {
          const next = p[(i + 1) % p.length]
          features.push({
            type: 'Feature',
            properties: { kind: 'mid', part: pi, idx: i + 1 },
            geometry: { type: 'Point', coordinates: [(pt[0] + next[0]) / 2, (pt[1] + next[1]) / 2] },
          })
        }
      })
    })
    return { type: 'FeatureCollection', features }
  }

  private refresh() {
    ;(this.map.getSource(SRC) as GeoJSONSource | undefined)?.setData(this.data())
    this.onChange()
  }

  private hitEditable(e: MapMouseEvent) {
    return this.map.queryRenderedFeatures(e.point, { layers: ['contour-vertex', 'contour-mid'] }).length > 0
  }

  private handleClick = (e: MapMouseEvent) => {
    if (this.pickMode) {
      this.pickBuilding(e)
      return
    }
    if (this.hitEditable(e)) {
      // клик по первой точке текущей части — замкнуть её
      const f = this.map.queryRenderedFeatures(e.point, { layers: ['contour-vertex'] })[0]
      if (f?.properties?.first && this.parts[this.active].length >= 3) this.newPart()
      return
    }
    this.parts[this.active].push([e.lngLat.lng, e.lngLat.lat])
    this.refresh()
  }

  private pickBuilding(e: MapMouseEvent) {
    const layers = this.map.getStyle().layers.filter(l => /building/.test(l.id) && l.type === 'fill').map(l => l.id)
    const hits = this.map.queryRenderedFeatures(e.point, { layers: [...layers, 'houses-fill'] })
    const geom = hits.find(h => h.geometry.type === 'Polygon' || h.geometry.type === 'MultiPolygon')?.geometry as ContourGeometry | undefined
    this.pickMode = false
    if (!geom) {
      this.onChange()
      return
    }
    const polys = geom.type === 'Polygon' ? [geom.coordinates] : geom.coordinates
    if (this.parts[this.active].length === 0) this.parts.pop()
    for (const p of polys) this.parts.push((p[0] as Pt[]).slice(0, -1).map(c => [c[0], c[1]] as Pt))
    this.parts.push([])
    this.active = this.parts.length - 1
    this.refresh()
  }

  private startDrag(part: number, idx: number) {
    this.drag = { part, idx }
    this.map.dragPan.disable()
    this.map.on('mousemove', this.handleMove)
    this.map.once('mouseup', this.handleUp)
  }

  private handleVertexDown = (e: MapLayerMouseEvent) => {
    if (e.originalEvent.button !== 0) return
    const p = e.features?.[0]?.properties
    if (!p) return
    e.preventDefault()
    this.startDrag(Number(p.part), Number(p.idx))
  }

  private handleMidDown = (e: MapLayerMouseEvent) => {
    if (e.originalEvent.button !== 0) return
    const p = e.features?.[0]?.properties
    if (!p) return
    e.preventDefault()
    const part = Number(p.part)
    const idx = Number(p.idx)
    this.parts[part].splice(idx, 0, [e.lngLat.lng, e.lngLat.lat])
    this.refresh()
    this.startDrag(part, idx)
  }

  private handleMove = (e: MapMouseEvent) => {
    if (!this.drag) return
    this.parts[this.drag.part][this.drag.idx] = [e.lngLat.lng, e.lngLat.lat]
    ;(this.map.getSource(SRC) as GeoJSONSource | undefined)?.setData(this.data())
  }

  private handleUp = () => {
    this.map.off('mousemove', this.handleMove)
    this.map.dragPan.enable()
    this.drag = null
    this.refresh()
  }

  private handleVertexRemove = (e: MapLayerMouseEvent) => {
    const p = e.features?.[0]?.properties
    if (!p) return
    e.preventDefault()
    const part = Number(p.part)
    this.parts[part].splice(Number(p.idx), 1)
    if (this.parts[part].length === 0 && part !== this.active) {
      this.parts.splice(part, 1)
      if (this.active > part) this.active -= 1
    }
    this.refresh()
  }

  private pointer = () => { this.map.getCanvas().style.cursor = 'move' }
  private unpointer = () => { this.map.getCanvas().style.cursor = 'crosshair' }
}

