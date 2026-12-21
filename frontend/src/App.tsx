import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { NavLink, Navigate, Route, Routes, Link } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth'
import { LocaleProvider, useLocale } from './locale'
import { isNativeApp, needsServerSetup } from './config'
import { useRealtimeSync, useSyncReload } from './realtime'
import { useMobileUI } from './useMobileUI'
import { api } from './api'
import { APP_LOGO, isDefaultBrand, useBranding } from './branding'
import { NavIcon } from './icons'
import ForcePasswordChange from './components/ForcePasswordChange'
import NotificationToasts from './components/NotificationToasts'
import { TourProvider } from './components/Tour'
import UpdateAvailablePrompt from './components/UpdateAvailablePrompt'
import AndroidVersionGate from './components/AndroidVersionGate'
import Dashboard from './pages/Dashboard'
import Projects from './pages/Projects'
import ProjectDetail from './pages/ProjectDetail'
import Clients from './pages/Clients'
// Карта (maplibre) тяжёлая — грузим раздел покрытия отдельным чанком
const Coverage = lazy(() => import('./pages/Coverage'))
const CoverageMap = lazy(() => import('./pages/CoverageMap'))
const CoverageObject = lazy(() => import('./pages/CoverageObject'))
// Мастер первичной настройки — нужен только один раз на свежей установке, остальным не грузим.
const OnboardingWizard = lazy(() => import('./pages/Onboarding'))
import Catalog from './pages/Catalog'
import WorksPrice from './pages/WorksPrice'
import Handbook from './pages/Handbook'
import Settings from './pages/Settings'
import Login from './pages/Login'
import Users from './pages/Users'
import ServerSetup from './pages/ServerSetup'
import Chats from './pages/Chats'
import Profile from './pages/Profile'
import Maintenance from './pages/Maintenance'
import PageShell from './components/PageShell'
import PharosShimmer from './components/PharosShimmer'
import { t } from './i18n'

/** Версия с сервера (/api/health) — та же цифра, что в «Настройки → Обновления» */
function useServerVersion() {
  const [version, setVersion] = useState('')
  useEffect(() => {
    const load = () => api.health().then(r => r.version && setVersion(r.version)).catch(() => null)
    load()
    const id = window.setInterval(load, 5 * 60_000)
    window.addEventListener('focus', load)
    return () => {
      window.clearInterval(id)
      window.removeEventListener('focus', load)
    }
  }, [])
  return version
}

function useCompactShell() {
  const native = isNativeApp()
  const [compact, setCompact] = useState(
    () => native || (typeof window !== 'undefined' && window.matchMedia('(max-width: 900px)').matches),
  )
  useEffect(() => {
    if (native) {
      setCompact(true)
      return
    }
    const mq = window.matchMedia('(max-width: 900px)')
    const onChange = () => setCompact(mq.matches)
    onChange()
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [native])
  return compact
}

function Shell() {
  const { user, loading, isAdmin, canEdit, can } = useAuth()
  const canUsers = can('users.manage') || can('roles.manage')
  const canCatalog = can('catalog.view')
  useRealtimeSync(!!user)

  if (loading) return <div className="empty">{t('Загрузка...')}</div>
  if (needsServerSetup()) return <Navigate to="/server" replace />
  if (!user) return <Navigate to="/login" replace />
  if (user.maintenance_mode && !can('system.updates')) return <Navigate to="/maintenance" replace />

  return (
    <LocaleProvider>
      <AndroidVersionGate>
        <ShellNav
          user={user}
          isAdmin={isAdmin}
          canEdit={canEdit}
        />
      </AndroidVersionGate>
    </LocaleProvider>
  )
}

function NavItem({
  to, end, icon, label, badge, onNavigate, tourId,
}: {
  to: string
  end?: boolean
  icon: string
  label: string
  badge?: number
  onNavigate?: () => void
  tourId?: string
}) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
      onClick={() => onNavigate?.()}
      data-tour={tourId}
    >
      <span className="nav-link-icon"><NavIcon name={icon} /></span>
      <span className="nav-link-label">{label}</span>
      {badge != null && badge > 0 && (
        <span className="nav-unread-badge">{badge > 99 ? '99+' : badge}</span>
      )}
    </NavLink>
  )
}

function ShellNav({
  user, isAdmin, canEdit,
}: {
  user: NonNullable<ReturnType<typeof useAuth>['user']>
  isAdmin: boolean
  canEdit: boolean
}) {
  const { tk, roleLabel } = useLocale()
  const { logout, can } = useAuth()
  const canUsers = can('users.manage') || can('roles.manage')
  const canUpdates = can('system.updates')
  const canCatalog = can('catalog.view')
  const [chatUnread, setChatUnread] = useState(0)
  const [menuOpen, setMenuOpen] = useState(false)
  const compact = useCompactShell()
  const native = isNativeApp()
  const mobileUI = useMobileUI()
  const branding = useBranding()
  const defaultBrand = isDefaultBrand(branding.siteName)
  const footerText = defaultBrand ? '' : branding.siteName
  const version = useServerVersion()
  const closeMenu = useCallback(() => setMenuOpen(false), [])

  const loadChatUnread = useCallback(() => {
    api.chats.unreadTotal()
      .then(r => setChatUnread(r.total || 0))
      .catch(() => setChatUnread(0))
  }, [])

  useEffect(() => { loadChatUnread() }, [loadChatUnread])
  useSyncReload(loadChatUnread, ['chats'])

  useEffect(() => {
    if (!menuOpen) return
    window.dispatchEvent(new Event('proworks:drawer-open'))
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') closeMenu()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [menuOpen, closeMenu])

  useEffect(() => {
    const onTourOpenMenu = () => setMenuOpen(true)
    window.addEventListener('proworks:tour-open-menu', onTourOpenMenu)
    return () => window.removeEventListener('proworks:tour-open-menu', onTourOpenMenu)
  }, [])

  const nav = (
    <nav>
      <NavItem to="/" end icon="dashboard" label={tk('dashboard')} onNavigate={closeMenu} tourId="nav-dashboard" />
      <NavItem to="/projects" icon="projects" label={tk('projects')} onNavigate={closeMenu} tourId="nav-projects" />
      <NavItem to="/chats" icon="chats" label={tk('chats')} badge={chatUnread} onNavigate={closeMenu} />
      <NavItem to="/clients" icon="clients" label={tk('clients')} onNavigate={closeMenu} />
      {canCatalog && (
        <>
          <NavItem to="/catalog" icon="catalog" label={tk('catalog')} onNavigate={closeMenu} tourId="nav-catalog" />
          <NavItem to="/works-price" icon="works" label={tk('worksPrice')} onNavigate={closeMenu} />
        </>
      )}
      <NavItem to="/handbook" icon="handbook" label={tk('handbook')} onNavigate={closeMenu} />
      {canUsers && <NavItem to="/users" icon="users" label={tk('users')} onNavigate={closeMenu} />}
      <NavItem to="/settings" icon="settings" label={tk('settings')} onNavigate={closeMenu} />
    </nav>
  )

  return (
    <div className={`layout${compact ? ' layout-compact' : ''}${native ? ' layout-native' : ''}${mobileUI && !native ? ' layout-mobile' : ''}${menuOpen ? ' menu-open' : ''}`}>
      <ForcePasswordChange />
      <NotificationToasts />
      {/* Docker self-update — только веб-портал; APK сравнивает версию с /api/health */}
      {canUpdates && !isNativeApp() && <UpdateAvailablePrompt />}

      {compact && (
        <header className="app-topbar">
          <Link to="/" className="brand-block app-topbar-brand" title={t('На панель управления')} onClick={closeMenu}>
            <img src={APP_LOGO} alt="" aria-hidden="true" className="brand-logo brand-logo-app" decoding="async" />
            <div className="logo">Alexandria</div>
          </Link>
          <button
            type="button"
            className="app-menu-btn"
            aria-label={t('Меню')}
            aria-expanded={menuOpen}
            onClick={() => {
              window.dispatchEvent(new Event('proworks:drawer-open'))
              setMenuOpen(v => !v)
            }}
          >
            <span className="app-menu-btn-bars" aria-hidden="true">
              <span />
              <span />
              <span />
            </span>
          </button>
        </header>
      )}

      {compact && menuOpen && (
        <button type="button" className="app-drawer-backdrop" aria-label={t('Закрыть меню')} onClick={closeMenu} />
      )}

      <aside className={`sidebar${compact ? ' sidebar-drawer' : ''}${compact && menuOpen ? ' is-open' : ''}`}>
        {!compact && (
          <>
            <Link to="/" className="brand-block" title={t('На панель управления')}>
              <img src={APP_LOGO} alt="" aria-hidden="true" className="brand-logo brand-logo-app" decoding="async" />
              <div className="logo">Alexandria</div>
            </Link>
            <div className="logo-sub">{tk('subtitle')}</div>
          </>
        )}
        {compact && (
          <div className="sidebar-drawer-head">
            <div className="logo">Alexandria</div>
            <div className="logo-sub" style={{ margin: '4px 0 0' }}>{tk('subtitle')}</div>
          </div>
        )}
        {nav}
        <div className="sidebar-bottom">
          <div className="sidebar-user">
            <div className="sidebar-user-name">{user.full_name || user.username}</div>
            {(user.full_name || user.username) !== ((user.role_name ? t(user.role_name) : roleLabel(user.role))) && (
              <div className="sidebar-user-role">{(user.role_name ? t(user.role_name) : roleLabel(user.role))}</div>
            )}
          </div>
          {/* Веб-портал: выход в сайдбаре. В APK — только в настройках (не трогаем). */}
          {!native && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              style={{ width: '100%', marginBottom: 10 }}
              onClick={() => {
                closeMenu()
                logout()
              }}
            >
              {tk('logout')}
            </button>
          )}
          <div className="sidebar-footer">
            ALEXANDRIA{version ? ` v.${version}` : ''}
            {footerText && <><br />{footerText}</>}
          </div>
          <div className="sidebar-social">
            <a
              className="sidebar-social-link is-telegram"
              href="https://t.me/marshall033"
              target="_blank"
              rel="noopener noreferrer"
              aria-label="Telegram"
              title="Telegram"
            >
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
                <path d="M21 4L3 11.5l6 2M21 4L17 20l-8-6.5M21 4L9 13.5" />
              </svg>
            </a>
            <a
              className="sidebar-social-link is-github"
              href="https://github.com/marshall-033/alexandria"
              target="_blank"
              rel="noopener noreferrer"
              aria-label="GitHub"
              title="GitHub"
            >
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
                <path d="M9 19c-5 1.5-5-2.5-7-3m14 6v-3.87a3.37 3.37 0 0 0-.94-2.61c3.14-.35 6.44-1.54 6.44-7A5.44 5.44 0 0 0 20 4.77 5.07 5.07 0 0 0 19.91 1S18.73.65 16 2.48a13.38 13.38 0 0 0-7 0C6.27.65 5.09 1 5.09 1A5.07 5.07 0 0 0 5 4.77a5.44 5.44 0 0 0-1.5 3.78c0 5.42 3.3 6.61 6.44 7A3.37 3.37 0 0 0 9 18.13V22" />
              </svg>
            </a>
          </div>
        </div>
      </aside>

      <main className="main">
        <Routes>
          <Route element={<PageShell />}>
            <Route path="/" element={<Dashboard />} />
            <Route path="/projects" element={<Projects />} />
            <Route path="/projects/:id" element={<ProjectDetail />} />
            <Route path="/chats" element={<Chats />} />
            <Route path="/profile/:id" element={<Profile />} />
            <Route path="/clients" element={<Clients />} />
            <Route path="/projects/coverage" element={<Suspense fallback={null}><Coverage /></Suspense>} />
            <Route path="/projects/coverage/:regionId" element={<Suspense fallback={null}><CoverageMap /></Suspense>} />
            <Route path="/projects/coverage/:regionId/object/:houseId" element={<Suspense fallback={null}><CoverageObject /></Suspense>} />
            <Route path="/clients/coverage/*" element={<Navigate to="/projects/coverage" replace />} />
            <Route path="/coverage/*" element={<Navigate to="/projects/coverage" replace />} />
            <Route path="/catalog" element={canCatalog ? <Catalog /> : <Navigate to="/" />} />
            <Route path="/works-price" element={canCatalog ? <WorksPrice /> : <Navigate to="/" />} />
            <Route path="/handbook" element={<Handbook />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/users" element={canUsers ? <Users /> : <Navigate to="/" />} />
          </Route>
        </Routes>
        {native && <div className="main-footer">{footerText}</div>}
      </main>
    </div>
  )
}

function LoginGate() {
  if (needsServerSetup()) return <Navigate to="/server" replace />
  return <Login />
}

/**
 * Мастер первичной настройки. Проверяется до логина — на свежей установке
 * сразу открывается wizard, без запроса логина/пароля бутстрап-админа.
 */
function OnboardingGate({ children }: { children: React.ReactNode }) {
  const skip = needsServerSetup() // нет адреса сервера — ещё нечего спрашивать
  const [state, setState] = useState<'loading' | 'ok' | 'need'>(skip ? 'ok' : 'loading')

  useEffect(() => {
    if (skip) return
    let cancelled = false
    api.onboarding
      .status()
      .then(s => {
        if (!cancelled) setState(s.completed ? 'ok' : 'need')
      })
      .catch(() => {
        // Сбой самой проверки (не её результат) — не запираем уже работающую установку.
        if (!cancelled) setState('ok')
      })
    return () => {
      cancelled = true
    }
  }, [skip])

  if (state === 'loading') return <div className="empty">{t('Загрузка...')}</div>
  if (state === 'need') {
    return (
      <Suspense fallback={<div className="empty">{t('Загрузка...')}</div>}>
        <OnboardingWizard onDone={() => setState('ok')} />
      </Suspense>
    )
  }
  return <TourProvider>{children}</TourProvider>
}

export default function App() {
  return (
    <AuthProvider>
      <PharosShimmer />
      <OnboardingGate>
        <Routes>
          <Route path="/server" element={<ServerSetup />} />
          <Route path="/maintenance" element={<Maintenance />} />
          <Route path="/login" element={<LoginGate />} />
          <Route path="/*" element={<Shell />} />
        </Routes>
      </OnboardingGate>
    </AuthProvider>
  )
}
