/**
 * Геоточка из строки поиска: «45.04281, 41.97342», «45,04281 41,97342», «45°02'34.1"N 41°58'24.3"E»,
 * ссылки Яндекс Карт (ll=/pt= — сначала долгота), Google Maps (@lat,lng / q=lat,lng), 2ГИС (/geo/lng,lat).
 * Простая пара чисел читается как «широта, долгота» (так копируют Яндекс и Google); если пара
 * перепутана, а near задан — берётся вариант ближе к текущему месту карты.
 */
export type LatLng = { lat: number; lng: number }

const ok = (lat: number, lng: number) => Number.isFinite(lat) && Number.isFinite(lng) && Math.abs(lat) <= 90 && Math.abs(lng) <= 180

function dms(s: string): number | null {
  const m = s.match(/(-?\d+(?:[.,]\d+)?)\s*°\s*(?:(\d+(?:[.,]\d+)?)\s*['′’]\s*)?(?:(\d+(?:[.,]\d+)?)\s*(?:["″”]|'')\s*)?([NSEWСЮВЗ])?/i)
  if (!m) return null
  const n = (x?: string) => (x ? parseFloat(x.replace(',', '.')) : 0)
  let v = Math.abs(n(m[1])) + n(m[2]) / 60 + n(m[3]) / 3600
  if (m[1].startsWith('-') || /[SWЮЗ]/i.test(m[4] || '')) v = -v
  return v
}

export function parseLatLng(input: string, near?: LatLng): LatLng | null {
  let s = input.trim()
  if (!s) return null
  try { s = decodeURIComponent(s) } catch { /* не URL */ }

  // ссылки: сначала долгота
  const lngFirst = s.match(/(?:[?&](?:ll|pt|whatshere\[point\])=|\/geo\/)(-?\d+\.\d+),(-?\d+\.\d+)/)
  if (lngFirst) {
    const lng = +lngFirst[1], lat = +lngFirst[2]
    return ok(lat, lng) ? { lat, lng } : null
  }
  // ссылки: сначала широта
  const latFirst = s.match(/(?:@|[?&](?:q|query|center|daddr|destination)=)(-?\d+\.\d+),\s*(-?\d+\.\d+)/)
  if (latFirst) {
    const lat = +latFirst[1], lng = +latFirst[2]
    return ok(lat, lng) ? { lat, lng } : null
  }
  // градусы-минуты-секунды
  if (s.includes('°')) {
    const parts = s.split(/(?<=[NSEWСЮВЗ"″”])\s*[,;\s]\s*(?=-?\d)/i)
    if (parts.length === 2) {
      const a = dms(parts[0]), b = dms(parts[1])
      if (a != null && b != null) {
        const swap = /[EWВЗ]/i.test(parts[0]) && /[NSСЮ]/i.test(parts[1])
        const lat = swap ? b : a, lng = swap ? a : b
        return ok(lat, lng) ? { lat, lng } : null
      }
    }
    return null
  }
  // простая пара чисел; десятичная запятая допустима, если числа разделены пробелом или «;»
  const m =
    s.match(/^(-?\d{1,3}\.\d+)\s*[,;\s]\s*(-?\d{1,3}\.\d+)$/) ||
    s.match(/^(-?\d{1,3},\d+)\s*[;\s]\s*(-?\d{1,3},\d+)$/) ||
    s.match(/^(-?\d{1,3},\d+),\s+(-?\d{1,3},\d+)$/)
  if (!m) return null
  const a = parseFloat(m[1].replace(',', '.')), b = parseFloat(m[2].replace(',', '.'))
  // без дробной части в 3+ знака это скорее номер дома, а не координата
  if (!/[.,]\d{3,}/.test(m[1]) || !/[.,]\d{3,}/.test(m[2])) return null
  const direct = ok(a, b) ? { lat: a, lng: b } : null
  const swapped = ok(b, a) ? { lat: b, lng: a } : null
  if (!direct || !swapped || !near) return direct || swapped
  const d = (p: LatLng) => (p.lat - near.lat) ** 2 + ((p.lng - near.lng) * Math.cos((near.lat * Math.PI) / 180)) ** 2
  return d(swapped) < d(direct) / 25 ? swapped : direct
}

/** Расстояние в метрах (для подписи «≈ 40 м»). */
export function distanceM(a: LatLng, b: LatLng): number {
  const R = 6371000, r = Math.PI / 180
  const dLat = (b.lat - a.lat) * r, dLng = (b.lng - a.lng) * r
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dLng / 2) ** 2
  return 2 * R * Math.asin(Math.sqrt(h))
}
