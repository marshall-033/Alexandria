const SNOOZE_KEY = 'proworks_update_remind_later'

export function clearUpdateRemindLater() {
  sessionStorage.removeItem(SNOOZE_KEY)
}

export function isUpdateSnoozed(latestVersion: string): boolean {
  return sessionStorage.getItem(SNOOZE_KEY) === latestVersion
}

export function snoozeUpdate(latestVersion: string) {
  sessionStorage.setItem(SNOOZE_KEY, latestVersion)
}
