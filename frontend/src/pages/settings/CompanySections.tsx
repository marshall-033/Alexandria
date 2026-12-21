import { useEffect, useState } from 'react'
import { api } from '../../api'
import { CompanySettings } from '../../types'
import { LANGS } from '../../locale'
import { t } from '../../i18n'

type Form = Partial<CompanySettings>
type SetField = (key: keyof CompanySettings, value: string | number) => void

export interface CompanyFormProps {
  form: Form
  set: SetField
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="form-group">
      <label>{label}</label>
      {children}
      {hint && <div className="settings-field-hint">{hint}</div>}
    </div>
  )
}

function TextField({ form, set, name, label, ...rest }: CompanyFormProps & {
  name: keyof CompanySettings
  label: string
  placeholder?: string
  inputMode?: 'numeric' | 'tel' | 'email'
}) {
  return (
    <Field label={label}>
      <input value={String(form[name] ?? '')} onChange={e => set(name, e.target.value)} {...rest} />
    </Field>
  )
}

function NumField({ form, set, name, label, placeholder }: CompanyFormProps & {
  name: keyof CompanySettings
  label: string
  placeholder?: string
}) {
  const v = form[name]
  return (
    <Field label={label}>
      <input inputMode="numeric" placeholder={placeholder} value={v == null ? '' : String(v)}
        onChange={e => {
          const tt = e.target.value.replace(/[^0-9]/g, '')
          set(name, (tt === '' ? null : Number(tt)) as never)
        }} />
    </Field>
  )
}

export function CompanySection({ form, set, onLogoUploaded }: CompanyFormProps & { onLogoUploaded: (s: CompanySettings) => void }) {
  const [logoBusy, setLogoBusy] = useState(false)
  const [logoError, setLogoError] = useState('')

  const uploadLogo = async (file?: File | null) => {
    if (!file) return
    setLogoBusy(true)
    setLogoError('')
    try {
      onLogoUploaded(await api.settings.uploadLogo(file))
    } catch (e) {
      setLogoError(e instanceof Error ? e.message : t('Не удалось загрузить логотип'))
    } finally {
      setLogoBusy(false)
    }
  }

  return (
    <>
      <section className="card settings-card">
        <h2 className="settings-card-title">{t('Название и логотип')}</h2>
        <p className="settings-card-hint">{t('Логотип ставится в шапку КП, договоров и других документов. Логотип Alexandria в меню не меняется.')}</p>
        <TextField form={form} set={set} name="company_name" label={t('Название компании')} />
        <Field label={t('Логотип')} hint={logoError || t('PNG, JPG, WEBP или GIF до 15 МБ. Сохраняется сразу после загрузки.')}>
          <div className="settings-logo-row">
            <img src={form.logo_url || '/alexandria-logo.png'} alt={form.company_name || t('Логотип')} className="settings-logo-preview" />
            <label className={`btn btn-secondary btn-sm${logoBusy ? ' disabled' : ''}`}>
              {logoBusy ? t('Загрузка…') : t('Загрузить логотип')}
              <input
                type="file"
                hidden
                accept="image/png,image/jpeg,image/webp,image/gif"
                disabled={logoBusy}
                onChange={e => {
                  void uploadLogo(e.target.files?.[0])
                  e.currentTarget.value = ''
                }}
              />
            </label>
          </div>
        </Field>
        <GostFontField />
        {LANGS.length > 1 && <Field label={t('Язык интерфейса и документов')}>
          <select value={form.language || 'ru'} onChange={e => set('language', e.target.value)}>
            {LANGS.map(l => <option key={l.code} value={l.code}>{l.name}</option>)}
          </select>
        </Field>}
      </section>

      <section className="card settings-card">
        <h2 className="settings-card-title">{t('Реквизиты')}</h2>
        <p className="settings-card-hint">{t('Подставляются в КП, договор, акт и счёт. Пустые поля в документах остаются линией для заполнения от руки.')}</p>
        <TextField form={form} set={set} name="legal_name" label={t('Полное наименование')} placeholder={t('ООО «Ромашка» или ИП Иванов Иван Иванович')} />
        <div className="form-row">
          <TextField form={form} set={set} name="inn" label={t('ИНН')} inputMode="numeric" />
          <TextField form={form} set={set} name="kpp" label={t('КПП (для ООО)')} inputMode="numeric" />
        </div>
        <div className="form-row">
          <TextField form={form} set={set} name="ogrn" label={t('ОГРН / ОГРНИП')} inputMode="numeric" />
          <TextField form={form} set={set} name="phone" label={t('Телефон')} inputMode="tel" />
        </div>
        <TextField form={form} set={set} name="email" label="Email" inputMode="email" />
        <TextField form={form} set={set} name="address" label={t('Юридический адрес')} />
      </section>

      <section className="card settings-card">
        <h2 className="settings-card-title">{t('Подпись в документах')}</h2>
        <div className="form-row">
          <TextField form={form} set={set} name="signer_title" label={t('Должность')} placeholder={t('Генеральный директор')} />
          <TextField form={form} set={set} name="signer_name" label={t('ФИО полностью')} placeholder={t('Иванов Иван Иванович')} />
        </div>
        <TextField form={form} set={set} name="signer_basis" label={t('Действует на основании')} placeholder={t('Устава')} />
      </section>

      <section className="card settings-card">
        <h2 className="settings-card-title">{t('Банк')}</h2>
        <TextField form={form} set={set} name="bank_name" label={t('Банк')} />
        <div className="form-row">
          <TextField form={form} set={set} name="bank_bik" label={t('БИК')} inputMode="numeric" />
          <TextField form={form} set={set} name="bank_corr_account" label={t('Корр. счёт')} inputMode="numeric" />
        </div>
        <TextField form={form} set={set} name="bank_account" label={t('Расчётный счёт')} inputMode="numeric" />
      </section>

      <section className="card settings-card">
        <h2 className="settings-card-title">{t('Условия по умолчанию')}</h2>
        <p className="settings-card-hint">{t('Для договора и КП. Пусто — значения в скобках.')}</p>
        <div className="form-row">
          <NumField form={form} set={set} name="advance_pct" label={t('Аванс, %')} placeholder="30" />
          <NumField form={form} set={set} name="work_days" label={t('Срок работ, рабочих дней')} placeholder={t('прочерк')} />
        </div>
        <div className="form-row">
          <NumField form={form} set={set} name="warranty_months" label={t('Гарантия, месяцев')} placeholder="12" />
          <NumField form={form} set={set} name="offer_valid_days" label={t('КП действует, дней')} placeholder="14" />
        </div>
      </section>

      <section className="card settings-card">
        <h2 className="settings-card-title">{t('Безопасность')}</h2>
        <p className="settings-card-hint">{t('Сотрудники будут обязаны сменить пароль по истечении срока. Новый пароль должен отличаться от старого.')}</p>
        <Field label={t('Смена пароля')}>
          <select
            value={String(form.password_max_age_days ?? 90)}
            onChange={e => set('password_max_age_days', Number(e.target.value))}
          >
            <option value="0">{t('Не требовать')}</option>
            <option value="30">{t('Каждые 30 дней')}</option>
            <option value="60">{t('Каждые 60 дней')}</option>
            <option value="90">{t('Каждые 90 дней')}</option>
            <option value="180">{t('Каждые 180 дней')}</option>
            <option value="365">{t('Раз в год')}</option>
          </select>
        </Field>
      </section>
    </>
  )
}

const VAT_OPTIONS = [0, 0.05, 0.07, 0.1, 0.2, 0.22]

export function EstimateSection({ form, set }: CompanyFormProps) {
  const currencySymbol = form.currency === 'USD' ? '$' : '₽'
  return (
    <section className="card settings-card">
      <h2 className="settings-card-title">{t('Расчёт сметы')}</h2>
      <p className="settings-card-hint">{t('Действует для новых и пересчитанных смет всех объектов.')}</p>
      <div className="form-row">
        <Field label={t('Валюта')}>
          <select value={form.currency || 'RUB'} onChange={e => set('currency', e.target.value)}>
            <option value="RUB">{t('Рубль (₽)')}</option>
            <option value="USD">{t('Доллар ($)')}</option>
          </select>
        </Field>
        <Field label={t('НДС')} hint={t('Цены в смете без НДС; ставка добавляется к итогу в объекте и в PDF.')}>
          <select value={String(form.vat_rate ?? 0)} onChange={e => set('vat_rate', Number(e.target.value))}>
            {VAT_OPTIONS.map(v => (
              <option key={v} value={String(v)}>{v === 0 ? t('Без НДС') : t('НДС {v0}%', { v0: Math.round(v * 100) })}</option>
            ))}
          </select>
        </Field>
      </div>
      <div className="form-row">
        <Field label={t('Ставка за точку, {v0}', { v0: currencySymbol })}>
          <input type="number" min={0} value={form.work_rate_per_point ?? 800} onChange={e => set('work_rate_per_point', +e.target.value)} />
        </Field>
        <Field label={t('Наценка на материалы, %')}>
          <input
            type="number"
            min={0}
            step="0.1"
            value={Math.round((form.material_margin ?? 0.15) * 1000) / 10}
            onChange={e => set('material_margin', +e.target.value / 100)}
          />
        </Field>
      </div>
    </section>
  )
}

const SLA_FIELDS: { key: keyof CompanySettings; label: string; fallback: number }[] = [
  { key: 'sla_estimate_days', label: t('Подготовка сметы'), fallback: 3 },
  { key: 'sla_docs_days', label: t('Подписание документов'), fallback: 5 },
  { key: 'sla_waiting_days', label: t('Ожидание старта'), fallback: 30 },
  { key: 'sla_install_days', label: t('Монтаж'), fallback: 14 },
  { key: 'sla_review_days', label: t('Проверка после монтажа'), fallback: 3 },
]

export function CrmSection({ form, set }: CompanyFormProps) {
  return (
    <section className="card settings-card">
      <h2 className="settings-card-title">{t('Сроки по этапам')}</h2>
      <p className="settings-card-hint">
        {t('Когда объект переходит на этап, создаётся задача с этим сроком в днях.')}
      </p>
      <div className="settings-sla-list">
        {SLA_FIELDS.map(f => (
          <label key={f.key} className="settings-sla-row">
            <span>{f.label}</span>
            <span className="settings-sla-input">
              <input type="number" min={1} value={Number(form[f.key] ?? f.fallback)} onChange={e => set(f.key, +e.target.value)} />
              <span className="settings-muted">{t('дн.')}</span>
            </span>
          </label>
        ))}
      </div>
    </section>
  )
}

/** Шрифт ISOCPEUR для чертежей по ГОСТ: в поставку не входит (лицензия Autodesk), загружается из AutoCAD */
function GostFontField() {
  const [st, setSt] = useState<{ installed: boolean; name: string | null } | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { api.settings.gostFont().then(setSt).catch(() => setSt(null)) }, [])
  const run = async (f: () => Promise<{ installed: boolean; name: string | null }>) => {
    setBusy(true)
    setErr('')
    try { setSt(await f()) } catch (e) { setErr(e instanceof Error ? e.message : t('Не удалось')) } finally { setBusy(false) }
  }
  return (
    <Field label={t('Шрифт чертежей ГОСТ')}
      hint={err || t('ISOCPEUR.TTF (ГОСТ 2.304) — из папки Fonts AutoCAD. Без него комплект РД в PDF собирается черновым шрифтом.')}>
      <div className="settings-logo-row">
        <span className={st?.installed ? 'settings-font-ok' : 'settings-font-missing'}>
          {st == null ? '…' : st.installed ? t('Загружен: {v0}', { v0: st.name }) : t('Не загружен')}
        </span>
        <label className={`btn btn-secondary btn-sm${busy ? ' disabled' : ''}`}>
          {busy ? t('Загрузка…') : st?.installed ? t('Заменить') : t('Загрузить TTF')}
          <input type="file" hidden accept=".ttf,.TTF,font/ttf" disabled={busy}
            onChange={e => {
              const f = e.target.files?.[0]
              e.currentTarget.value = ''
              if (f) void run(() => api.settings.uploadGostFont(f))
            }} />
        </label>
        {st?.installed && (
          <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => void run(api.settings.deleteGostFont)}>
            {t('Удалить')}
          </button>
        )}
      </div>
    </Field>
  )
}
