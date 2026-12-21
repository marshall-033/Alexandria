import { useState } from 'react'
import { useBranding } from '../../branding'
import LanguageStep from './Language'
import CoverageStep from './Coverage'
import OrganizationStep from './Organization'
import DirectorStep from './Director'
import ProgressStep from './Progress'
import { LANGS, t } from '../../i18n'

type WizardStep = 'language' | 'coverage' | 'organization' | 'director' | 'progress'

const ALL_STEPS: { key: WizardStep; label: string }[] = [
  { key: 'language', label: t('Язык') },
  { key: 'coverage', label: t('Покрытие') },
  { key: 'organization', label: t('Организация') },
  { key: 'director', label: t('Директор') },
  { key: 'progress', label: t('Готово') },
]
// Один язык — шаг выбора не показываем (язык компании остаётся «ru» по умолчанию).
const STEPS = LANGS.length > 1 ? ALL_STEPS : ALL_STEPS.filter(s => s.key !== 'language')

export default function OnboardingWizard({ onDone }: { onDone: () => void }) {
  const branding = useBranding()
  const [step, setStep] = useState<WizardStep>(STEPS[0].key)
  const stepIndex = STEPS.findIndex(s => s.key === step)

  return (
    <div className="auth-screen">
      <div className="card" style={{ width: 'min(640px, 100%)', padding: 32 }}>
        <div className="auth-brand">
          <img src={branding.logoUrl} alt={branding.siteName} />
          <h1>{branding.siteName}</h1>
          <p>{t('Первичная настройка сервера')}</p>
        </div>

        <div className="onboarding-steps">
          {STEPS.map((s, i) => (
            <div
              key={s.key}
              className={`onboarding-step-dot${i < stepIndex ? ' is-done' : ''}${i === stepIndex ? ' is-current' : ''}`}
            >
              <span className="onboarding-step-num">{i + 1}</span>
              <span className="onboarding-step-label">{s.label}</span>
            </div>
          ))}
        </div>

        {step === 'language' && <LanguageStep onNext={() => setStep('coverage')} />}
        {step === 'coverage' && <CoverageStep onNext={() => setStep('organization')} />}
        {step === 'organization' && <OrganizationStep onNext={() => setStep('director')} />}
        {step === 'director' && <DirectorStep onNext={() => setStep('progress')} />}
        {step === 'progress' && <ProgressStep onDone={onDone} />}
      </div>
    </div>
  )
}
