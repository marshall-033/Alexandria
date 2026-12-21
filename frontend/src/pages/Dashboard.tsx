import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { useAuth, AuthUser } from '../auth'
import { useSyncReload } from '../realtime'
import { CrmTask, ProjectSummary, fmtMoney } from '../types'
import { t } from '../i18n'

function dayKey(iso?: string) {
  if (!iso) return t('без даты')
  return new Date(iso).toLocaleDateString('ru-RU')
}

function isOverdue(iso?: string) {
  if (!iso) return false
  const d = new Date(iso)
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  return d < today
}

function isToday(iso?: string) {
  if (!iso) return false
  const d = new Date(iso)
  const tt = new Date()
  return d.getFullYear() === tt.getFullYear() && d.getMonth() === tt.getMonth() && d.getDate() === tt.getDate()
}

function toDateInput(iso?: string) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${d.getFullYear()}-${m}-${day}`
}

export default function Dashboard() {
  const { canEdit, isEmployee, isAdmin, user } = useAuth()
  const [stats, setStats] = useState<{
    total_projects: number
    active_projects: number
    total_clients: number
    total_revenue: number
  } | null>(null)
  const [allProjects, setAllProjects] = useState<ProjectSummary[]>([])
  const [tasks, setTasks] = useState<CrmTask[]>([])
  const [assignees, setAssignees] = useState<AuthUser[]>([])
  const [showAssign, setShowAssign] = useState(false)
  const [assignBusy, setAssignBusy] = useState(false)
  const [assignForm, setAssignForm] = useState({
    title: '',
    assignee_id: '',
    project_id: '',
    due_at: '',
  })

  const load = useCallback(async () => {
    const [s, p, tt] = await Promise.all([
      api.stats(),
      api.projects.list(),
      api.tasks.list('open'),
    ])
    setStats(s)
    setAllProjects(p)
    setTasks(tt)
  }, [])

  useSyncReload(load, ['projects', 'tasks'])
  useEffect(() => { load() }, [load])

  useEffect(() => {
    if (!canEdit) return
    const loadPeople = async () => {
      const emps = await api.auth.employees()
      if (isAdmin) {
        const mgrs = await api.auth.managers()
        const map = new Map<number, AuthUser>()
        for (const u of [...emps, ...mgrs]) map.set(u.id, u)
        setAssignees([...map.values()])
      } else {
        setAssignees(emps)
      }
    }
    loadPeople().catch(() => null)
  }, [canEdit, isAdmin])

  const overdue = tasks.filter(tt => isOverdue(tt.due_at))
  const today = tasks.filter(tt => isToday(tt.due_at))
  const soon = tasks.filter(tt => tt.due_at && !isOverdue(tt.due_at) && !isToday(tt.due_at))

  const byDay = useMemo(() => {
    const map = new Map<string, CrmTask[]>()
    for (const tt of [...tasks].sort((a, b) => (a.due_at || '').localeCompare(b.due_at || ''))) {
      const k = dayKey(tt.due_at)
      const list = map.get(k) || []
      list.push(tt)
      map.set(k, list)
    }
    return [...map.entries()]
  }, [tasks])

  const markDone = async (id: number) => {
    await api.tasks.update(id, { status: 'done' })
    load()
  }

  const shiftDue = async (id: number, value: string) => {
    const due_at = value ? new Date(`${value}T12:00:00`).toISOString() : null
    await api.tasks.update(id, { due_at })
    load()
  }

  const createTask = async () => {
    if (!assignForm.title.trim() || !assignForm.assignee_id) return
    setAssignBusy(true)
    try {
      await api.tasks.create({
        title: assignForm.title.trim(),
        assignee_id: Number(assignForm.assignee_id),
        project_id: assignForm.project_id ? Number(assignForm.project_id) : undefined,
        due_at: assignForm.due_at ? new Date(`${assignForm.due_at}T12:00:00`).toISOString() : undefined,
      })
      setShowAssign(false)
      setAssignForm({ title: '', assignee_id: '', project_id: '', due_at: '' })
      await load()
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось назначить задачу'))
    } finally {
      setAssignBusy(false)
    }
  }

  return (
    <div>
      <h1 className="page-title">{t('Панель управления')}</h1>
      {stats && (
        <div className="stats-grid">
          <div className="stat-card">
            <div className="stat-label">{t('Всего объектов')}</div>
            <div className="stat-value">{stats.total_projects}</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">{t('В работе')}</div>
            <div className="stat-value">{stats.active_projects}</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">{t('Клиентов')}</div>
            <div className="stat-value">{stats.total_clients}</div>
          </div>
          {!isEmployee && (
          <div className="stat-card">
            <div className="stat-label">{t('Завершено на сумму')}</div>
            <div className="stat-value">{fmtMoney(stats.total_revenue)}</div>
          </div>
          )}
        </div>
      )}

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-header">
          <div className="card-title">{isEmployee ? t('Мои задачи') : t('Задачи и дедлайны')}</div>
          {canEdit && (
            <button className="btn btn-primary btn-sm" onClick={() => setShowAssign(true)}>
              {t('Назначить задачу')}
            </button>
          )}
        </div>
        {tasks.length === 0 ? (
          <div className="empty" style={{ padding: 16 }}>{t('Открытых задач нет')}</div>
        ) : (
          <>
            {!isEmployee && (
              <div className="stats-grid tasks-stats" style={{ marginBottom: 16 }}>
                <div className="stat-card">
                  <div className="stat-label">{t('Просрочено')}</div>
                  <div className="stat-value" style={{ color: overdue.length ? 'var(--red)' : undefined }}>{overdue.length}</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">{t('Сегодня')}</div>
                  <div className="stat-value">{today.length}</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">{t('Скоро')}</div>
                  <div className="stat-value">{soon.length}</div>
                </div>
              </div>
            )}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              {byDay.map(([day, items]) => (
                <div key={day}>
                  <div style={{ fontSize: 12, color: 'var(--muted)', marginBottom: 6, textTransform: 'uppercase', letterSpacing: '0.04em' }}>{day}</div>
                  {items.map(tt => (
                    <div
                      key={tt.id}
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        gap: 12,
                        alignItems: 'center',
                        padding: '8px 0',
                        borderBottom: '1px solid var(--border)',
                      }}
                    >
                      <div>
                        <div style={{ fontWeight: 500 }}>{tt.title}</div>
                        <div style={{ fontSize: 12, color: 'var(--muted)' }}>
                          {tt.project_id ? (
                            <Link to={`/projects/${tt.project_id}`}>{tt.project_name || t('Объект #{v0}', { v0: tt.project_id })}</Link>
                          ) : '—'}
                          {tt.assignee_name && canEdit && (
                            <span style={{ marginLeft: 8 }}>→ {tt.assignee_name}</span>
                          )}
                          {isOverdue(tt.due_at) && <span style={{ color: 'var(--red)', marginLeft: 8 }}>{t('просрочено')}</span>}
                        </div>
                      </div>
                      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexShrink: 0 }}>
                        {(canEdit || tt.assignee_id === user?.id) && (
                          <>
                            {canEdit && (
                              <input
                                type="date"
                                value={toDateInput(tt.due_at)}
                                onChange={e => shiftDue(tt.id, e.target.value)}
                                title={t('Сдвинуть дедлайн')}
                                style={{ width: 'auto', fontSize: 13 }}
                              />
                            )}
                            <button className="btn btn-secondary btn-sm" onClick={() => markDone(tt.id)}>{t('Готово')}</button>
                          </>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </>
        )}
      </div>

      {showAssign && (
        <div className="modal-overlay" onClick={() => setShowAssign(false)}>
          <div className="modal" onClick={e => e.stopPropagation()} style={{ maxWidth: 440 }}>
            <div className="modal-title">{t('Назначить задачу')}</div>
            <div className="form-group">
              <label>{t('Что сделать')}</label>
              <input
                value={assignForm.title}
                onChange={e => setAssignForm(f => ({ ...f, title: e.target.value }))}
                placeholder={t('Проверить щит на объекте…')}
                autoFocus
              />
            </div>
            <div className="form-group">
              <label>{t('Исполнитель')}</label>
              <select
                value={assignForm.assignee_id}
                onChange={e => setAssignForm(f => ({ ...f, assignee_id: e.target.value }))}
              >
                <option value="">{t('Выберите')}</option>
                {assignees.map(a => (
                  <option key={a.id} value={a.id}>
                    {a.full_name || a.username}
                    {a.role === 'manager' ? t(' · менеджер') : a.role === 'admin' ? t(' · директор') : ''}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>{t('Объект (необязательно)')}</label>
              <select
                value={assignForm.project_id}
                onChange={e => setAssignForm(f => ({ ...f, project_id: e.target.value }))}
              >
                <option value="">{t('— без объекта —')}</option>
                {allProjects.map(p => (
                  <option key={p.id} value={p.id}>{p.name}</option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>{t('Срок')}</label>
              <input
                type="date"
                value={assignForm.due_at}
                onChange={e => setAssignForm(f => ({ ...f, due_at: e.target.value }))}
              />
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShowAssign(false)}>{t('Отмена')}</button>
              <button
                className="btn btn-primary"
                disabled={assignBusy || !assignForm.title.trim() || !assignForm.assignee_id}
                onClick={() => void createTask()}
              >
                {assignBusy ? '…' : t('Назначить')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
