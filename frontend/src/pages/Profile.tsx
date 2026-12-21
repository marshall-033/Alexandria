import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api'
import UserAvatar from '../components/UserAvatar'
import { t } from '../i18n'

const ROLE_LABELS: Record<string, string> = {
  admin: t('Админ'),
  manager: t('Менеджер'),
  employee: t('Сотрудник'),
}

export default function Profile() {
  const { id } = useParams()
  const userId = Number(id)
  const [profile, setProfile] = useState<{
    id: number
    username: string
    full_name?: string | null
    phone?: string | null
    email?: string | null
    avatar_url?: string | null
    role: string
  } | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!Number.isFinite(userId) || userId < 1) {
      setError(t('Некорректный профиль'))
      setLoading(false)
      return
    }
    setLoading(true)
    api.auth
      .profile(userId)
      .then(setProfile)
      .catch(e => setError(e instanceof Error ? e.message : t('Не удалось загрузить профиль')))
      .finally(() => setLoading(false))
  }, [userId])

  if (loading) return <div className="empty">{t('Загрузка…')}</div>
  if (error || !profile) return <div className="empty">{error || t('Профиль не найден')}</div>

  const name = profile.full_name || profile.username

  return (
    <div>
      <div className="card-header" style={{ marginBottom: 16 }}>
        <h1 className="page-title" style={{ margin: 0 }}>{t('Профиль')}</h1>
        <Link to="/chats" className="btn btn-secondary btn-sm">{t('К чатам')}</Link>
      </div>
      <div className="card profile-card">
        <div className="profile-card-head">
          <UserAvatar name={name} src={profile.avatar_url} size={72} />
          <div>
            <div className="profile-card-name">{name}</div>
            <div className="profile-card-meta">@{profile.username} · {ROLE_LABELS[profile.role] || profile.role}</div>
          </div>
        </div>
        <div className="profile-card-rows">
          <div className="profile-card-row">
            <span>{t('Телефон')}</span>
            <strong>{profile.phone || '—'}</strong>
          </div>
          <div className="profile-card-row">
            <span>Email</span>
            <strong>{profile.email || '—'}</strong>
          </div>
        </div>
      </div>
    </div>
  )
}
