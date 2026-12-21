import AuthImage from './AuthImage'

/** Круглый аватар: фото или инициалы. */
export default function UserAvatar({
  name,
  src,
  size = 36,
  className = '',
}: {
  name?: string | null
  src?: string | null
  size?: number
  className?: string
}) {
  const initials = (name || '?')
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map(p => p[0]?.toUpperCase() || '')
    .join('') || '?'

  return (
    <span
      className={`user-avatar ${className}`.trim()}
      style={{ width: size, height: size, fontSize: Math.max(11, Math.round(size * 0.36)) }}
      aria-hidden={!src}
    >
      {src ? (
        <AuthImage src={src} alt={name || ''} className="user-avatar-img" />
      ) : (
        <span className="user-avatar-fallback">{initials}</span>
      )}
    </span>
  )
}
