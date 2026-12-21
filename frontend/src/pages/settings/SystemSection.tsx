import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../../api'
import { isNativeApp } from '../../config'
import { t } from '../../i18n'

const UPDATE_LS_KEY = 'proworks_update_started_ms'

function formatElapsed(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

function readStartMs(): number | null {
  const raw = localStorage.getItem(UPDATE_LS_KEY)
  if (!raw) return null
  const n = Number(raw)
  // только epoch-мс; старые ISO-строки и мусор игнорируем
  if (!Number.isFinite(n) || n < 1e12 || n > Date.now() + 60_000) return null
  return n
}

function writeStartMs(ms: number) {
  localStorage.setItem(UPDATE_LS_KEY, String(ms))
}

function clearStartMs() {
  localStorage.removeItem(UPDATE_LS_KEY)
}

type JobStatus = {
  status: string
  message?: string
  started_at?: string
  finished_at?: string
  log?: string
  elapsed_sec?: number
}

export type UpdateInstallNav = {
  startedMs: number
  job?: JobStatus
}

export default function SystemSection() {
  const location = useLocation()
  const navigate = useNavigate()
  const [updateInfo, setUpdateInfo] = useState<{
    current_version: string
    latest_version: string
    update_available: boolean
    can_apply?: boolean
    apply_hint?: string | null
    remote?: { changelog?: string[]; released_at?: string }
    error?: string | null
  } | null>(null)
  const [checking, setChecking] = useState(false)
  const [maintenance, setMaintenance] = useState<{
    enabled: boolean
    enabled_at?: string | null
    enabled_by_name?: string | null
  } | null>(null)
  const [maintenanceBusy, setMaintenanceBusy] = useState(false)
  const [installing, setInstalling] = useState(false)
  const [jobStatus, setJobStatus] = useState<JobStatus | null>(null)
  const [elapsedSec, setElapsedSec] = useState(0)
  const [updateOffline, setUpdateOffline] = useState(false)
  /** Момент клика «Установить» (epoch ms) — единственный источник таймера */
  const updateStartMsRef = useRef<number | null>(null)

  // Только реальный running / локальный installing — НЕ localStorage,
  // иначе после сбоя диалога кнопка «Установить» навсегда disabled.
  const updateInProgress = installing || jobStatus?.status === 'running'

  const checkUpdates = async () => {
    setChecking(true)
    try {
      setUpdateInfo(await api.updates.check())
    } catch (e) {
      setUpdateInfo({
        current_version: '?',
        latest_version: '?',
        update_available: false,
        error: e instanceof Error ? e.message : t('Ошибка проверки'),
      })
    } finally {
      setChecking(false)
    }
  }

  useEffect(() => {
    const fromDialog = (location.state as { updateInstall?: UpdateInstallNav } | null)?.updateInstall
    const savedStart = fromDialog?.startedMs ?? readStartMs()
    if (fromDialog?.startedMs) {
      writeStartMs(fromDialog.startedMs)
      updateStartMsRef.current = fromDialog.startedMs
      setInstalling(true)
      setJobStatus(
        fromDialog.job?.status
          ? { ...fromDialog.job, message: fromDialog.job.message || t('Идёт обновление…') }
          : { status: 'running', message: t('Идёт обновление…') },
      )
      // чтобы F5 не повторял state, но localStorage остаётся
      navigate(`${location.pathname}?section=system`, { replace: true, state: {} })
    }
    // миграция: выкинуть старый ISO-ключ, из‑за него таймер улетал на часы
    localStorage.removeItem('proworks_update_started_at')
    // В APK не проверяем обновления Docker/портала — только AndroidVersionGate.
    if (isNativeApp()) return
    api.updates
      .status()
      .then(s => {
        if (s.status === 'running') {
          setJobStatus(s)
          setInstalling(true)
          if (savedStart != null) {
            updateStartMsRef.current = savedStart
          } else {
            const now = Date.now()
            updateStartMsRef.current = now
            writeStartMs(now)
          }
          return
        }
        if (s.status === 'success' || s.status === 'failed') {
          setJobStatus(s)
          setInstalling(false)
          updateStartMsRef.current = null
          clearStartMs()
          return
        }
        // idle / unknown: не блокируем кнопку из‑за старого localStorage
        if (fromDialog?.startedMs && Date.now() - fromDialog.startedMs < 90_000) {
          // только что пришли из диалога — коротко держим UI, пока job-файл не появится
          updateStartMsRef.current = fromDialog.startedMs
          setInstalling(true)
          setJobStatus(prev =>
            prev?.status === 'running' ? prev : { status: 'running', message: t('Идёт обновление…') },
          )
        } else {
          setJobStatus(s)
          setInstalling(false)
          updateStartMsRef.current = null
          clearStartMs()
        }
      })
      .catch(() => {
        // Ошибка статуса не должна навечно блокировать «Установить»
        if (fromDialog?.startedMs && Date.now() - fromDialog.startedMs < 90_000) {
          updateStartMsRef.current = fromDialog.startedMs
          setInstalling(true)
          setJobStatus({ status: 'running', message: t('Сервер временно недоступен во время обновления…') })
          setUpdateOffline(true)
        } else {
          clearStartMs()
          updateStartMsRef.current = null
        }
      })
    checkUpdates().catch(() => null)
    api.maintenance.status().then(setMaintenance).catch(() => null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Таймер только от epoch ms клика — без Date.parse / серверного started_at
  useEffect(() => {
    if (!updateInProgress) {
      setElapsedSec(0)
      return
    }
    const tick = () => {
      const t0 = updateStartMsRef.current ?? readStartMs()
      if (t0 == null) return
      setElapsedSec(Math.max(0, Math.floor((Date.now() - t0) / 1000)))
    }
    tick()
    const id = window.setInterval(tick, 1000)
    return () => window.clearInterval(id)
  }, [updateInProgress])

  // Поллинг статуса (в т.ч. при 502 — оставляем UI)
  useEffect(() => {
    if (!updateInProgress && jobStatus?.status !== 'running') return
    const id = window.setInterval(() => {
      api.updates
        .status()
        .then(s => {
          setUpdateOffline(false)
          setJobStatus(s)
          if (s.status === 'running') setInstalling(true)
          if (s.status === 'success' || s.status === 'failed') {
            setInstalling(false)
            updateStartMsRef.current = null
            clearStartMs()
            if (s.status === 'success') {
              checkUpdates()
              window.setTimeout(() => window.location.reload(), 2500)
            }
          }
        })
        .catch(() => setUpdateOffline(true))
    }, 2500)
    return () => window.clearInterval(id)
  }, [updateInProgress, jobStatus?.status])

  const toggleMaintenance = async (enabled: boolean) => {
    if (enabled) {
      if (!confirm(t('Все пользователи, кроме администраторов, будут отключены от системы. Продолжить?'))) return
    } else if (!confirm(t('Снять режим техобслуживания и вернуть доступ всем пользователям?'))) {
      return
    }
    setMaintenanceBusy(true)
    try {
      setMaintenance(await api.maintenance.toggle(enabled))
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось изменить режим техобслуживания'))
    } finally {
      setMaintenanceBusy(false)
    }
  }

  const installUpdate = async () => {
    const startedMs = Date.now()
    updateStartMsRef.current = startedMs
    writeStartMs(startedMs)
    setInstalling(true)
    setElapsedSec(0)
    setUpdateOffline(false)
    setJobStatus({ status: 'running', message: t('Запуск обновления…') })
    try {
      const job = await api.updates.apply()
      if (job.status === 'failed') {
        setInstalling(false)
        updateStartMsRef.current = null
        clearStartMs()
        setJobStatus({ status: 'failed', message: job.message || t('Не удалось запустить установку'), log: job.log })
        return
      }
      setJobStatus({ ...job, message: job.message || t('Идёт обновление…') })
    } catch (e) {
      setInstalling(false)
      updateStartMsRef.current = null
      clearStartMs()
      setJobStatus({ status: 'failed', message: e instanceof Error ? e.message : t('Не удалось запустить установку') })
    }
  }

  return (
    <>
      <section className="card settings-card">
        <div className="settings-card-head">
          <div>
            <h2 className="settings-card-title">{t('Режим техобслуживания')}</h2>
            <p className="settings-card-hint">
              {t('Пока режим включён, доступ к системе есть только у администраторов — остальные пользователи видят экран «Техобслуживание». Отключиться можно обычным входом.')}
            </p>
          </div>
          {maintenance && (
            <button
              type="button"
              className={maintenance.enabled ? 'btn btn-danger btn-sm' : 'btn btn-secondary btn-sm'}
              onClick={() => void toggleMaintenance(!maintenance.enabled)}
              disabled={maintenanceBusy}
            >
              {maintenanceBusy ? t('Применение…') : maintenance.enabled ? t('Выключить') : t('Включить')}
            </button>
          )}
        </div>
        {maintenance?.enabled && (
          <div className="settings-notice settings-notice-warn">
            {t('Включено')}{maintenance.enabled_by_name ? t(' пользователем {v0}', { v0: maintenance.enabled_by_name }) : ''}
            {maintenance.enabled_at && ` · ${new Date(maintenance.enabled_at.endsWith('Z') ? maintenance.enabled_at : maintenance.enabled_at + 'Z').toLocaleString('ru-RU')}`}
          </div>
        )}
      </section>

      <section className="card settings-card">
        <div className="settings-card-head">
          <div>
            <h2 className="settings-card-title">{t('Обновления портала')}</h2>
            <p className="settings-card-hint">
              {isNativeApp()
                ? t('В приложении обновляется только APK: при входе версия сравнивается с сервером.')
                : t('Новая версия устанавливается на этом сервере автоматически, если это включено в конфигурации.')}
            </p>
          </div>
          {!isNativeApp() && (
            <button className="btn btn-secondary btn-sm" onClick={checkUpdates} disabled={checking || updateInProgress}>
              {checking ? t('Проверка…') : t('Проверить')}
            </button>
          )}
        </div>

        {!isNativeApp() && (
          <>
            {updateInProgress && (
              <div className="settings-update-progress">
                <div style={{ fontWeight: 650, marginBottom: 6 }}>{t('Идёт обновление…')}</div>
                <div className="settings-update-timer">{formatElapsed(elapsedSec)}</div>
                <div className="settings-card-hint" style={{ marginTop: 6 }}>
                  {t('Обычно занимает 5–15 минут. Не закрывайте вкладку и не нажимайте «Установить» повторно.')}
                  {updateOffline && <span> {t('Сервер может кратко не отвечать (502) — это нормально, таймер продолжается.')}</span>}
                </div>
                {jobStatus?.message && !/^Идёт обновление…\s*\d{1,}:\d{2}/.test(jobStatus.message) && (
                  <div style={{ fontSize: 13, marginTop: 8 }}>{jobStatus.message}</div>
                )}
              </div>
            )}

            {updateInfo && (
              <>
                <dl className="settings-facts">
                  <dt>{t('Установлена')}</dt>
                  <dd>{updateInfo.current_version}</dd>
                  <dt>{t('Доступна')}</dt>
                  <dd>
                    {updateInfo.latest_version}
                    {updateInfo.update_available ? (
                      <span className="settings-badge settings-badge-ok">{t('новая версия')}</span>
                    ) : (
                      <span className="settings-muted"> {t('· у вас актуальная версия')}</span>
                    )}
                  </dd>
                </dl>
                {updateInfo.remote?.changelog && updateInfo.remote.changelog.length > 0 && (
                  <ul className="settings-changelog">
                    {updateInfo.remote.changelog.map((line, i) => <li key={i}>{line}</li>)}
                  </ul>
                )}
                {updateInfo.update_available && updateInfo.can_apply && (
                  <button
                    type="button"
                    className="btn btn-primary"
                    style={{ marginTop: 12, position: 'relative', zIndex: 6 }}
                    onClick={() => void installUpdate()}
                    disabled={updateInProgress}
                  >
                    {updateInProgress ? t('Установка…') : t('Установить')}
                  </button>
                )}
                {updateInfo.update_available && !updateInfo.can_apply && (
                  <>
                    <p className="settings-card-hint" style={{ marginTop: 10 }}>
                      {updateInfo.apply_hint ||
                        t('Автоустановка на этом сервере отключена. Нужны ENABLE_SELF_UPDATE, UPDATE_GIT_* и INSTALL_HOST_PATH.')}
                    </p>
                    {!updateInProgress && (
                      <button
                        type="button"
                        className="btn btn-secondary"
                        style={{ marginTop: 4, position: 'relative', zIndex: 6 }}
                        onClick={() => void installUpdate()}
                      >
                        {t('Попробовать установить')}
                      </button>
                    )}
                  </>
                )}
                {jobStatus?.status === 'failed' && jobStatus.message && (
                  <div className="settings-notice settings-notice-bad">{jobStatus.message}</div>
                )}
                {jobStatus && jobStatus.status !== 'idle' && !updateInProgress && (
                  <p className="settings-card-hint" style={{ marginTop: 12 }}>
                    {t('Последняя установка:')} <b>{jobStatus.status}</b>
                    {jobStatus.message && <span> — {jobStatus.message}</span>}
                  </p>
                )}
                {updateInfo.error && (
                  <div className="settings-notice settings-notice-warn">
                    {t('Не удалось связаться с каналом обновлений:')} {updateInfo.error}
                  </div>
                )}
              </>
            )}
          </>
        )}
      </section>
    </>
  )
}
