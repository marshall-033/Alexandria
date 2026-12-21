import { ChangeEvent, useState } from 'react'
import { api } from '../../api'
import { t } from '../../i18n'

interface Form {
  company_name: string
  inn: string
  phone: string
  email: string
  address: string
}

const EMPTY: Form = { company_name: '', inn: '', phone: '', email: '', address: '' }

export default function OrganizationStep({ onNext }: { onNext: () => void }) {
  const [form, setForm] = useState<Form>(EMPTY)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const set = (k: keyof Form) => (e: ChangeEvent<HTMLInputElement>) =>
    setForm(f => ({ ...f, [k]: e.target.value }))

  const submit = async (skip: boolean) => {
    setBusy(true)
    setError('')
    try {
      await api.onboarding.organization(skip ? {} : form)
      onNext()
    } catch (e) {
      setError(e instanceof Error ? e.message : t('Не удалось сохранить'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <h2 className="onboarding-step-title">{t('Данные организации')}</h2>
      <p className="onboarding-step-hint">
        {t('Подставляются в документы (КП, договор, акт, счёт). Можно заполнить позже в Настройках — шаг необязательный.')}
      </p>
      <div className="form-group">
        <label>{t('Название компании')}</label>
        <input value={form.company_name} onChange={set('company_name')} />
      </div>
      <div className="form-row">
        <div className="form-group">
          <label>{t('ИНН')}</label>
          <input value={form.inn} onChange={set('inn')} inputMode="numeric" />
        </div>
        <div className="form-group">
          <label>{t('Телефон')}</label>
          <input value={form.phone} onChange={set('phone')} inputMode="tel" />
        </div>
      </div>
      <div className="form-group">
        <label>Email</label>
        <input value={form.email} onChange={set('email')} inputMode="email" />
      </div>
      <div className="form-group">
        <label>{t('Адрес')}</label>
        <input value={form.address} onChange={set('address')} />
      </div>
      {error && <div className="onboarding-error">{error}</div>}
      <div className="onboarding-actions">
        <button className="btn btn-secondary" disabled={busy} onClick={() => submit(true)}>{t('Пропустить')}</button>
        <button className="btn btn-primary" disabled={busy} onClick={() => submit(false)}>{t('Далее')}</button>
      </div>
    </div>
  )
}
