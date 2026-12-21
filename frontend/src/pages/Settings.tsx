import { useEffect, useMemo, useState } from 'react'
import { useLocation, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { useLocale } from '../locale'
import { CompanySettings } from '../types'
import { CompanySection, CrmSection, EstimateSection } from './settings/CompanySections'
import CoverageSection from './settings/CoverageSection'
import HelpSection from './settings/HelpSection'
import ProfileSection from './settings/ProfileSection'
import SuppliersSection from './settings/SuppliersSection'
import SystemSection, { UpdateInstallNav } from './settings/SystemSection'
import { t } from '../i18n'

type SectionKey = 'profile' | 'company' | 'estimate' | 'suppliers' | 'crm' | 'coverage' | 'system' | 'help'

const SECTIONS: { key: SectionKey; label: string; hint: string; perm?: string }[] = [
  { key: 'profile', label: t('Профиль'), hint: t('Имя, контакты, аватар, тема') },
  { key: 'company', label: t('Компания'), hint: t('Название, логотип, реквизиты, банк'), perm: 'settings.company' },
  { key: 'estimate', label: t('Смета'), hint: t('Валюта, НДС, ставка, наценка'), perm: 'settings.company' },
  { key: 'suppliers', label: t('Поставщики и цены'), hint: t('Автообновление цен по сайтам поставщиков'), perm: 'settings.company' },
  { key: 'crm', label: t('Сроки этапов'), hint: t('Сроки задач по статусам объекта'), perm: 'settings.company' },
  { key: 'coverage', label: t('Регионы покрытия'), hint: t('Добавить офлайн-карту и адреса нового региона'), perm: 'coverage.regions' },
  { key: 'system', label: t('Обслуживание и обновления'), hint: t('Версия портала'), perm: 'system.updates' },
  { key: 'help', label: t('Помощь'), hint: t('Руководство, Android, обратная связь') },
]

/** Разделы, которые правят общую форму настроек компании, и их поля */
const SECTION_FIELDS: Partial<Record<SectionKey, (keyof CompanySettings)[]>> = {
  company: ['company_name', 'language', 'inn', 'phone', 'email', 'address', 'bank_name', 'bank_account', 'bank_bik',
    'legal_name', 'kpp', 'ogrn', 'bank_corr_account', 'signer_name', 'signer_title', 'signer_basis',
    'advance_pct', 'warranty_months', 'work_days', 'offer_valid_days', 'password_max_age_days'],
  estimate: ['currency', 'vat_rate', 'work_rate_per_point', 'material_margin'],
  crm: ['sla_estimate_days', 'sla_docs_days', 'sla_waiting_days', 'sla_install_days', 'sla_review_days'],
}

function normalizeSettings(s: CompanySettings): Partial<CompanySettings> {
  const vat = Number(s.vat_rate || 0)
  return { ...s, vat_rate: vat > 1 ? vat / 100 : vat }
}

export default function Settings() {
  const { reload: reloadLocale } = useLocale()
  const { can } = useAuth()
  const location = useLocation()
  const [params, setParams] = useSearchParams()

  const visible = SECTIONS.filter(s => !s.perm || can(s.perm))
  const fromUpdateDialog = !!(location.state as { updateInstall?: UpdateInstallNav } | null)?.updateInstall
  const requested = (fromUpdateDialog ? 'system' : params.get('section')) as SectionKey | null
  const active: SectionKey = visible.some(s => s.key === requested) ? requested! : 'profile'
  const canCompany = can('settings.company')

  const [saved, setSaved] = useState<Partial<CompanySettings>>({})
  const [form, setForm] = useState<Partial<CompanySettings>>({})
  const [saving, setSaving] = useState(false)
  const [saveMsg, setSaveMsg] = useState<{ ok: boolean; text: string } | null>(null)

  useEffect(() => {
    if (!canCompany) return
    api.settings
      .get()
      .then(s => {
        const n = normalizeSettings(s)
        setSaved(n)
        setForm(n)
      })
      .catch(() => null)
  }, [canCompany])

  const dirtySections = useMemo(
    () =>
      new Set(
        (Object.keys(SECTION_FIELDS) as SectionKey[]).filter(k =>
          SECTION_FIELDS[k]!.some(f => String(form[f] ?? '') !== String(saved[f] ?? '')),
        ),
      ),
    [form, saved],
  )
  const dirty = dirtySections.size > 0

  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const set = (key: keyof CompanySettings, value: string | number) => {
    setSaveMsg(null)
    setForm(prev => ({ ...prev, [key]: value }))
  }

  const save = async () => {
    setSaving(true)
    setSaveMsg(null)
    try {
      const n = normalizeSettings(await api.settings.update(form))
      setSaved(n)
      setForm(n)
      reloadLocale()
      setSaveMsg({ ok: true, text: t('Сохранено') })
      window.setTimeout(() => setSaveMsg(m => (m?.ok ? null : m)), 2500)
    } catch (e) {
      setSaveMsg({ ok: false, text: e instanceof Error ? e.message : t('Не удалось сохранить') })
    } finally {
      setSaving(false)
    }
  }

  // Логотип сохраняется сразу; несохранённые правки формы не трогаем
  const onLogoUploaded = (s: CompanySettings) => {
    setSaved(prev => ({ ...prev, logo_url: s.logo_url }))
    setForm(prev => ({ ...prev, logo_url: s.logo_url }))
    reloadLocale()
  }

  const go = (key: SectionKey) => {
    setParams(key === 'profile' ? {} : { section: key }, { replace: true })
    window.scrollTo({ top: 0 })
  }

  const current = visible.find(s => s.key === active)!
  const showSaveBar = canCompany && (dirty || saveMsg) && active in SECTION_FIELDS

  return (
    <div className="settings-page">
      <h1 className="page-title">{t('Настройки')}</h1>
      <div className="settings-layout">
        <nav className="settings-nav" aria-label={t('Разделы настроек')}>
          {visible.map(s => (
            <button
              key={s.key}
              type="button"
              className={`settings-nav-item${s.key === active ? ' active' : ''}`}
              aria-current={s.key === active ? 'page' : undefined}
              onClick={() => go(s.key)}
              data-tour={s.key === 'coverage' ? 'settings-coverage-nav' : undefined}
            >
              <span className="settings-nav-label">
                {s.label}
                {dirtySections.has(s.key) && s.key !== active && (
                  <span className="settings-nav-dot" title={t('Есть несохранённые изменения')} />
                )}
              </span>
              <span className="settings-nav-hint">{s.hint}</span>
            </button>
          ))}
        </nav>

        <div className="settings-content">
          <h2 className="settings-section-title">{current.label}</h2>
          {active === 'profile' && <ProfileSection />}
          {active === 'company' && <CompanySection form={form} set={set} onLogoUploaded={onLogoUploaded} />}
          {active === 'estimate' && <EstimateSection form={form} set={set} />}
          {active === 'suppliers' && <SuppliersSection />}
          {active === 'crm' && <CrmSection form={form} set={set} />}
          {active === 'coverage' && <CoverageSection />}
          {active === 'system' && <SystemSection />}
          {active === 'help' && <HelpSection />}

          {showSaveBar && (
            <div className="settings-savebar" role="status">
              <span className={saveMsg && !saveMsg.ok ? 'settings-warn' : 'settings-muted'}>
                {saveMsg ? saveMsg.text : t('Есть несохранённые изменения')}
              </span>
              {dirty && (
                <span className="settings-savebar-actions">
                  <button type="button" className="btn btn-secondary btn-sm" disabled={saving} onClick={() => setForm(saved)}>
                    {t('Отменить')}
                  </button>
                  <button type="button" className="btn btn-primary btn-sm" disabled={saving} onClick={() => void save()}>
                    {saving ? t('Сохранение…') : t('Сохранить')}
                  </button>
                </span>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
