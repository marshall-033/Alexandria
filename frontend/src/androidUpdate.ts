const SNOOZE_KEY = 'proworks_android_update_remind_later'

export function clearAndroidUpdateRemindLater() {
  sessionStorage.removeItem(SNOOZE_KEY)
}

export function isAndroidUpdateSnoozed(latestVersion: string): boolean {
  return sessionStorage.getItem(SNOOZE_KEY) === latestVersion
}

export function snoozeAndroidUpdate(latestVersion: string) {
  sessionStorage.setItem(SNOOZE_KEY, latestVersion)
}
