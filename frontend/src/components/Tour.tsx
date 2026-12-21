import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { t } from '../i18n'

interface TourStep {
  path: string
  search?: string
  selector: string
  title: string
  text: string
}

const STEPS: TourStep[] = [
  {
    path: '/',
    selector: '[data-tour="nav-dashboard"]',
    title: t('Панель управления'),
    text: t('Сводка по текущим объектам, задачам и уведомлениям — стартовая страница после входа.'),
  },
  {
    path: '/projects',
    selector: '[data-tour="nav-projects"]',
    title: t('Объекты'),
    text: t('Список объектов. Создавайте объект по шаблону, добавляйте комнаты и точки — смета считается автоматически.'),
  },
  {
    path: '/catalog',
    selector: '[data-tour="nav-catalog"]',
    title: t('Каталог и цены работ'),
    text: t('Материалы и расценки на работы для расчёта смет. Цены работ — соседний раздел меню, рядом с каталогом.'),
  },
  {
    path: '/settings',
    search: 'section=coverage',
    selector: '[data-tour="settings-coverage-nav"]',
    title: t('Регионы покрытия'),
    text: t('Здесь добавляются офлайн-карты регионов — выбранный регион скачивается в фоне, не блокируя работу.'),
  },
]

interface TourCtx {
  restart: () => void
}

const TourContext = createContext<TourCtx | null>(null)

export function useTour() {
  const ctx = useContext(TourContext)
  if (!ctx) throw new Error('useTour outside provider')
  return ctx
}

export function TourProvider({ children }: { children: ReactNode }) {
  const { user, refreshUser } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [stepIndex, setStepIndex] = useState<number | null>(null)
  const [rect, setRect] = useState<DOMRect | null>(null)
  const startedFor = useRef<number | null>(null)

  useEffect(() => {
    if (user && user.tour_completed === false && startedFor.current !== user.id) {
      startedFor.current = user.id
      setStepIndex(0)
    }
  }, [user])

  const step = stepIndex !== null ? STEPS[stepIndex] : null

  useEffect(() => {
    if (!step) return
    if (location.pathname !== step.path || location.search.replace(/^\?/, '') !== (step.search || '')) {
      navigate({ pathname: step.path, search: step.search ? `?${step.search}` : '' })
      // мобильный drawer — пункты меню скрыты, пока его не открыли
      window.dispatchEvent(new Event('proworks:tour-open-menu'))
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step])

  useEffect(() => {
    if (!step) {
      setRect(null)
      return
    }
    setRect(null)
    let cancelled = false
    const find = () => {
      const el = document.querySelector(step.selector)
      if (el) {
        setRect(el.getBoundingClientRect())
        return true
      }
      return false
    }
    if (find()) return
    const id = window.setInterval(() => {
      if (cancelled) return
      if (find()) window.clearInterval(id)
    }, 150)
    return () => {
      cancelled = true
      window.clearInterval(id)
    }
  }, [step, location.pathname, location.search])

  useEffect(() => {
    if (!step) return
    const recalc = () => {
      const el = document.querySelector(step.selector)
      setRect(el ? el.getBoundingClientRect() : null)
    }
    window.addEventListener('resize', recalc)
    window.addEventListener('scroll', recalc, true)
    return () => {
      window.removeEventListener('resize', recalc)
      window.removeEventListener('scroll', recalc, true)
    }
  }, [step])

  const finish = useCallback(() => {
    setStepIndex(null)
    api.auth.completeTour().then(refreshUser).catch(() => null)
  }, [refreshUser])

  const next = () => {
    if (stepIndex === null) return
    if (stepIndex + 1 >= STEPS.length) finish()
    else setStepIndex(stepIndex + 1)
  }
  const prev = () => {
    if (!stepIndex) return
    setStepIndex(stepIndex - 1)
  }

  const restart = useCallback(() => setStepIndex(0), [])

  return (
    <TourContext.Provider value={{ restart }}>
      {children}
      {step && (
        <TourOverlay
          step={step}
          index={stepIndex!}
          total={STEPS.length}
          rect={rect}
          onNext={next}
          onPrev={stepIndex! > 0 ? prev : undefined}
          onSkip={finish}
        />
      )}
    </TourContext.Provider>
  )
}

function TourOverlay({
  step, index, total, rect, onNext, onPrev, onSkip,
}: {
  step: TourStep
  index: number
  total: number
  rect: DOMRect | null
  onNext: () => void
  onPrev?: () => void
  onSkip: () => void
}) {
  const pad = 8
  const popupStyle = rect
    ? {
        top: Math.min(rect.bottom + pad + 12, window.innerHeight - 220),
        left: Math.min(Math.max(rect.left, 16), window.innerWidth - 336),
      }
    : null

  return (
    <div className="tour-root" role="dialog" aria-modal="true" aria-label={step.title}>
      {rect ? (
        <div
          className="tour-spot"
          style={{
            top: rect.top - pad,
            left: rect.left - pad,
            width: rect.width + pad * 2,
            height: rect.height + pad * 2,
          }}
        />
      ) : (
        <div className="tour-backdrop" />
      )}
      <div
        className="tour-popup"
        style={popupStyle ? { top: popupStyle.top, left: popupStyle.left } : undefined}
      >
        <div className="tour-popup-step">{t('Шаг')} {index + 1} {t('из')} {total}</div>
        <div className="tour-popup-title">{step.title}</div>
        <p className="tour-popup-text">{step.text}</p>
        <div className="tour-popup-actions">
          <button type="button" className="btn btn-secondary btn-sm" onClick={onSkip}>
            {t('Пропустить')}
          </button>
          <div className="tour-popup-nav">
            {onPrev && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={onPrev}>
                {t('Назад')}
              </button>
            )}
            <button type="button" className="btn btn-primary btn-sm" onClick={onNext}>
              {index + 1 >= total ? t('Готово') : t('Далее')}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
