import { useEffect, useRef, useState } from 'react'
import { api } from '../../api'
import { RegionImportJob } from '../../types'
import { t } from '../../i18n'

const STATUS_LABEL: Record<string, string> = {
  pending: t('В очереди'),
  downloading: t('Скачивание'),
  importing: t('Импорт'),
  done: t('Готово'),
  failed: t('Ошибка'),
}

export default function ProgressStep({ onDone }: { onDone: () => void }) {
  const [jobs, setJobs] = useState<RegionImportJob[] | null>(null)
  const timerRef = useRef<number | null>(null)

  useEffect(() => {
    let cancelled = false
    const poll = async () => {
      try {
        const data = await api.regionCatalog.jobs()
        if (!cancelled) setJobs(data)
      } catch {
        /* тихо — кнопка «Перейти в панель» ниже работает независимо */
      }
    }
    poll()
    timerRef.current = window.setInterval(poll, 3000)
    return () => {
      cancelled = true
      if (timerRef.current) window.clearInterval(timerRef.current)
    }
  }, [])

  const active = (jobs || []).filter(j => j.status === 'pending' || j.status === 'downloading' || j.status === 'importing')

  return (
    <div>
      <h2 className="onboarding-step-title">{t('Готово!')}</h2>
      <p className="onboarding-step-hint">
        {jobs === null
          ? t('Загрузка…')
          : jobs.length === 0
            ? t('Настройка завершена. Регионы покрытия можно добавить позже в Настройках.')
            : active.length > 0
              ? t('Карта и адреса загружаются в фоне. Можно перейти в панель, не дожидаясь окончания.')
              : t('Загрузка регионов завершена.')}
      </p>
      {jobs && jobs.length > 0 && (
        <div className="onboarding-job-list">
          {jobs.map(j => {
            const pct = j.bytes_total ? Math.round((j.bytes_downloaded / j.bytes_total) * 100) : null
            const width = j.status === 'done' ? 100 : j.status === 'failed' ? 100 : pct ?? 8
            return (
              <div key={j.id} className="android-update-progress" style={{ marginBottom: 8 }}>
                <div className="android-update-progress-bar" style={{ width: `${width}%` }} />
                <span>
                  {j.name} — {STATUS_LABEL[j.status] || j.status}
                  {pct != null && j.status !== 'done' && j.status !== 'failed' ? ` (${pct}%)` : ''}
                </span>
              </div>
            )
          })}
        </div>
      )}
      <div className="onboarding-actions">
        <button className="btn btn-primary" style={{ width: '100%' }} onClick={onDone}>
          {t('Перейти в панель')}
        </button>
      </div>
    </div>
  )
}
