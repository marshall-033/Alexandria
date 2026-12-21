import maplibregl, { Map as MlMap } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import { layers, namedFlavor } from '@protomaps/basemaps'
import { authHeaders, coverageApi, CoverageRegion } from '../coverageApi'

function absolute(url: string): string {
  return url.startsWith('http') ? url : `${window.location.origin}${url}`
}

/** Офлайн-карта региона: тайлы, шрифты и значки — со своего сервера. */
export function createRegionMap(
  container: HTMLElement,
  region: CoverageRegion,
  view?: { lat: number; lng: number; zoom: number },
): MlMap {
  const dark = document.documentElement.getAttribute('data-theme') !== 'light'
  const map = new maplibregl.Map({
    container,
    center: view ? [view.lng, view.lat] : [region.center_lng, region.center_lat],
    zoom: view ? view.zoom : region.zoom,
    minZoom: 6,
    maxZoom: 19,
    maxBounds: [
      [region.min_lng - 0.5, region.min_lat - 0.5],
      [region.max_lng + 0.5, region.max_lat + 0.5],
    ],
    attributionControl: { compact: true },
    style: {
      version: 8,
      glyphs: `${window.location.origin}/map/fonts/{fontstack}/{range}.pbf`,
      sprite: `${window.location.origin}/map/sprites/light`,
      sources: {
        protomaps: {
          type: 'vector',
          tiles: [absolute(coverageApi.tilesUrl(region.id))],
          maxzoom: region.max_zoom,
          attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>',
        },
      },
      layers: layers('protomaps', namedFlavor(dark ? 'dark' : 'light'), { lang: 'ru' }),
    },
    transformRequest: url => (url.includes('/coverage/') ? { url, headers: authHeaders() } : { url }),
  })
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'bottom-right')
  return map
}

/**
 * Лёгкий предпросмотр границ ещё не импортированного региона (мастер настройки,
 * кнопка «Добавить регион») — без тайлового источника, т.к. своих тайлов пока нет,
 * а сторонние/публичные подключать нельзя (self-hosted, без утечки на внешние сервисы).
 */
export function createBoundsPreviewMap(
  container: HTMLElement,
  bbox: [number, number, number, number],
): MlMap {
  const dark = document.documentElement.getAttribute('data-theme') !== 'light'
  const [minLng, minLat, maxLng, maxLat] = bbox
  const map = new maplibregl.Map({
    container,
    bounds: [[minLng, minLat], [maxLng, maxLat]],
    fitBoundsOptions: { padding: 24, duration: 0 },
    interactive: false,
    attributionControl: false,
    style: {
      version: 8,
      sources: {},
      layers: [
        { id: 'bg', type: 'background', paint: { 'background-color': dark ? '#1a2420' : '#e8ece9' } },
      ],
    },
  })
  map.on('load', () => {
    const ring = [
      [minLng, minLat],
      [maxLng, minLat],
      [maxLng, maxLat],
      [minLng, maxLat],
      [minLng, minLat],
    ]
    map.addSource('bbox', {
      type: 'geojson',
      data: { type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [ring] } },
    })
    map.addLayer({ id: 'bbox-fill', type: 'fill', source: 'bbox', paint: { 'fill-color': '#3b82f6', 'fill-opacity': 0.15 } })
    map.addLayer({ id: 'bbox-line', type: 'line', source: 'bbox', paint: { 'line-color': '#3b82f6', 'line-width': 2 } })
  })
  return map
}
