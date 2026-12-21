import { useEffect, useRef, useState } from 'react'
import { Map as MlMap } from 'maplibre-gl'
import { coverageApi, CoverageRegion } from '../coverageApi'
import { ContourEditor, ContourGeometry } from './contourEditor'
import { createRegionMap } from './coverageMapBase'
import { t } from '../i18n'
import '../coverage.css'

export interface DrawnBuilding {
  regionId: number
  geometry: ContourGeometry
  lat: number
  lng: number
}

export function contourCenter(g: ContourGeometry): { lat: number; lng: number } {
  const pts = (g.type === 'Polygon' ? [g.coordinates] : g.coordinates).flatMap(p => p[0].slice(0, -1))
  return {
    lng: pts.reduce((a, p) => a + p[0], 0) / pts.length,
    lat: pts.reduce((a, p) => a + p[1], 0) / pts.length,
  }
}

/**
 * Окно с офлайн-картой для объекта, которого нет в базе адресов (стройка):
 * обводишь здание или участок, точка объекта — центр контура.
 */
export default function CoverageDrawDialog({
  initial,
  near,
  onCancel,
  onDone,
}: {
  initial?: DrawnBuilding | null
  near?: { lat: number; lng: number } | null
  onCancel: () => void
  onDone: (b: DrawnBuilding) => void
}) {
  const mapEl = useRef<HTMLDivElement>(null)
  const editorRef = useRef<ContourEditor | null>(null)
  const [regions, setRegions] = useState<CoverageRegion[] | null>(null)
  const [region, setRegion] = useState<CoverageRegion | null>(null)
  const [cityId, setCityId] = useState<number | ''>('')
  const mapRef = useRef<MlMap | null>(null)
  const [, tick] = useState(0)

  useEffect(() => {
    coverageApi.regions().then(rs => {
      setRegions(rs)
      setRegion(rs.find(r => r.id === initial?.regionId) || rs[0] || null)
    }).catch(() => setRegions([]))
  }, [initial?.regionId])

  useEffect(() => {
    if (!region || !mapEl.current) return
    const view = initial
      ? { ...contourCenter(initial.geometry), zoom: 17 }
      : near
        ? { ...near, zoom: 17 }
        : region.cities[0]
          ? { lat: region.cities[0].lat, lng: region.cities[0].lng, zoom: region.cities[0].zoom }
          : undefined
    const map = createRegionMap(mapEl.current, region, view)
    mapRef.current = map
    map.on('load', () => {
      editorRef.current = new ContourEditor(map, () => tick(tt => tt + 1), initial?.geometry)
    })
    return () => {
      editorRef.current = null
      map.remove()
      mapRef.current = null
    }
  }, [region]) // eslint-disable-line react-hooks/exhaustive-deps

  const goCity = (id: number | '') => {
    setCityId(id)
    const c = region?.cities.find(x => x.id === id)
    if (c) mapRef.current?.flyTo({ center: [c.lng, c.lat], zoom: Math.max(c.zoom, 15) })
  }

  const done = () => {
    const geometry = editorRef.current?.geometry()
    if (!geometry || !region) {
      alert(t('Обведите здание или участок: минимум три точки'))
      return
    }
    onDone({ regionId: region.id, geometry, ...contourCenter(geometry) })
  }

  const ed = editorRef.current

  return (
    <div className="modal-overlay coverage-draw-dialog" onClick={onCancel}>
      <div className="coverage-draw-dialog-box" onClick={e => e.stopPropagation()}>
        <div className="coverage-draw-dialog-head">
          <div className="modal-title" style={{ margin: 0 }}>{t('Нарисуйте здание на карте')}</div>
          {regions && regions.length > 1 && (
            <select value={region?.id ?? ''} onChange={e => setRegion(regions.find(r => r.id === Number(e.target.value)) || null)}>
              {regions.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
          )}
          {region && (
            <select value={cityId} onChange={e => goCity(e.target.value ? Number(e.target.value) : '')}>
              <option value="">{t('Перейти к городу…')}</option>
              {region.cities.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          )}
        </div>
        {regions?.length === 0 ? (
          <div className="empty">{t('Офлайн-карта ещё не загружена: добавьте регион в «Объекты → Покрытие».')}</div>
        ) : (
          <div ref={mapEl} className="coverage-draw-dialog-map" />
        )}
        <div className="coverage-draw-dialog-foot">
          <span className="coverage-draw-hint">
            {ed?.picking
              ? t('Кликните по зданию на карте, чтобы взять его контур.')
              : t('Кликайте по углам здания или участка — можно на пустом месте. Точку можно тянуть, правый клик удаляет её.')}
          </span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => ed?.undo()}>{t('Отменить точку')}</button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => ed?.newPart()}>{t('+ Часть')}</button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => ed?.setPickMode(true)}>{t('Взять с карты')}</button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onCancel}>{t('Отмена')}</button>
          <button type="button" className="btn btn-primary btn-sm" onClick={done}>{t('Готово')}</button>
        </div>
      </div>
    </div>
  )
}
