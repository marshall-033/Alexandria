/**
 * Языки интерфейса. Ключ перевода — сам русский текст: t('Каталог материалов').
 * Словари: src/locales/<код>.json ({ "русский текст": "перевод" }). Нет перевода — для украинского,
 * белорусского и казахского показывается русский, для остальных языков — английский, затем русский.
 * Ключи собирает scripts/i18n-extract.cjs (все t('…') в коде) и показывает, сколько строк не переведено.
 * Документы по ГОСТ (альбомы РД, спецификации) остаются на русском — так требует стандарт.
 */

// Название каждого языка — на нём самом (как в планере).
// 1.0 выходит только на русском: продукт сделан под российские нормы (ГОСТ, ПУЭ, поставщики).
// Остальные языки вернутся по мере развития регионов — переносом кода из ALL_LANGS в LANGS.
export const ALL_LANGS = [
  { code: 'ru', name: 'Русский' },
  { code: 'en', name: 'English' },
  { code: 'de', name: 'Deutsch' },
  { code: 'cs', name: 'Čeština' },
  { code: 'be', name: 'Беларуская' },
  { code: 'kk', name: 'Қазақша' },
  { code: 'ka', name: 'ქართული' },
  { code: 'pl', name: 'Polski' },
  { code: 'uk', name: 'Українська' },
  { code: 'es', name: 'Español' },
  { code: 'pt', name: 'Português' },
  { code: 'fr', name: 'Français' },
  { code: 'it', name: 'Italiano' },
  { code: 'tr', name: 'Türkçe' },
  { code: 'zh', name: '中文' },
  { code: 'ja', name: '日本語' },
  { code: 'ko', name: '한국어' },
] as const

export const LANGS = ALL_LANGS.filter(l => l.code === 'ru')

export type Lang = (typeof ALL_LANGS)[number]['code']
const CODES: readonly string[] = LANGS.map(l => l.code)
const KEY = 'alex.lang'
const COMPANY_KEY = 'alex.lang.company' // язык компании, запомненный на устройстве

const loaders = import.meta.glob<{ default: Record<string, string> }>(['./locales/*.json', '!./locales/_keys.json'])
// Где русский понятнее английского, недостающие строки остаются русскими.
const RU_FALLBACK: readonly string[] = ['uk', 'be', 'kk']

async function read(lang: string): Promise<Record<string, string>> {
  const loader = loaders[`./locales/${lang}.json`]
  if (!loader) return {}
  try {
    return (await loader()).default
  } catch {
    return {}
  }
}

let current: Lang = 'ru'
let dict: Record<string, string> = {}

/** Перевод: русский текст → текущий язык. Подстановки: t('{n} точек', { n: 5 }). */
export function t(ru: string, vars?: Record<string, unknown>): string {
  let out = (current !== 'ru' && dict[ru]) || ru
  if (vars) for (const [k, v] of Object.entries(vars)) out = out.split(`{${k}}`).join(String(v ?? ''))
  return out
}

export function currentLang(): Lang {
  return current
}

/** Язык, выбранный на этом устройстве (null — берётся язык компании из настроек). */
export function savedLang(): Lang | null {
  try {
    const v = localStorage.getItem(KEY)
    return v && CODES.includes(v) ? (v as Lang) : null
  } catch {
    return null
  }
}

async function load(lang: Lang) {
  current = lang
  dict = {}
  if (lang !== 'ru') {
    const own = await read(lang)
    dict = lang === 'en' || RU_FALLBACK.includes(lang) ? own : { ...(await read('en')), ...own }
  }
  document.documentElement.lang = lang
}

/** Вызывается до первого рендера. */
export async function initI18n() {
  let company: string | null = null
  try {
    company = localStorage.getItem(COMPANY_KEY)
  } catch {
    /* приватный режим */
  }
  await load(savedLang() ?? (company && CODES.includes(company) ? (company as Lang) : 'ru'))
}

/** Смена языка: запоминается на устройстве, интерфейс перерисовывается перезагрузкой. */
export function setLanguage(lang: Lang | null) {
  try {
    if (lang) localStorage.setItem(KEY, lang)
    else localStorage.removeItem(KEY)
  } catch {
    /* приватный режим */
  }
  window.location.reload()
}

/** Язык компании по умолчанию (из настроек), если на устройстве язык не выбран.
 *  Запоминается на устройстве; если отличается от текущего — один раз перезагружает страницу,
 *  чтобы все подписи (в том числе вычисленные при загрузке модулей) были на нужном языке. */
export function applyCompanyLang(lang: string | null | undefined) {
  if (!lang || !CODES.includes(lang)) return
  try {
    localStorage.setItem(COMPANY_KEY, lang)
  } catch {
    return
  }
  if (!savedLang() && lang !== current) window.location.reload()
}
