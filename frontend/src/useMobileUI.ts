import { useEffect, useState } from 'react'
import { isNativeApp } from './config'

const QUERY = '(max-width: 700px)'

/** Телефонная раскладка списков: в приложении всегда, в браузере — на узком экране. */
export function useMobileUI(): boolean {
  const native = isNativeApp()
  const [narrow, setNarrow] = useState(() => typeof window !== 'undefined' && window.matchMedia(QUERY).matches)
  useEffect(() => {
    if (native) return
    const mq = window.matchMedia(QUERY)
    const on = () => setNarrow(mq.matches)
    on()
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [native])
  return native || narrow
}
