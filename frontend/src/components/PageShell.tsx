import { useLocation, useOutlet } from 'react-router-dom'
import { isNativeApp } from '../config'

/** Web portal: subtle enter animation on route change. APK: no transition. */
export default function PageShell() {
  const location = useLocation()
  const outlet = useOutlet()
  const native = isNativeApp()

  if (native) return outlet

  return (
    <div key={location.pathname} className="page-shell">
      {outlet}
    </div>
  )
}
