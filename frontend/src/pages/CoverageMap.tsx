import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import maplibregl, { GeoJSONSource, Map as MlMap } from 'maplibre-gl'
import { useAuth } from '../auth'
import {
  coverageApi,
  CoverageRegion,
  COMMERCIAL_OUTLINE,
  House,
  HOUSE_KIND,
  HOUSE_STATUS,
  HouseKind,
  HouseShort,
  HouseStatus,
  HouseUpdate,
} from '../coverageApi'
import CoverageObjectForm from '../components/CoverageObjectForm'
import { ContourEditor, ContourGeometry } from '../components/contourEditor'
import { createRegionMap } from '../components/coverageMapBase'
import '../coverage.css'
import ObjectsTabs from '../components/ObjectsTabs'
import { t } from '../i18n'
import { distanceM, LatLng, parseLatLng } from '../coords'

type HouseProps = { id: number; address: string; status: HouseStatus; name: string; kind: HouseKind | ''; discipline?: string }
type HouseFeature = GeoJSON.Feature<GeoJSON.Geometry, HouseProps>

const STATUSES = Object.keys(HOUSE_STATUS) as HouseStatus[]
const KINDS = [...(Object.keys(HOUSE_KIND) as HouseKind[]), ''] as const
type KindKey = (typeof KINDS)[number]
const KIND_FILTER_LABEL: Record<KindKey, string> = { ...Object.fromEntries(Object.entries(HOUSE_KIND).map(([k, v]) => [k, v.short])), '': t('Без типа') } as Record<KindKey, string>

function escapeHtml(s: string) {
  return s.replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch]!)
}
/** С этого масштаба дома подгружаются контурами по видимой области. */
const HOUSES_MIN_ZOOM = 14
const CACHE_LIMIT = 40000


function statusColorExpr(): maplibregl.ExpressionSpecification {
  return [
    'match',
    ['get', 'status'],
    ...STATUSES.flatMap(s => [s, HOUSE_STATUS[s].color]),
    HOUSE_STATUS.none.color,
  ] as unknown as maplibregl.ExpressionSpecification
}

/** Точка внутри контура (Polygon / MultiPolygon, внешние кольца минус дырки). */
function geometryContains(g: { type: string; coordinates: unknown }, pt: LatLng): boolean {
  const inRing = (ring: number[][]) => {
    let inside = false
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i], [xj, yj] = ring[j]
      if ((yi > pt.lat) !== (yj > pt.lat) && pt.lng < ((xj - xi) * (pt.lat - yi)) / (yj - yi) + xi) inside = !inside
    }
    return inside
  }
  const polys = (g.type === 'Polygon' ? [g.coordinates] : g.type === 'MultiPolygon' ? g.coordinates : []) as number[][][][]
  return polys.some(rings => rings.length > 0 && inRing(rings[0]) && !rings.slice(1).some(inRing))
}

const fc = (features: HouseFeature[]): GeoJSON.FeatureCollection => ({ type: 'FeatureCollection', features })

export default function CoverageMap() {
  const { regionId: regionIdParam } = useParams()
  const regionId = Number(regionIdParam)
  const [params, setParams] = useSearchParams()
  const selectedId = params.get('house') ? Number(params.get('house')) : null
  const editParam = params.get('edit') ? Number(params.get('edit')) : null
  const navigate = useNavigate()
  const cityId = params.get('city') ? Number(params.get('city')) : null
  const { can } = useAuth()
  const canEdit = can('coverage.edit')
  const isManager = can('coverage.regions')

  const mapEl = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MlMap | null>(null)
  const housesRef = useRef(new Map<number, HouseFeature>())
  const pointsRef = useRef(new Map<number, HouseFeature>())
  const drawingRef = useRef(false)
  const editModeRef = useRef(false)
  const editorRef = useRef<ContourEditor | null>(null)
  const [region, setRegion] = useState<CoverageRegion | null>(null)
  const [error, setError] = useState('')
  const [ready, setReady] = useState(false)
  // карта не запустилась (нет WebGL, потерян контекст, не пришли тайлы) — показываем причину, а не пустое поле
  const [mapFail, setMapFail] = useState('')
  const [zoom, setZoom] = useState(0)
  const [truncated, setTruncated] = useState(false)
  const [hidden, setHidden] = useState<Set<HouseStatus>>(new Set())
  const [hiddenKinds, setHiddenKinds] = useState<Set<KindKey>>(new Set())
  const [draw, setDraw] = useState<{
    houseId?: number
    address?: string
    geometry?: ContourGeometry | null
    isNew?: boolean // новый объект: сначала контур, потом анкета
    backToObject?: boolean // пришли из карточки объекта — после сохранения вернуться в неё
  } | null>(null)
  const [editMode, setEditMode] = useState(false)
  // нарисованный контур нового объекта ждёт анкету (адрес, тип, статус)
  const [pending, setPending] = useState<{ geometry: ContourGeometry; lat: number; lng: number; nearby?: string } | null>(null)
  const [, setDrawTick] = useState(0)
  const [q, setQ] = useState('')
  const [results, setResults] = useState<HouseShort[]>([])

  drawingRef.current = !!draw
  editModeRef.current = editMode

  const setParam = useCallback(
    (key: string, value: number | null) => {
      setParams(
        prev => {
          const next = new URLSearchParams(prev)
          if (value) next.set(key, String(value))
          else next.delete(key)
          return next
        },
        { replace: true },
      )
    },
    [setParams],
  )
  const selectHouse = useCallback((id: number | null) => setParam('house', id), [setParam])
  const selectRef = useRef(selectHouse)
  selectRef.current = selectHouse

  const pushHouses = () => {
    const src = mapRef.current?.getSource('houses') as GeoJSONSource | undefined
    src?.setData(fc([...housesRef.current.values()]))
  }
  const pushPoints = () => {
    const src = mapRef.current?.getSource('status-points') as GeoJSONSource | undefined
    src?.setData(fc([...pointsRef.current.values()]))
  }

  // Карта региона
  useEffect(() => {
    let cancelled = false
    let map: MlMap | null = null
    let abort: AbortController | null = null
    let timer: ReturnType<typeof setTimeout> | undefined

    const loadView = () => {
      if (!map || map.getZoom() < HOUSES_MIN_ZOOM) return
      const b = map.getBounds()
      abort?.abort()
      abort = new AbortController()
      coverageApi
        .housesInView(regionId, [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], abort.signal)
        .then(data => {
          if (housesRef.current.size > CACHE_LIMIT) housesRef.current.clear()
          for (const f of data.features as HouseFeature[]) housesRef.current.set(f.properties.id, f)
          setTruncated(!!data.truncated)
          pushHouses()
        })
        .catch(() => { /* отменён следующим сдвигом карты */ })
    }

    ;(async () => {
      let r: CoverageRegion
      try {
        r = await coverageApi.region(regionId)
      } catch (e) {
        setError(e instanceof Error ? e.message : t('Регион не найден'))
        return
      }
      if (cancelled || !mapEl.current) return
      setRegion(r)
      const city = r.cities.find(c => c.id === cityId)
      setMapFail('')
      try {
        map = createRegionMap(mapEl.current, r, city ? { lat: city.lat, lng: city.lng, zoom: city.zoom } : undefined)
      } catch (e) {
        console.error('coverage map init failed', e)
        const msg = e instanceof Error ? e.message : String(e)
        setMapFail(/webgl/i.test(msg) ? t('Браузер не включил графику карты (WebGL)') : msg)
        return
      }
      mapRef.current = map
      let loaded = false
      let lastErr = ''
      map.on('error', e => {
        lastErr = e.error?.message || String(e.error || '')
        console.error('coverage map error', e.error)
      })
      map.on('webglcontextlost', () => setMapFail(t('Браузер не включил графику карты (WebGL)')))
      const loadTimer = setTimeout(() => {
        if (!loaded && !cancelled) setMapFail(lastErr || t('Карта не загрузилась за 20 секунд'))
      }, 20000)
      map.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-left')
      setZoom(map.getZoom())

      map.on('load', async () => {
        loaded = true
        clearTimeout(loadTimer)
        setMapFail('')
        if (!map) return
        const empty = fc([])
        map.addSource('houses', { type: 'geojson', data: empty })
        map.addSource('status-points', { type: 'geojson', data: empty })
        map.addLayer({
          id: 'houses-fill',
          type: 'fill',
          source: 'houses',
          minzoom: 12,
          filter: ['!=', ['geometry-type'], 'Point'],
          paint: {
            'fill-color': statusColorExpr(),
            'fill-opacity': ['case', ['==', ['get', 'status'], 'none'], 0.3, 0.78],
          },
        })
        map.addLayer({
          id: 'houses-line',
          type: 'line',
          source: 'houses',
          minzoom: 12,
          filter: ['!=', ['geometry-type'], 'Point'],
          paint: {
            // коммерческие здания — фиолетовая обводка, чтобы отличать от жилых
            'line-color': ['case', ['==', ['get', 'kind'], 'commercial'], COMMERCIAL_OUTLINE, statusColorExpr()],
            'line-width': ['case', ['==', ['get', 'kind'], 'commercial'], 2.5, 1],
          },
        })
        map.addLayer({
          id: 'houses-point',
          type: 'circle',
          source: 'houses',
          minzoom: 12,
          filter: ['==', ['geometry-type'], 'Point'],
          paint: {
            'circle-color': statusColorExpr(),
            'circle-radius': 7,
            'circle-stroke-color': ['case', ['==', ['get', 'kind'], 'commercial'], COMMERCIAL_OUTLINE, '#ffffff'],
            'circle-stroke-width': ['case', ['==', ['get', 'kind'], 'commercial'], 2.5, 1.5],
          },
        })
        map.addLayer({
          id: 'status-points',
          type: 'circle',
          source: 'status-points',
          maxzoom: HOUSES_MIN_ZOOM,
          paint: {
            'circle-color': statusColorExpr(),
            'circle-radius': ['interpolate', ['linear'], ['zoom'], 6, 2.5, 13, 6],
            'circle-stroke-color': ['case', ['==', ['get', 'kind'], 'commercial'], COMMERCIAL_OUTLINE, '#ffffff'],
            'circle-stroke-width': ['case', ['==', ['get', 'kind'], 'commercial'], 2, 1],
          },
        })
        map.addLayer({
          id: 'houses-selected',
          type: 'line',
          source: 'houses',
          filter: ['==', ['get', 'id'], -1],
          paint: { 'line-color': '#f0c418', 'line-width': 3 },
        })

        // Подсказка при наведении: название и адрес
        const tip = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 10, className: 'coverage-tip' })
        const clickable = ['houses-point', 'status-points', 'houses-fill']
        map.on('click', e => {
          if (drawingRef.current) return
          const layersHere = clickable.filter(l => map!.getLayer(l))
          // сверху — точки, потом самый маленький (нарисованный поверх) контур
          const f = map!.queryRenderedFeatures(e.point, { layers: layersHere })[0]
          const id = f?.properties?.id
          if (!id) return
          if (editModeRef.current) startEditRef.current(Number(id), false)
          else openObjectRef.current(Number(id))
        })
        map.on('mousemove', e => {
          if (drawingRef.current) { tip.remove(); return }
          const f = map!.queryRenderedFeatures(e.point, { layers: clickable.filter(l => map!.getLayer(l)) })[0]
          if (!f) {
            tip.remove()
            map!.getCanvas().style.cursor = ''
            return
          }
          map!.getCanvas().style.cursor = 'pointer'
          const p = f.properties as HouseProps
          const kind = [
            p.kind ? HOUSE_KIND[p.kind as HouseKind]?.label : '',
            p.discipline === 'network' ? 'сетевая инфраструктура' : p.discipline === 'power' ? 'электромонтаж' : '',
          ].filter(Boolean).join(' · ')
          tip
            .setLngLat(e.lngLat)
            .setHTML(
              (p.name ? `<b>${escapeHtml(p.name)}</b><br>` : '') +
                `${escapeHtml(p.address)}` +
                (kind ? `<br><span>${escapeHtml(kind)}</span>` : ''),
            )
            .addTo(map!)
        })
        map.getCanvas().addEventListener('mouseleave', () => tip.remove())
        map.on('moveend', () => {
          setZoom(map!.getZoom())
          clearTimeout(timer)
          timer = setTimeout(loadView, 250)
        })

        try {
          const pts = await coverageApi.statusPoints(r.id)
          for (const f of pts.features as HouseFeature[]) pointsRef.current.set(f.properties.id, f)
          pushPoints()
        } catch {
          /* точки статусов — не критично */
        }
        setReady(true)
        loadView()
      })
    })()
    return () => {
      cancelled = true
      clearTimeout(timer)
      abort?.abort()
      map?.remove()
      mapRef.current = null
      housesRef.current.clear()
      pointsRef.current.clear()
    }
    // город меняется перелётом, без пересоздания карты
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [regionId])

  // Переход к городу из списка
  useEffect(() => {
    const city = region?.cities.find(c => c.id === cityId)
    if (city && mapRef.current) mapRef.current.flyTo({ center: [city.lng, city.lat], zoom: city.zoom })
  }, [cityId, region?.cities])

  // Фильтр по статусам и типам зданий
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    const visible = STATUSES.filter(s => !hidden.has(s))
    const visibleKinds = KINDS.filter(k => !hiddenKinds.has(k))
    const statusFilter: maplibregl.FilterSpecification = [
      'all',
      ['in', ['get', 'status'], ['literal', visible]],
      ['in', ['get', 'kind'], ['literal', visibleKinds]],
    ]
    map.setFilter('houses-fill', ['all', ['!=', ['geometry-type'], 'Point'], statusFilter])
    map.setFilter('houses-line', ['all', ['!=', ['geometry-type'], 'Point'], statusFilter])
    map.setFilter('houses-point', ['all', ['==', ['geometry-type'], 'Point'], statusFilter])
    map.setFilter('status-points', statusFilter)
  }, [hidden, hiddenKinds, ready])

  // Подсветка выбранного дома
  useEffect(() => {
    const map = mapRef.current
    if (!map || !ready) return
    map.setFilter('houses-selected', ['==', ['get', 'id'], selectedId ?? -1])
  }, [selectedId, ready])

  // Поиск по адресу: сначала ближайшие к центру карты. Геоточка в строке («45.0428, 41.9734»,
  // ссылка Яндекс/Google/2ГИС, градусы) — ближайшие к ней объекты и переход к самой точке.
  const center = mapRef.current?.getCenter()
  const qPoint = parseLatLng(q, center ? { lat: center.lat, lng: center.lng } : undefined)
  useEffect(() => {
    if (!q.trim()) { setResults([]); return }
    const tt = setTimeout(() => {
      const c = mapRef.current?.getCenter()
      const pt = parseLatLng(q, c ? { lat: c.lat, lng: c.lng } : undefined)
      coverageApi
        .search(regionId, pt ? '' : q, pt ?? (c ? { lat: c.lat, lng: c.lng } : undefined))
        .then(r => setResults(pt ? r.slice(0, 8) : r))
        .catch(() => setResults([]))
    }, 250)
    return () => clearTimeout(tt)
  }, [q, regionId])

  const flyTo = (h: { lat: number; lng: number }) => {
    const map = mapRef.current
    if (!map) return
    map.flyTo({ center: [h.lng, h.lat], zoom: Math.max(map.getZoom(), 17) })
  }

  // Метка найденной геоточки; выбирается дом, в контур которого она попала (по контуру из базы —
  // так работает и при включённых фильтрах), иначе ближайший в пределах 15 м.
  const pointMarkerRef = useRef<maplibregl.Marker | null>(null)
  const goToPoint = (pt: LatLng, near: HouseShort[]) => {
    const map = mapRef.current
    if (!map) return
    setQ('')
    setResults([])
    pointMarkerRef.current?.remove()
    pointMarkerRef.current = new maplibregl.Marker({ color: '#e5484d' })
      .setLngLat([pt.lng, pt.lat])
      .setPopup(new maplibregl.Popup({ offset: 24, closeButton: false }).setText(`${pt.lat.toFixed(6)}, ${pt.lng.toFixed(6)}`))
      .addTo(map)
    map.flyTo({ center: [pt.lng, pt.lat], zoom: Math.max(map.getZoom(), 18.5) })
    void (async () => {
      for (const h of near.slice(0, 6)) {
        try {
          const full = await coverageApi.house(h.id)
          if (full.geometry && geometryContains(full.geometry, pt)) { selectHouse(h.id); return }
        } catch { /* пропускаем */ }
      }
      const closest = near[0]
      if (closest && distanceM(pt, closest) <= 15) selectHouse(closest.id)
    })()
  }
  useEffect(() => () => { pointMarkerRef.current?.remove() }, [])

  const refreshCounts = () => {
    coverageApi
      .region(regionId)
      .then(r => setRegion(prev => (prev ? { ...prev, status_counts: r.status_counts, houses_total: r.houses_total } : r)))
      .catch(() => {})
  }

  // Рисование контура: новый дом или правка существующего
  useEffect(() => {
    const map = mapRef.current
    if (!draw || !map || !ready) return
    const editor = new ContourEditor(map, () => setDrawTick(tt => tt + 1), draw.geometry)
    editorRef.current = editor
    return () => {
      editor.destroy()
      editorRef.current = null
    }
  }, [draw, ready])

  const saveContour = async () => {
    const geometry = editorRef.current?.geometry()
    if (!draw) return
    if (!geometry && draw.isNew) {
      alert(t('Обведите на карте здание или участок: минимум три точки'))
      return
    }
    if (draw.isNew && geometry) {
      // точка объекта — центр нарисованного контура; ближайший известный адрес — подсказка для анкеты
      const pts = (geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates).flatMap(p => p[0].slice(0, -1))
      const lng = pts.reduce((a, p) => a + p[0], 0) / pts.length
      const lat = pts.reduce((a, p) => a + p[1], 0) / pts.length
      let nearby: string | undefined
      try {
        const near = await coverageApi.search(regionId, '', { lat, lng })
        nearby = near.find(n => n.address && n.address !== 'Без адреса')?.address
      } catch {
        /* подсказка не обязательна */
      }
      setPending({ geometry, lat, lng, nearby })
      setDraw(null)
      return
    }
    try {
      if (!geometry && !confirm(t('Контур пустой. Убрать контур и оставить объект точкой?'))) return
      const h: House = await coverageApi.updateHouse(draw.houseId!, { geometry: geometry ?? null })
      const back = draw.backToObject
      setDraw(null)
      onHouseChanged(h)
      if (back) openObjectRef.current(h.id)
      else selectRef.current(h.id)
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось сохранить контур'))
    }
  }

  const createObject = async (draft: HouseUpdate) => {
    if (!pending) return
    try {
      const h = await coverageApi.createHouse(regionId, { ...draft, geometry: pending.geometry })
      setPending(null)
      onHouseChanged(h)
      openObjectRef.current(h.id)
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось создать объект'))
    }
  }

  const openObject = (id: number) => navigate(`/projects/coverage/${regionId}/object/${id}`)
  const openObjectRef = useRef(openObject)
  openObjectRef.current = openObject

  /** Открыть рисование контура существующего объекта. */
  const startEdit = async (id: number, backToObject: boolean) => {
    try {
      const h = await coverageApi.house(id)
      setDraw({ houseId: h.id, address: h.name || h.address, geometry: h.geometry, backToObject })
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Объект не найден'))
    }
  }
  const startEditRef = useRef(startEdit)
  startEditRef.current = startEdit

  // ?edit=ID — пришли из карточки по «Изменить покрытие»; ?house=ID — показать объект на карте
  useEffect(() => {
    if (!ready) return
    const id = editParam || selectedId
    if (!id) return
    coverageApi
      .house(id)
      .then(h => {
        flyTo(h)
        if (editParam) {
          setParam('edit', null)
          setDraw({ houseId: h.id, address: h.name || h.address, geometry: h.geometry, backToObject: true })
        }
      })
      .catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, editParam])

  /** Обновляет дом на карте без перезагрузки. */
  const onHouseChanged = (h: House | null, removedId?: number) => {
    const id = removedId ?? h?.id
    if (!id) return
    if (removedId || !h) {
      housesRef.current.delete(id)
      pointsRef.current.delete(id)
    } else {
      const props: HouseProps = { id: h.id, address: h.address, status: h.status, name: h.name || '', kind: h.kind || '' }
      const point: GeoJSON.Point = { type: 'Point', coordinates: [h.lng, h.lat] }
      housesRef.current.set(id, { type: 'Feature', id, geometry: h.geometry || point, properties: props })
      // точкой на мелком масштабе: объекты со статусом, названием или добавленные вручную
      if (h.status === 'none' && !h.name && h.osm_id) pointsRef.current.delete(id)
      else pointsRef.current.set(id, { type: 'Feature', id, geometry: point, properties: props })
    }
    pushHouses()
    pushPoints()
    refreshCounts()
  }

  const addCityHere = async () => {
    const map = mapRef.current
    if (!map || !region) return
    const name = prompt(t('Название города или посёлка для текущего места карты:'))
    if (!name?.trim()) return
    const c = map.getCenter()
    try {
      const city = await coverageApi.addCity(region.id, {
        name: name.trim(),
        lat: c.lat,
        lng: c.lng,
        zoom: Math.round(map.getZoom()),
      })
      setRegion({ ...region, cities: [...region.cities, city] })
      setParam('city', city.id)
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось добавить город'))
    }
  }

  const toggleKind = (k: KindKey) => {
    const next = new Set(hiddenKinds)
    if (next.has(k)) next.delete(k)
    else next.add(k)
    setHiddenKinds(next)
  }

  const toggleStatus = (s: HouseStatus) => {
    const next = new Set(hidden)
    if (next.has(s)) next.delete(s)
    else next.add(s)
    setHidden(next)
  }

  if (error && !region) {
    return (
      <div>
        <Link to="/projects/coverage" className="coverage-back">{t('← Покрытие')}</Link>
        <div className="empty">{error}</div>
      </div>
    )
  }

  const counts = region?.status_counts || {}

  return (
    <div className="coverage-page">
      <ObjectsTabs />
      <div className="coverage-toolbar">
        <Link to="/projects/coverage" className="coverage-back" title={t('Все регионы')}>←</Link>
        <select
          className="coverage-city-select"
          value={cityId ?? ''}
          onChange={e => {
            if (e.target.value === '__add') { addCityHere(); return }
            setParam('city', e.target.value ? Number(e.target.value) : null)
          }}
        >
          <option value="">{region?.name || '…'}</option>
          {region?.cities.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
          {isManager && <option value="__add">{t('+ Текущее место как город…')}</option>}
        </select>
        <div className="coverage-search">
          <input
            type="search"
            placeholder={t('Поиск: улица, дом, контакт или координаты')}
            title={t('Можно вставить координаты (45.0428, 41.9734) или ссылку на точку из Яндекс Карт, Google Maps, 2ГИС')}
            value={q}
            onChange={e => setQ(e.target.value)}
            onKeyDown={e => {
              if (e.key !== 'Enter') return
              if (qPoint) goToPoint(qPoint, results)
              else if (results[0]) { const r = results[0]; setQ(''); setResults([]); flyTo(r); selectHouse(r.id) }
            }}
          />
          {(results.length > 0 || qPoint) && (
            <div className="coverage-search-results">
              {qPoint && (
                <button type="button" className="coverage-search-point" onClick={() => goToPoint(qPoint, results)}>
                  <i style={{ background: '#e5484d' }} />
                  <b>{t('Перейти к точке')}</b> {qPoint.lat.toFixed(6)}, {qPoint.lng.toFixed(6)}
                </button>
              )}
              {qPoint && results.length > 0 && <div className="coverage-search-caption">{t('Ближайшие объекты')}</div>}
              {results.map(r => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => { setQ(''); setResults([]); flyTo(r); selectHouse(r.id) }}
                >
                  <i style={{ background: HOUSE_STATUS[r.status].color }} />
                  {r.name ? <><b>{r.name}</b> · </> : null}
                  {r.address}
                  {r.locality && <span className="coverage-search-locality"> · {r.locality}</span>}
                  {qPoint && <span className="coverage-search-locality"> · ≈ {Math.round(distanceM(qPoint, r))} {t('м')}</span>}
                </button>
              ))}
            </div>
          )}
        </div>
        {canEdit && (
          <button
            className={`btn ${editMode ? 'btn-primary' : 'btn-secondary'}`}
            disabled={!!draw}
            onClick={() => setEditMode(!editMode)}
            title={t('Кликните по зданию, чтобы перерисовать его контур')}
          >
            {t('Изменить покрытие')}
          </button>
        )}
        {canEdit && (
          <button
            className="btn btn-secondary"
            disabled={!!draw}
            onClick={() => { selectHouse(null); setEditMode(false); setDraw({ isNew: true }) }}
            title={t('Новый объект: обведите здание или участок на карте, затем укажите адрес')}
          >
            {t('+ Объект')}
          </button>
        )}
      </div>

      <div className="coverage-legend">
        {STATUSES.map(s => (
          <button
            key={s}
            type="button"
            className={`coverage-legend-item${hidden.has(s) ? ' is-off' : ''}`}
            onClick={() => toggleStatus(s)}
            title={hidden.has(s) ? t('Показать') : t('Скрыть')}
          >
            <i style={{ background: HOUSE_STATUS[s].color }} />
            {HOUSE_STATUS[s].label} <span>{(counts[s] || 0).toLocaleString('ru-RU')}</span>
          </button>
        ))}
        <span className="coverage-legend-sep" />
        {KINDS.map(k => (
          <button
            key={k || 'none'}
            type="button"
            className={`coverage-legend-item coverage-legend-kind${hiddenKinds.has(k) ? ' is-off' : ''}${k === 'commercial' ? ' is-commercial' : ''}`}
            onClick={() => toggleKind(k)}
            title={hiddenKinds.has(k) ? t('Показать') : t('Скрыть')}
          >
            {KIND_FILTER_LABEL[k]}
          </button>
        ))}
        <span className="coverage-legend-total">
          {zoom < HOUSES_MIN_ZOOM
            ? t('Приблизьте карту, чтобы увидеть все дома')
            : truncated
              ? t('Показана часть домов, приблизьте карту')
              : t('Домов в регионе: {v0}', { v0: (region?.houses_total || 0).toLocaleString('ru-RU') })}
        </span>
      </div>

      <div className="coverage-map-wrap">
        <div ref={mapEl} className="coverage-map" />
        {mapFail && (
          <div className="coverage-map-fail">
            <b>{t('Карта не загрузилась')}</b>
            <span>{mapFail}</span>
            <span>{t('Обновите страницу. Если не помогло — перезапустите браузер и проверьте, что в его настройках включено аппаратное ускорение.')}</span>
            <button type="button" className="btn" onClick={() => window.location.reload()}>{t('Обновить')}</button>
          </div>
        )}
        {draw && (
          <div className="coverage-draw-panel">
            <div className="coverage-draw-title">
              {draw.houseId ? t('Контур: {v0}', { v0: draw.address }) : t('Новый объект: обведите здание или участок')}
            </div>
            <div className="coverage-draw-hint">
              {editorRef.current?.picking
                ? t('Кликните по зданию на карте, чтобы взять его контур.')
                : draw.isNew
                  ? t('Можно обвести любое место, даже если на карте ещё пусто (стройка). Кликайте по углам, точку можно тянуть, правый клик удаляет её. Адрес укажете на следующем шаге.')
                  : t('Кликайте по углам дома. Точку можно тянуть, правый клик удаляет её, кружок на стороне добавляет новую. Клик по первой точке замыкает часть.')}
            </div>
            <div className="coverage-draw-actions">
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => editorRef.current?.undo()}>{t('Отменить точку')}</button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => editorRef.current?.newPart()} title={t('Пристройка, другой корпус или блок другой этажности')}>{t('+ Часть')}</button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => editorRef.current?.setPickMode(true)}>{t('Взять с карты')}</button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => editorRef.current?.clear()}>{t('Очистить')}</button>
            </div>
            <div className="coverage-draw-actions">
              <span className="coverage-draw-count">{t('Частей:')} {editorRef.current?.partsCount ?? 0}</span>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  const back = draw.backToObject && draw.houseId
                  setDraw(null)
                  if (back) openObject(draw.houseId!)
                }}
              >
                {t('Отмена')}
              </button>
              <button type="button" className="btn btn-primary btn-sm" onClick={saveContour}>
                {draw.isNew ? t('Далее: адрес') : t('Сохранить')}
              </button>
            </div>
          </div>
        )}
        {pending && (
          <CoverageObjectForm
            lat={pending.lat}
            lng={pending.lng}
            nearby={pending.nearby}
            onBack={() => { setDraw({ isNew: true, geometry: pending.geometry }); setPending(null) }}
            onCancel={() => setPending(null)}
            onSave={createObject}
          />
        )}
        {editMode && !draw && (
          <div className="coverage-edit-banner">
            {t('Режим изменения покрытия: кликните по зданию, чтобы перерисовать его контур.')}
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => setEditMode(false)}>{t('Готово')}</button>
          </div>
        )}
      </div>
    </div>
  )
}
