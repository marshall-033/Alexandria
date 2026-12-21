/** Допустимый длительный ток Cu (А) для типичных сечений ВВГнг — ориентир для подсказки. */
const SECTION_AMPACITY: Record<string, number> = {
  '1.5': 19,
  '1,5': 19,
  '2.5': 27,
  '2,5': 27,
  '4': 38,
  '6': 50,
  '10': 70,
  '16': 95,
}

/** Слаботочка / не силовой кабель — ampacity N/A (не считаем перегруз по току линии). */
const WEAK_CABLE_RE =
  /utp|s?ftp|cat\s*\.?\s*\d|cat\d|вит(?:ая|ой)?\s*пар|twisted\s*pair|\blan\b|rj[\s\-]?45|patch[\s\-]?cord|патч[\s\-]?корд|опт(?:ик|овол)?|fiber|fibre|sc\s*\/|lc\s*\/|\bdrop\b|pigtail|пигтейл/i

export type CableLoadLevel = 'ok' | 'warn' | 'danger'

export interface CableLoadHint {
  level: CableLoadLevel
  capacityA: number
  currentA: number
  ratio: number
  /** Короткая подсказка для title / aria */
  title: string
}

/** UTP / витая пара / оптика / и т.п. — не силовые. */
export function isWeakOrNonPowerCable(cableType: string): boolean {
  const raw = String(cableType ?? '')
  if (!raw.trim()) return false
  if (raw.length > 200) return true
  if (WEAK_CABLE_RE.test(raw)) return true
  const t = raw.replace(/,/g, '.')
  // «4×2×0.52» / «4x2x0.51» — парная маркировка UTP, не жилы×мм²
  if (/\d+(?:\.\d+)?\s*[x×]\s*\d+(?:\.\d+)?\s*[x×]\s*\d+/i.test(t)) return true
  return false
}

/** Достаёт сечение из строки вроде «ВВГнг 3×2.5» / «3x1,5». */
export function parseCableSectionMm2(cableType: string): number | null {
  const raw = String(cableType ?? '')
  if (!raw.trim() || raw.length > 200) return null
  if (isWeakOrNonPowerCable(raw)) return null

  const t = raw.replace(/,/g, '.')
  const m = t.match(/(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)/i)
  if (!m) return null

  const a = parseFloat(m[1])
  const b = parseFloat(m[2])
  if (!Number.isFinite(a) || !Number.isFinite(b)) return null
  // отсекаем патологические «111…x222…»
  if (a > 100 || b > 100) return null

  // сечение — второе число в паре жил×мм² (обычно 1.5–16)
  const section = a <= 10 && b >= 1 && b <= 50 ? b : a >= 1 && a <= 50 ? a : null
  if (section == null || !Number.isFinite(section)) return null
  return section
}

export function cableAmpacityA(cableType: string): number | null {
  const section = parseCableSectionMm2(cableType)
  if (section == null) return null
  const key = String(section)
  if (SECTION_AMPACITY[key] != null) return SECTION_AMPACITY[key]
  // 2.50 → 2.5
  const rounded = String(Math.round(section * 10) / 10)
  const amp = SECTION_AMPACITY[rounded] ?? SECTION_AMPACITY[rounded.replace('.', ',')] ?? null
  return amp != null && Number.isFinite(amp) && amp > 0 ? amp : null
}

/**
 * Нагрузка линии vs допустимый ток кабеля.
 * warn ≥ 85%, danger ≥ 100% или автомат больше допустимого тока кабеля.
 * Слаботочка / неизвестное сечение → null (без UI-предупреждения).
 */
export function cableLoadHint(
  cableType: string,
  currentA: number,
  breakerA?: number | null,
): CableLoadHint | null {
  const current = Number(currentA)
  if (!Number.isFinite(current) || current <= 0) return null
  if (isWeakOrNonPowerCable(cableType)) return null

  const capacityA = cableAmpacityA(cableType)
  if (capacityA == null || !Number.isFinite(capacityA) || capacityA <= 0) return null

  const ratio = current / capacityA
  if (!Number.isFinite(ratio)) return null

  const br = Number(breakerA)
  const breakerOversized = Number.isFinite(br) && br > 0 && br > capacityA

  let level: CableLoadLevel = 'ok'
  if (ratio >= 1 || breakerOversized) level = 'danger'
  else if (ratio >= 0.85) level = 'warn'
  else return null

  const parts = [
    `Ток линии ${fmtA(current)} А при ориентире ~${capacityA} А для этого сечения`,
  ]
  if (breakerOversized) {
    parts.push(`автомат ${br} А больше допустимого для кабеля`)
  }
  if (level === 'danger') parts.push('кабель может не выдержать')
  else parts.push('близко к пределу')

  return {
    level,
    capacityA,
    currentA: current,
    ratio,
    title: parts.join(' · '),
  }
}

function fmtA(n: number): string {
  if (!Number.isFinite(n)) return '—'
  return Number.isInteger(n) ? String(n) : n.toFixed(1)
}

/** Sanity-check для CI/ручного прогона — не должен зацикливаться. */
export function cableAmpacitySelfCheck(): string[] {
  const errors: string[] = []
  const expectNull = (label: string, v: unknown) => {
    if (v != null) errors.push(`${label}: expected null, got ${JSON.stringify(v)}`)
  }
  const expectAmp = (label: string, cable: string, amp: number) => {
    const got = cableAmpacityA(cable)
    if (got !== amp) errors.push(`${label}: amp ${got} !== ${amp}`)
  }

  expectNull('UTP short', cableLoadHint('UTP cat.5e', 50, 16))
  expectNull('UTP catalog', cableLoadHint('Кабель UTP Cat5e 4×2×0,52 PVC серый', 100, 63))
  expectNull('витая пара', cableLoadHint('витая пара', 80, 16))
  expectNull('витая 4×2×0,52', cableLoadHint('Витая пара 4×2×0,52', 80, 16))
  expectNull('bare 4×2×0.52', cableLoadHint('4×2×0.52', 80, 16))
  expectNull('fiber', cableLoadHint('Кабель оптический DROP 1 волокно', 10, 0))
  expectNull('NaN current', cableLoadHint('ВВГнг 3×2.5', Number.NaN, 16))
  expectNull('Inf current', cableLoadHint('ВВГнг 3×2.5', Number.POSITIVE_INFINITY, 16))

  expectAmp('VVG 1.5', 'ВВГнг 3×1.5', 19)
  expectAmp('VVG 2.5', 'ВВГнг 3×2.5', 27)
  expectAmp('VVG 4', 'ВВГнг 3×4', 38)
  expectAmp('VVG 6', 'ВВГнг 3×6', 50)
  expectAmp('VVG LS', 'ВВГнг(А)-LS 3×2.5', 27)

  const danger = cableLoadHint('ВВГнг 3×1.5', 25, 16)
  if (!danger || danger.level !== 'danger') errors.push('VVG overload should be danger')

  const warn = cableLoadHint('ВВГнг 3×2.5', 24, 16) // 24/27 ≈ 0.89
  if (!warn || warn.level !== 'warn') errors.push('VVG near limit should be warn')

  // патологическая длина — быстрый отказ, без зависания
  const huge = `${'1'.repeat(5000)}x${'2'.repeat(5000)}`
  const t0 = Date.now()
  expectNull('huge digits', cableLoadHint(huge, 50, 16))
  if (Date.now() - t0 > 200) errors.push('huge digits parse took >200ms')

  return errors
}
