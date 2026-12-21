import { useEffect } from 'react'
import { isNativeApp } from '../config'

const SHIMMER_SELECTOR = '.pharos-frame, .card, .stat-card'

function shimmerTarget(node: Element | null): HTMLElement | null {
  if (document.querySelector('.layout-native')) return null
  let el = node
  while (el && el instanceof HTMLElement) {
    if (el.matches(SHIMMER_SELECTOR)) return el
    el = el.parentElement
  }
  return null
}

function paintShimmer(el: HTMLElement, clientX: number, clientY: number) {
  const rect = el.getBoundingClientRect()
  if (rect.width <= 0 || rect.height <= 0) return
  const x = (clientX - rect.left) / rect.width
  const y = (clientY - rect.top) / rect.height
  const cx = rect.left + rect.width / 2
  const cy = rect.top + rect.height / 2
  const angle = (Math.atan2(clientY - cy, clientX - cx) * 180) / Math.PI + 90
  el.style.setProperty('--shimmer-x', x.toFixed(4))
  el.style.setProperty('--shimmer-y', y.toFixed(4))
  el.style.setProperty('--shimmer-angle', `${angle.toFixed(1)}deg`)
  el.style.setProperty('--shimmer-active', '1')
}

function clearShimmer(el: HTMLElement | null) {
  if (!el) return
  el.style.setProperty('--shimmer-active', '0')
}

/** Web: gold border shimmer follows cursor (iPhone tilt-like). */
export default function PharosShimmer() {
  useEffect(() => {
    if (isNativeApp()) return
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return

    let active: HTMLElement | null = null

    const onMove = (e: MouseEvent) => {
      const next = shimmerTarget(e.target as Element)
      if (next !== active) {
        clearShimmer(active)
        active = next
      }
      if (active) paintShimmer(active, e.clientX, e.clientY)
    }

    const onLeave = () => {
      clearShimmer(active)
      active = null
    }

    document.addEventListener('mousemove', onMove, { passive: true })
    document.addEventListener('mouseleave', onLeave)
    return () => {
      document.removeEventListener('mousemove', onMove)
      document.removeEventListener('mouseleave', onLeave)
      clearShimmer(active)
    }
  }, [])

  return null
}
