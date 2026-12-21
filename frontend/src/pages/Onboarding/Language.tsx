import { useState } from 'react'
import { api } from '../../api'
import { LANGS } from '../../locale'
import { t } from '../../i18n'

export default function LanguageStep({ onNext }: { onNext: () => void }) {
  const [lang, setLang] = useState<string>('ru')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const submit = async () => {
    setBusy(true)
    setError('')
    try {
      await api.onboarding.language(lang)
      onNext()
    } catch (e) {
      setError(e instanceof Error ? e.message : t('Не удалось сохранить'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <h2 className="onboarding-step-title">{t('Выберите язык')}</h2>
      <p className="onboarding-step-hint">
        {t('Язык интерфейса и документов. Его можно сменить позже в настройках.')}
      </p>
      <select
        className="onboarding-lang-select"
        aria-label={t('Язык')}
        value={lang}
        onChange={e => setLang(e.target.value)}
      >
        {LANGS.map(l => (
          <option key={l.code} value={l.code}>{l.name}</option>
        ))}
      </select>
      {error && <div className="onboarding-error">{error}</div>}
      <div className="onboarding-actions">
        <button className="btn btn-primary" style={{ width: '100%' }} disabled={busy} onClick={submit}>
          {busy ? t('Сохранение…') : t('Далее')}
        </button>
      </div>
    </div>
  )
}
