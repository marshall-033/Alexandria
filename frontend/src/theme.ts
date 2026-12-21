const THEME_KEY = 'proworks_theme'

// Светлая тема в 1.0 отключена (работала не так, как задумано): всегда тёмная.
// Стили [data-theme="light"] оставлены — вернуть можно, разрешив 'light' в getStoredTheme.
export type ThemeMode = 'dark' | 'light'

export function getStoredTheme(): ThemeMode {
  return 'dark'
}

export function applyTheme(theme: ThemeMode) {
  document.documentElement.setAttribute('data-theme', theme)
  localStorage.setItem(THEME_KEY, theme)
}

export function initTheme() {
  applyTheme(getStoredTheme())
}
