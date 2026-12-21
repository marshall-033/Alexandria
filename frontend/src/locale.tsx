import { createContext, useContext, useEffect, useMemo, useState, ReactNode } from 'react'
import { api } from './api'
import { CompanySettings, setMoneyFormat } from './types'
import { applyCompanyLang, currentLang, Lang, t } from './i18n'

// Языки интерфейса — единый список для мастера настройки и Настроек.
// Название каждого языка пишется на нём самом. Новый язык: добавить строку сюда + словарь.
export { LANGS } from './i18n'

type Currency = 'RUB' | 'USD'

const DICT = {
  ru: {
    dashboard: t('Панель управления'),
    projects: t('Объекты'),
    clients: t('Клиенты'),
    catalog: t('Каталог материалов'),
    worksPrice: t('Прайс работ'),
    handbook: t('Справочник'),
    settings: t('Настройки'),
    users: t('Сотрудники'),
    logout: t('Выйти'),
    changeServer: t('Сменить сервер'),
    role_admin: t('Директор'),
    role_manager: t('Менеджер'),
    role_employee: t('Сотрудник'),
    companySettings: t('Настройки компании'),
    language: t('Язык системы'),
    currency: t('Валюта'),
    save: t('Сохранить'),
    saved: t('✓ Сохранено'),
    grantAccess: t('Состав бригады'),
    readOnly: t('Только просмотр'),
    subtitle: t('Электромонтажные работы'),
    chats: t('Чаты'),
  },
}

type DictKey = keyof typeof DICT.ru

interface LocaleCtx {
  lang: Lang
  currency: Currency
  tk: (key: DictKey) => string
  roleLabel: (role: string) => string
  reload: () => void
}

const LocaleContext = createContext<LocaleCtx | null>(null)

export function LocaleProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<Partial<CompanySettings>>({})

  const reload = () => {
    api.settings.get()
      .then(s => {
        setSettings(s)
        setMoneyFormat(s.language || 'ru', s.currency || 'RUB')
        applyCompanyLang(s.language)
      })
      .catch(() => {})
  }

  useEffect(() => { reload() }, [])

  const lang: Lang = currentLang()
  const currency: Currency = settings.currency === 'USD' ? 'USD' : 'RUB'

  const value = useMemo<LocaleCtx>(() => ({
    lang,
    currency,
    tk: (key) => DICT.ru[key],
    roleLabel: (role: string) => {
      if (role === 'admin') return DICT.ru.role_admin
      if (role === 'employee') return DICT.ru.role_employee
      return DICT.ru.role_manager
    },
    reload,
  }), [lang, currency, settings])

  return <LocaleContext.Provider value={value}>{children}</LocaleContext.Provider>
}

export function useLocale() {
  const ctx = useContext(LocaleContext)
  if (!ctx) throw new Error('useLocale outside provider')
  return ctx
}
