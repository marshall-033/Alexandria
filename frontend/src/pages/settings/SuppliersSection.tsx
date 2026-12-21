import { useCallback, useEffect, useState } from 'react'
import {
  Supplier,
  SupplierInput,
  SupplierOffer,
  SupplierSettings,
  SupplierTestResult,
  suppliersApi,
} from '../../suppliersApi'
import { t } from '../../i18n'

const money = (x: number) => new Intl.NumberFormat('ru-RU').format(x) + ' ₽'
const errText = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback)
const hostOf = (u: string) => {
  try {
    return new URL(u).host
  } catch {
    return u
  }
}

const DAY_OPTIONS: { v: number; label: string }[] = [
  { v: 1, label: t('каждый день') },
  { v: 3, label: t('раз в 3 дня') },
  { v: 7, label: t('раз в неделю') },
  { v: 14, label: t('раз в 2 недели') },
  { v: 30, label: t('раз в месяц') },
]

function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T
  options: { v: T; label: string }[]
  onChange: (v: T) => void
  label: string
}) {
  return (
    <div className="settings-segmented" role="radiogroup" aria-label={label}>
      {options.map(o => (
        <button
          key={o.v}
          type="button"
          role="radio"
          aria-checked={value === o.v}
          className={value === o.v ? 'active' : ''}
          onClick={() => onChange(o.v)}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export default function SuppliersSection() {
  const [settings, setSettings] = useState<SupplierSettings | null>(null)
  const [suppliers, setSuppliers] = useState<Supplier[] | null>(null)
  const [settingsErr, setSettingsErr] = useState('')
  const [listErr, setListErr] = useState('')
  const [edit, setEdit] = useState<{ supplier: Supplier | null } | null>(null)
  const [goods, setGoods] = useState<Supplier | null>(null)

  const loadSettings = useCallback(() => {
    suppliersApi.settings().then(setSettings).catch(() => null)
  }, [])

  const loadSuppliers = useCallback(() => {
    suppliersApi
      .list()
      .then(list => {
        setSuppliers(list)
        setListErr('')
      })
      .catch(e => setListErr(errText(e, t('Не удалось загрузить поставщиков'))))
  }, [])

  useEffect(() => {
    loadSettings()
    loadSuppliers()
  }, [loadSettings, loadSuppliers])

  // Пока идёт сверка — опрашиваем настройки каждые 4 с, потом перечитываем список
  useEffect(() => {
    if (!settings?.running) return
    let stopped = false
    let timer: number | undefined
    const tick = async () => {
      try {
        const s = await suppliersApi.settings()
        if (stopped) return
        setSettings(s)
        if (s.running) timer = window.setTimeout(() => void tick(), 4000)
        else loadSuppliers()
      } catch {
        /* ignore */
      }
    }
    timer = window.setTimeout(() => void tick(), 4000)
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [settings?.running, loadSuppliers])

  const patchSettings = async (patch: Partial<SupplierSettings>) => {
    if (!settings) return
    const prev = settings
    setSettingsErr('')
    setSettings({ ...prev, ...patch })
    try {
      setSettings(await suppliersApi.updateSettings(patch))
    } catch (e) {
      setSettings(prev)
      setSettingsErr(errText(e, t('Не удалось сохранить настройку')))
    }
  }

  const syncNow = async () => {
    setSettingsErr('')
    try {
      const r = await suppliersApi.sync()
      if (r.started) setSettings(s => (s ? { ...s, running: true } : s))
    } catch (e) {
      setSettingsErr(errText(e, t('Не удалось запустить сверку')))
      loadSettings()
    }
  }

  const toggleEnabled = async (s: Supplier, enabled: boolean) => {
    setSuppliers(list => (list ? list.map(x => (x.id === s.id ? { ...x, enabled } : x)) : list))
    try {
      await suppliersApi.update(s.id, { enabled })
    } catch (e) {
      setListErr(errText(e, t('Не удалось изменить поставщика')))
      loadSuppliers()
    }
  }

  const removeSupplier = async (s: Supplier) => {
    if (!window.confirm(t('Удалить поставщика «{v0}»?', { v0: s.name }))) return
    try {
      await suppliersApi.remove(s.id)
      loadSuppliers()
    } catch (e) {
      setListErr(errText(e, t('Не удалось удалить поставщика')))
    }
  }

  return (
    <>
      <section className="card settings-card">
        <h2 className="settings-card-title">{t('Автообновление цен')}</h2>
        <p className="settings-card-hint">
          {t('Александрия сама заходит на сайты поставщиков, находит товары по артикулу и обновляет цены в каталоге. Пароли хранятся на вашем сервере в зашифрованном виде.')}
        </p>
        {!settings ? (
          <p className="settings-card-hint">{t('Загрузка…')}</p>
        ) : (
          <>
            <label className="switch" style={{ marginBottom: 10 }}>
              <input
                type="checkbox"
                style={{ width: 'auto', flex: 'none' }}
                checked={settings.price_auto_update}
                onChange={e => void patchSettings({ price_auto_update: e.target.checked })}
              />
              <span>{t('Автоматически обновлять цены материалов')}</span>
            </label>
            <div className="form-group">
              <label>{t('Как часто')}</label>
              <select
                value={settings.price_update_days}
                onChange={e => void patchSettings({ price_update_days: Number(e.target.value) })}
              >
                {DAY_OPTIONS.map(o => (
                  <option key={o.v} value={o.v}>
                    {o.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>{t('Какую цену брать')}</label>
              <Segmented
                label={t('Какую цену брать')}
                value={settings.price_policy}
                options={[
                  { v: 'min', label: t('Самую низкую') },
                  { v: 'priority', label: t('По приоритету поставщиков') },
                ]}
                onChange={v => void patchSettings({ price_policy: v })}
              />
            </div>
            <p className="settings-card-hint" style={{ marginBottom: 10 }}>
              {t('Последняя сверка:')}{' '}
              {settings.price_last_run_at
                ? new Date(settings.price_last_run_at).toLocaleString('ru-RU')
                : t('ещё не было')}
            </p>
            <div className="settings-actions">
              <button
                type="button"
                className="btn btn-primary"
                disabled={settings.running}
                onClick={() => void syncNow()}
              >
                {settings.running ? t('Идёт сверка…') : t('Сверить сейчас')}
              </button>
              {settingsErr && (
                <span className="settings-warn" style={{ fontSize: 13 }}>
                  {settingsErr}
                </span>
              )}
            </div>
          </>
        )}
      </section>

      <section className="card settings-card">
        <h2 className="settings-card-title">{t('Поставщики')}</h2>
        {listErr && <div className="onboarding-error">{listErr}</div>}
        {suppliers === null ? (
          <p className="settings-card-hint">{t('Загрузка списка…')}</p>
        ) : (
          <div className="settings-region-list">
            {suppliers.length === 0 && (
              <p className="settings-card-hint" style={{ margin: 0 }}>
                {t('Поставщиков пока нет — добавьте первый сайт, цены будут браться оттуда.')}
              </p>
            )}
            {suppliers.map(s => (
              <div key={s.id} className="settings-region-row" style={{ alignItems: 'center', gap: 10 }}>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div className="settings-region-name">{s.name}</div>
                  <div className="settings-region-meta">
                    {hostOf(s.site_url)} {t('· цен:')} {s.offers_ok} {t('· не найдено:')} {s.offers_not_found} {t('· ошибок:')} {s.offers_error}
                  </div>
                  {s.last_status && (
                    <div className="settings-region-meta">{s.last_status}</div>
                  )}
                </div>
                <label className="switch" title={s.enabled ? t('Включён') : t('Выключен')}>
                  <input
                    type="checkbox"
                style={{ width: 'auto', flex: 'none' }}
                    checked={s.enabled}
                    onChange={e => void toggleEnabled(s, e.target.checked)}
                  />
                  <span className="settings-muted" style={{ fontSize: 12 }}>
                    {t('вкл.')}
                  </span>
                </label>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setEdit({ supplier: s })}>
                  {t('Изменить')}
                </button>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setGoods(s)}>
                  {t('Товары')}
                </button>
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  title={t('Удалить')}
                  onClick={() => void removeSupplier(s)}
                >
                  ✕
                </button>
              </div>
            ))}
          </div>
        )}
        <button type="button" className="btn btn-secondary" onClick={() => setEdit({ supplier: null })}>
          {t('+ Добавить поставщика')}
        </button>
      </section>

      {edit && (
        <SupplierModal
          supplier={edit.supplier}
          onClose={() => setEdit(null)}
          onSaved={loadSuppliers}
        />
      )}
      {goods && <OffersModal supplier={goods} onClose={() => setGoods(null)} />}
    </>
  )
}

interface FormState {
  name: string
  site_url: string
  search_url: string
  catalog_urls: string
  priority: string
  brands: string
  fetch_mode: 'http' | 'browser'
  auth_type: 'none' | 'form' | 'cookies'
  login_url: string
  login_user: string
  password: string
  clear_password: boolean
  cookies: string
  user_selector: string
  pass_selector: string
  submit_selector: string
  price_selector: string
  price_regex: string
}

function SupplierModal({
  supplier,
  onClose,
  onSaved,
}: {
  supplier: Supplier | null
  onClose: () => void
  onSaved: () => void
}) {
  const [f, setF] = useState<FormState>({
    name: supplier?.name ?? '',
    site_url: supplier?.site_url ?? '',
    search_url: supplier?.search_url ?? '',
    catalog_urls: supplier?.catalog_urls ?? '',
    priority: String(supplier?.priority ?? 100),
    brands: supplier?.brands ?? '',
    fetch_mode: supplier?.fetch_mode ?? 'http',
    auth_type: supplier?.auth_type ?? 'none',
    login_url: supplier?.login_url ?? '',
    login_user: supplier?.login_user ?? '',
    password: '',
    clear_password: false,
    cookies: '',
    user_selector: supplier?.user_selector ?? '',
    pass_selector: supplier?.pass_selector ?? '',
    submit_selector: supplier?.submit_selector ?? '',
    price_selector: supplier?.price_selector ?? '',
    price_regex: supplier?.price_regex ?? '',
  })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [article, setArticle] = useState('')
  const [testBusy, setTestBusy] = useState(false)
  const [testRes, setTestRes] = useState<SupplierTestResult | null>(null)

  const set = <K extends keyof FormState>(k: K, v: FormState[K]) => setF(prev => ({ ...prev, [k]: v }))

  const save = async () => {
    setBusy(true)
    setError('')
    const body: SupplierInput = {
      name: f.name,
      site_url: f.site_url,
      search_url: f.search_url,
      catalog_urls: f.catalog_urls,
      priority: Number(f.priority) || 0,
      brands: f.brands.trim(),
      fetch_mode: f.fetch_mode,
      auth_type: f.auth_type,
      login_url: f.login_url,
      login_user: f.login_user,
      user_selector: f.user_selector,
      pass_selector: f.pass_selector,
      submit_selector: f.submit_selector,
      price_selector: f.price_selector,
      price_regex: f.price_regex,
    }
    if (f.password) body.password = f.password
    if (f.clear_password) body.clear_password = true
    if (f.cookies) body.cookies = f.cookies
    try {
      if (supplier) await suppliersApi.update(supplier.id, body)
      else await suppliersApi.create(body)
      onSaved()
      onClose()
    } catch (e) {
      setError(errText(e, t('Не удалось сохранить поставщика')))
    } finally {
      setBusy(false)
    }
  }

  const runTest = async () => {
    if (!supplier) return
    setTestBusy(true)
    setError('')
    setTestRes(null)
    try {
      setTestRes(await suppliersApi.test(supplier.id, article))
    } catch (e) {
      setError(errText(e, t('Не удалось проверить')))
    } finally {
      setTestBusy(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={busy ? undefined : onClose}>
      <div className="modal" onClick={e => e.stopPropagation()} style={{ width: 'min(640px, 100%)' }}>
        <div className="modal-title">{t('Поставщик')}</div>
        <div className="form-group">
          <label>{t('Название')}</label>
          <input value={f.name} onChange={e => set('name', e.target.value)} placeholder={t('Мегастрой')} />
        </div>
        <div className="form-row">
          <div className="form-group">
            <label>{t('Сайт')}</label>
            <input value={f.site_url} onChange={e => set('site_url', e.target.value)} placeholder="https://site.ru" />
          </div>
          <div className="form-group">
            <label>{t('Приоритет')}</label>
            <input
              inputMode="numeric"
              value={f.priority}
              onChange={e => set('priority', e.target.value.replace(/[^0-9]/g, ''))}
            />
            <div className="settings-field-hint">{t('меньше — важнее')}</div>
          </div>
        </div>
        <div className="form-group">
          <label>{t('Какие бренды сверять')}</label>
          <input value={f.brands} onChange={e => set('brands', e.target.value)} placeholder="SNR, Huawei, BDCOM" />
          <div className="settings-field-hint">{t('через запятую; пусто — все материалы с артикулом')}</div>
        </div>
        <div className="form-group">
          <label>{t('Адрес поиска')}</label>
          <input
            value={f.search_url}
            onChange={e => set('search_url', e.target.value)}
            placeholder="https://site.ru/search?q={q}"
          />
          <div className="settings-field-hint">{'{q}'} {t('— сюда подставится артикул')}</div>
        </div>
        <div className="form-group">
          <label>{t('Страницы каталога')}</label>
          <textarea
            rows={3}
            value={f.catalog_urls}
            onChange={e => set('catalog_urls', e.target.value)}
            placeholder={'https://site.ru/catalog/switches/brand'}
          />
          <div className="settings-field-hint">
            {t('по одной в строке; цены снимаются сразу списком со всех страниц (?page=2, 3…). Можно вместо поиска или вместе с ним')}
          </div>
        </div>
        <div className="form-group">
          <label>{t('Как открывать сайт')}</label>
          <Segmented
            label={t('Как открывать сайт')}
            value={f.fetch_mode}
            options={[
              { v: 'http', label: t('Быстро (без браузера)') },
              { v: 'browser', label: t('Через браузер (для сложных сайтов)') },
            ]}
            onChange={v => set('fetch_mode', v)}
          />
        </div>
        <div className="form-group">
          <label>{t('Вход')}</label>
          <Segmented
            label={t('Вход')}
            value={f.auth_type}
            options={[
              { v: 'none', label: t('Без входа') },
              { v: 'form', label: t('Логин и пароль') },
              { v: 'cookies', label: t('Cookie из браузера') },
            ]}
            onChange={v => set('auth_type', v)}
          />
        </div>

        {f.auth_type === 'form' && (
          <>
            <div className="form-row">
              <div className="form-group">
                <label>{t('Страница входа')}</label>
                <input
                  value={f.login_url}
                  onChange={e => set('login_url', e.target.value)}
                  placeholder="https://site.ru/login"
                />
              </div>
              <div className="form-group">
                <label>{t('Логин')}</label>
                <input value={f.login_user} onChange={e => set('login_user', e.target.value)} />
              </div>
            </div>
            <div className="form-group">
              <label>{t('Пароль')}</label>
              <input
                type="password"
                value={f.password}
                placeholder={supplier?.has_password ? t('••••• сохранён') : ''}
                onChange={e => {
                  set('password', e.target.value)
                  if (e.target.value) set('clear_password', false)
                }}
              />
              {supplier?.has_password && !f.clear_password && (
                <button
                  type="button"
                  className="btn btn-sm btn-secondary"
                  style={{ marginTop: 6, alignSelf: 'flex-start' }}
                  onClick={() => {
                    set('clear_password', true)
                    set('password', '')
                  }}
                >
                  {t('удалить пароль')}
                </button>
              )}
              {f.clear_password && (
                <div className="settings-field-hint">{t('Пароль будет удалён при сохранении.')}</div>
              )}
            </div>
            <details>
              <summary style={{ cursor: 'pointer', fontSize: 13, marginBottom: 8 }}>{t('Тонкая настройка')}</summary>
              <div className="form-row">
                <div className="form-group">
                  <label>{t('Селектор логина')}</label>
                  <input value={f.user_selector} onChange={e => set('user_selector', e.target.value)} placeholder="#login" />
                </div>
                <div className="form-group">
                  <label>{t('Селектор пароля')}</label>
                  <input value={f.pass_selector} onChange={e => set('pass_selector', e.target.value)} placeholder="#pass" />
                </div>
              </div>
              <div className="form-row">
                <div className="form-group">
                  <label>{t('Селектор кнопки')}</label>
                  <input value={f.submit_selector} onChange={e => set('submit_selector', e.target.value)} placeholder="button[type=submit]" />
                </div>
                <div className="form-group">
                  <label>{t('Селектор цены')}</label>
                  <input value={f.price_selector} onChange={e => set('price_selector', e.target.value)} />
                  <div className="settings-field-hint">{t('CSS-селектор цены, если не находится сама')}</div>
                </div>
              </div>
              <div className="form-group">
                <label>{t('Регулярное выражение цены')}</label>
                <input value={f.price_regex} onChange={e => set('price_regex', e.target.value)} placeholder="([\d\s]+) ₽" />
              </div>
            </details>
          </>
        )}

        {f.auth_type === 'cookies' && (
          <div className="form-group">
            <label>Cookie</label>
            <textarea
              rows={4}
              value={f.cookies}
              placeholder={supplier?.has_cookies ? t('сохранены') : ''}
              onChange={e => set('cookies', e.target.value)}
              style={{ width: '100%' }}
            />
            <div className="settings-field-hint">
              {t('Войдите на сайт в браузере, откройте инструменты разработчика → Network, скопируйте заголовок Cookie любого запроса.')}
            </div>
          </div>
        )}

        <div className="form-group">
          <label>{t('Проверка')}</label>
          {supplier ? (
            <div style={{ display: 'flex', gap: 8 }}>
              <input
                value={article}
                placeholder={t('Артикул')}
                onChange={e => setArticle(e.target.value)}
                onKeyDown={e => {
                  if (e.key === 'Enter') void runTest()
                }}
              />
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={testBusy || !article}
                onClick={() => void runTest()}
              >
                {testBusy ? t('Проверка…') : t('Проверить')}
              </button>
            </div>
          ) : (
            <div className="settings-field-hint">{t('сохраните, чтобы проверить')}</div>
          )}
          {testRes && (
            <div className="settings-field-hint">
              {testRes.ok ? (
                <>
                  {t('Найдено:')} {money(testRes.price ?? 0)}
                  {testRes.url && (
                    <>
                      {' — '}
                      <a href={testRes.url} target="_blank" rel="noreferrer">
                        {t('открыть')}
                      </a>
                    </>
                  )}
                </>
              ) : (
                <span className="settings-warn">
                  {testRes.error || testRes.status || t('Не найдено')}
                </span>
              )}
            </div>
          )}
        </div>

        {error && <div className="onboarding-error">{error}</div>}
        <div className="modal-actions">
          <button type="button" className="btn btn-secondary" onClick={onClose} disabled={busy}>
            {t('Отмена')}
          </button>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void save()}>
            {busy ? t('Сохранение…') : t('Сохранить')}
          </button>
        </div>
      </div>
    </div>
  )
}

type OfferFilter = 'all' | 'ok' | 'not_found' | 'error'

function offerStatus(o: SupplierOffer): string {
  if (o.status === 'ok') return t('найдено')
  if (o.status === 'not_found') return t('не найдено')
  if (o.status === 'error') return o.error || t('ошибка')
  return t('ещё не проверялся')
}

function OffersModal({ supplier, onClose }: { supplier: Supplier; onClose: () => void }) {
  const [filter, setFilter] = useState<OfferFilter>('all')
  const [offers, setOffers] = useState<SupplierOffer[] | null>(null)
  const [error, setError] = useState('')
  const [drafts, setDrafts] = useState<Record<number, string>>({})

  const load = useCallback(() => {
    suppliersApi
      .offers(supplier.id)
      .then(list => {
        setOffers(list)
        setError('')
      })
      .catch(e => setError(errText(e, t('Не удалось загрузить товары'))))
  }, [supplier.id])

  useEffect(() => {
    load()
  }, [load])

  const saveArticle = async (o: SupplierOffer) => {
    const value = drafts[o.id] ?? o.article
    if (value === o.article) return
    try {
      const updated = await suppliersApi.updateOffer(supplier.id, o.id, { article: value })
      setOffers(list => (list ? list.map(x => (x.id === o.id ? { ...x, ...updated } : x)) : list))
      setDrafts(d => {
        const next = { ...d }
        delete next[o.id]
        return next
      })
      setError('')
    } catch (e) {
      setError(errText(e, t('Не удалось сохранить артикул')))
    }
  }

  const visible = (offers ?? []).filter(o => filter === 'all' || o.status === filter)

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()} style={{ width: 'min(760px, 100%)' }}>
        <div className="modal-title">{t('Товары поставщика:')} {supplier.name}</div>
        <div className="settings-segmented" role="radiogroup" aria-label={t('Фильтр')} style={{ marginBottom: 10 }}>
          {(
            [
              { v: 'all', label: t('Все') },
              { v: 'ok', label: t('Найдены') },
              { v: 'not_found', label: t('Не найдены') },
              { v: 'error', label: t('Ошибки') },
            ] as { v: OfferFilter; label: string }[]
          ).map(o => (
            <button
              key={o.v}
              type="button"
              role="radio"
              aria-checked={filter === o.v}
              className={filter === o.v ? 'active' : ''}
              onClick={() => setFilter(o.v)}
            >
              {o.label}
            </button>
          ))}
        </div>
        {error && <div className="onboarding-error">{error}</div>}
        <div style={{ maxHeight: '60vh', overflow: 'auto' }}>
          {offers === null ? (
            <p className="settings-card-hint">{t('Загрузка…')}</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>{t('Материал')}</th>
                  <th>{t('Артикул')}</th>
                  <th>{t('Цена')}</th>
                  <th>{t('Статус')}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {visible.length === 0 && (
                  <tr>
                    <td colSpan={5} className="settings-muted">
                      {t('Нет товаров по этому фильтру.')}
                    </td>
                  </tr>
                )}
                {visible.map(o => (
                  <tr key={o.id}>
                    <td>{o.material_name}</td>
                    <td>
                      <input
                        value={drafts[o.id] ?? o.article}
                        onChange={e => setDrafts(d => ({ ...d, [o.id]: e.target.value }))}
                        onBlur={() => void saveArticle(o)}
                        style={{ width: 120 }}
                      />
                    </td>
                    <td>{o.price != null ? money(o.price) : '—'}{o.price != null && (o.pack_qty ?? 1) > 1 ? <div className="settings-muted" style={{ fontSize: 12 }}>{t('за {v0} ед. → {v1} за ед.', { v0: o.pack_qty, v1: money(o.price / (o.pack_qty ?? 1)) })}</div> : null}</td>
                    <td className={o.status === 'error' ? 'settings-warn' : undefined}>
                      {offerStatus(o)}
                    </td>
                    <td>
                      {o.url && (
                        <a href={o.url} target="_blank" rel="noreferrer">
                          {t('открыть')}
                        </a>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        <div className="modal-actions">
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            {t('Закрыть')}
          </button>
        </div>
      </div>
    </div>
  )
}
