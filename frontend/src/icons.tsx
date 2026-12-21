/** SVG-иконки: типы объекта, статусы, типы материалов (не emoji). */

const commonProps = (size: number) => ({
  width: size,
  height: size,
  viewBox: '0 0 24 24',
  fill: 'none' as const,
  stroke: 'currentColor',
  strokeWidth: 1.75,
  strokeLinecap: 'square' as const,
  strokeLinejoin: 'miter' as const,
})

/** Иконки бокового меню */
export function NavIcon({ name, size = 16 }: { name: string; size?: number }) {
  const c = commonProps(size)
  switch (name) {
    case 'dashboard':
      return (
        <svg {...c} aria-hidden>
          <rect x="3" y="3" width="8" height="8" />
          <rect x="13" y="3" width="8" height="8" />
          <rect x="3" y="13" width="8" height="8" />
          <rect x="13" y="13" width="8" height="8" />
        </svg>
      )
    case 'projects':
      return (
        <svg {...c} aria-hidden>
          <path d="M3 11.5L12 4l9 7.5" />
          <path d="M5 10.5V20h14V10.5" />
          <path d="M10 20v-6h4v6" />
        </svg>
      )
    case 'chats':
      return (
        <svg {...c} aria-hidden>
          <path d="M4 5h16v11H8l-4 4V5z" />
          <path d="M8 9h8M8 13h5" />
        </svg>
      )
    case 'clients':
      return (
        <svg {...c} aria-hidden>
          <circle cx="12" cy="8" r="3.5" />
          <path d="M5 19c1.5-3.5 4-5 7-5s5.5 1.5 7 5" />
        </svg>
      )
    case 'catalog':
      return (
        <svg {...c} aria-hidden>
          <rect x="4" y="4" width="16" height="16" rx="1" />
          <path d="M8 8h8M8 12h8M8 16h5" />
        </svg>
      )
    case 'handbook':
      return (
        <svg {...c} aria-hidden>
          <path d="M5 4.5h11.5a2 2 0 0 1 2 2V20H7a2 2 0 0 1-2-2V4.5z" />
          <path d="M5 18h13.5" />
          <path d="M9 8.5h7M9 12h7" />
        </svg>
      )
    case 'works':
      return (
        <svg {...c} aria-hidden>
          <path d="M4 6h16v12H4z" />
          <path d="M8 10h8M8 14h5" />
          <path d="M4 9h16" />
        </svg>
      )
    case 'users':
      return (
        <svg {...c} aria-hidden>
          <circle cx="9" cy="8" r="3" />
          <circle cx="17" cy="9" r="2.5" />
          <path d="M3 19c1.2-3 3.2-4.5 6-4.5s4.8 1.5 6 4.5" />
          <path d="M14 19c.6-1.8 1.8-2.8 3.5-2.8" />
        </svg>
      )
    case 'settings':
      return (
        <svg {...c} aria-hidden>
          <circle cx="12" cy="12" r="3" />
          <path d="M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21M5.6 5.6l1.8 1.8M16.6 16.6l1.8 1.8M18.4 5.6l-1.8 1.8M7.4 16.6l-1.8 1.8" />
        </svg>
      )
    default:
      return (
        <svg {...c} aria-hidden>
          <circle cx="12" cy="12" r="7" />
        </svg>
      )
  }
}

export function TemplateIcon({ template, size = 22 }: { template?: string | null; size?: number }) {
  const t = template || '3room'
  const common = commonProps(size)

  if (t === 'house') {
    return (
      <svg {...common} aria-hidden>
        <path d="M3 11.5L12 4l9 7.5" />
        <path d="M5 10.5V20h14V10.5" />
        <path d="M10 20v-6h4v6" />
      </svg>
    )
  }
  if (t.startsWith('net_')) {
    return (
      <svg {...common} aria-hidden>
        <rect x="9" y="3" width="6" height="5" />
        <rect x="3" y="16" width="6" height="5" />
        <rect x="15" y="16" width="6" height="5" />
        <path d="M12 8v4M6 16v-4h12v4" />
      </svg>
    )
  }
  if (['office', 'shop', 'cafe', 'warehouse'].includes(t)) {
    return (
      <svg {...common} aria-hidden>
        <path d="M3 21h18" />
        <path d="M5 21V8h14v13" />
        <path d="M3 8l2-4h14l2 4" />
        <path d="M9 21v-5h6v5" />
        <path d="M8 11h2M14 11h2" />
      </svg>
    )
  }
  if (t === 'studio') {
    return (
      <svg {...common} aria-hidden>
        <rect x="4" y="5" width="16" height="15" />
        <path d="M4 10h16" />
        <path d="M9 15h6" />
      </svg>
    )
  }
  return (
    <svg {...common} aria-hidden>
      <path d="M4 21V7l8-4 8 4v14" />
      <path d="M4 11h16" />
      <path d="M9 11v10" />
      <path d="M15 11v10" />
      <path d="M9 16h6" />
    </svg>
  )
}

export function templateKind(template?: string | null): 'house' | 'apartment' | 'studio' | 'commercial' | 'network' {
  if (template?.startsWith('net_')) return 'network'
  if (template && ['office', 'shop', 'cafe', 'warehouse'].includes(template)) return 'commercial'
  if (template === 'house') return 'house'
  if (template === 'studio') return 'studio'
  return 'apartment'
}

/** Иконка стадии объекта */
export function StatusIcon({ status, size = 14 }: { status: string; size?: number }) {
  const c = commonProps(size)
  switch (status) {
    case 'draft':
      return (
        <svg {...c} aria-hidden>
          <path d="M5 4h10l4 4v12H5z" />
          <path d="M15 4v4h4" />
          <path d="M8 12h8M8 16h5" />
        </svg>
      )
    case 'estimate':
      return (
        <svg {...c} aria-hidden>
          <rect x="4" y="3" width="16" height="18" rx="1" />
          <path d="M8 8h8M8 12h8M8 16h5" />
        </svg>
      )
    case 'docs_prep':
      return (
        <svg {...c} aria-hidden>
          <path d="M6 4h9l4 4v12H6z" />
          <path d="M15 4v4h4" />
          <path d="M9 14l2 2 4-4" />
        </svg>
      )
    case 'waiting':
      return (
        <svg {...c} aria-hidden>
          <circle cx="12" cy="12" r="8" />
          <path d="M12 8v5l3 2" />
        </svg>
      )
    case 'in_progress':
      return (
        <svg {...c} aria-hidden>
          <circle cx="12" cy="12" r="8" />
          <path d="M12 8v4l3 2" />
        </svg>
      )
    case 'review':
      return (
        <svg {...c} aria-hidden>
          <circle cx="12" cy="12" r="8" />
          <path d="M8 12h8M12 8v8" />
          <path d="M9 15.5l1.5 1.5 4-4" />
        </svg>
      )
    case 'completed':
      return (
        <svg {...c} aria-hidden>
          <circle cx="12" cy="12" r="8" />
          <path d="M8 12l2.5 2.5L16 9" />
        </svg>
      )
    case 'archived':
      return (
        <svg {...c} aria-hidden>
          <path d="M4 7h16v12H4z" />
          <path d="M3 7l2-3h14l2 3" />
          <path d="M10 12h4" />
        </svg>
      )
    default:
      return (
        <svg {...c} aria-hidden>
          <circle cx="12" cy="12" r="7" />
        </svg>
      )
  }
}

/** Иконка типа материала в каталоге */
export function ProductTypeIcon({ type, size = 14 }: { type?: string | null; size?: number }) {
  const c = commonProps(size)
  switch (type) {
    case 'outlet':
      return (
        <svg {...c} aria-hidden>
          <rect x="5" y="4" width="14" height="16" rx="1" />
          <circle cx="9.5" cy="11" r="1.2" fill="currentColor" stroke="none" />
          <circle cx="14.5" cy="11" r="1.2" fill="currentColor" stroke="none" />
          <path d="M12 14v3" />
        </svg>
      )
    case 'switch':
      return (
        <svg {...c} aria-hidden>
          <rect x="6" y="3" width="12" height="18" rx="1" />
          <rect x="9" y="8" width="6" height="8" />
        </svg>
      )
    case 'light':
    case 'lamp_holder':
      return (
        <svg {...c} aria-hidden>
          <path d="M9 18h6" />
          <path d="M10 21h4" />
          <path d="M12 3a5 5 0 015 5c0 2.5-1.5 3.5-2.5 4.5S13 15 13 16h-2c0-1-.5-2.5-1.5-3.5S7 10.5 7 8a5 5 0 015-5z" />
        </svg>
      )
    case 'cable':
      return (
        <svg {...c} aria-hidden>
          <path d="M4 12c2-4 4-4 6 0s4 4 6 0 4-4 4 0" />
          <path d="M4 16c2-4 4-4 6 0s4 4 6 0 4-4 4 0" />
        </svg>
      )
    case 'conduit':
      return (
        <svg {...c} aria-hidden>
          <path d="M4 10h16v4H4z" />
          <path d="M7 10v4M12 10v4M17 10v4" />
        </svg>
      )
    case 'junction_box':
      return (
        <svg {...c} aria-hidden>
          <rect x="5" y="5" width="14" height="14" />
          <circle cx="12" cy="12" r="2" />
          <path d="M12 5v3M12 16v3M5 12h3M16 12h3" />
        </svg>
      )
    case 'breaker':
      return (
        <svg {...c} aria-hidden>
          <rect x="7" y="3" width="10" height="18" rx="1" />
          <path d="M10 8h4M10 12h4" />
          <path d="M12 15v3" />
        </svg>
      )
    case 'rcd':
      return (
        <svg {...c} aria-hidden>
          <rect x="5" y="4" width="14" height="16" rx="1" />
          <path d="M8 10h8M8 14h5" />
          <circle cx="16" cy="14" r="1.5" />
        </svg>
      )
    case 'panel':
      return (
        <svg {...c} aria-hidden>
          <rect x="4" y="3" width="16" height="18" />
          <path d="M7 7h10M7 11h10M7 15h6" />
        </svg>
      )
    case 'relay':
      return (
        <svg {...c} aria-hidden>
          <rect x="5" y="6" width="14" height="12" />
          <path d="M8 10h8M8 14h5" />
          <circle cx="16" cy="14" r="1.2" fill="currentColor" stroke="none" />
        </svg>
      )
    case 'terminal':
    case 'ferrule':
      return (
        <svg {...c} aria-hidden>
          <path d="M4 12h8" />
          <path d="M12 8v8l6-4z" />
          <path d="M4 9v6" />
        </svg>
      )
    case 'lan_cable':
      return (
        <svg {...c} aria-hidden>
          <path d="M4 8c3 0 3 8 6 8s3-8 6-8 3 8 4 8" />
          <path d="M4 14c3 0 3-4 6-4s3 4 6 4 3-4 4-4" />
        </svg>
      )
    case 'fiber':
      return (
        <svg {...c} aria-hidden>
          <circle cx="12" cy="12" r="3" />
          <path d="M12 3v3M12 18v3M3 12h3M18 12h3" />
          <path d="M5.5 5.5l2 2M16.5 16.5l2 2M5.5 18.5l2-2M16.5 7.5l2-2" />
        </svg>
      )
    case 'connector':
      return (
        <svg {...c} aria-hidden>
          <rect x="6" y="8" width="12" height="8" rx="1" />
          <path d="M9 8V6M12 8V5M15 8V6" />
          <path d="M10 16v2M14 16v2" />
        </svg>
      )
    case 'patch_panel':
      return (
        <svg {...c} aria-hidden>
          <rect x="3" y="7" width="18" height="10" />
          <path d="M6 10h2M10 10h2M14 10h2M18 10v0" />
          <path d="M6 14h2M10 14h2M14 14h2" />
        </svg>
      )
    case 'keystone':
      return (
        <svg {...c} aria-hidden>
          <rect x="7" y="4" width="10" height="16" rx="1" />
          <rect x="9" y="8" width="6" height="5" />
          <path d="M10 16h4" />
        </svg>
      )
    case 'rack':
      return (
        <svg {...c} aria-hidden>
          <rect x="5" y="3" width="14" height="18" />
          <path d="M5 8h14M5 13h14M5 18h14" />
          <path d="M8 5h1M15 5h1" />
        </svg>
      )
    case 'consumable':
      return (
        <svg {...c} aria-hidden>
          <path d="M5 8h14l-1 12H6z" />
          <path d="M9 8V6h6v2" />
        </svg>
      )
    default:
      return (
        <svg {...c} aria-hidden>
          <rect x="5" y="5" width="14" height="14" />
          <path d="M9 12h6" />
        </svg>
      )
  }
}

/** Бейдж статуса: иконка + текст */
export function StatusBadge({ status, label }: { status: string; label: string }) {
  return (
    <span className={`badge badge-${status} status-badge-row`}>
      <StatusIcon status={status} size={13} />
      {label}
    </span>
  )
}
