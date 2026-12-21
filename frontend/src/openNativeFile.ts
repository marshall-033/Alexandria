import { Capacitor } from '@capacitor/core'
import { Directory, Filesystem } from '@capacitor/filesystem'
import { FileOpener } from '@capacitor-community/file-opener'
import { isNativeApp } from './config'

/** Blob → base64 без падения на больших PDF/APK. */
function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(new Error('Не удалось прочитать файл'))
    reader.onload = () => {
      const dataUrl = String(reader.result || '')
      const i = dataUrl.indexOf(',')
      resolve(i >= 0 ? dataUrl.slice(i + 1) : dataUrl)
    }
    reader.readAsDataURL(blob)
  })
}

function safeFileName(name: string): string {
  const base = name.replace(/[^\w.\-]+/g, '_').replace(/_+/g, '_')
  return base || `file-${Date.now()}.bin`
}

/**
 * На Android WebView iframe/blob PDF часто зависает — пишем в Cache и открываем системным просмотрщиком.
 * В браузере возвращает object URL для iframe / <a download>.
 */
export async function openOrShareBlob(
  blob: Blob,
  filename: string,
  contentType: string,
): Promise<string | null> {
  if (!(blob instanceof Blob) || blob.size < 32) {
    throw new Error('Файл пустой или не получен с сервера')
  }
  // Сервер иногда отдаёт HTML-ошибку вместо PDF
  const head = (await blob.slice(0, 16).text()).trim().toLowerCase()
  if (head.startsWith('<!doctype') || head.startsWith('<html')) {
    throw new Error('Сервер вернул страницу ошибки вместо PDF')
  }

  if (isNativeApp() && Capacitor.isNativePlatform()) {
    const base64 = await blobToBase64(blob)
    const path = `proworks/${Date.now()}-${safeFileName(filename)}`
    try {
      await Filesystem.mkdir({ path: 'proworks', directory: Directory.Cache, recursive: true })
    } catch { /* already exists */ }

    await Filesystem.writeFile({
      path,
      data: base64,
      directory: Directory.Cache,
    })

    let filePath: string
    try {
      const got = await Filesystem.getUri({ path, directory: Directory.Cache })
      filePath = got.uri
    } catch {
      // fallback: writeFile uri from a fresh write
      const written = await Filesystem.writeFile({
        path,
        data: base64,
        directory: Directory.Cache,
      })
      filePath = written.uri
    }

    try {
      await FileOpener.open({
        filePath,
        contentType,
        openWithDefault: true,
      })
    } catch (e) {
      // Иногда MIME мешает — пробуем без contentType
      try {
        await FileOpener.open({ filePath, openWithDefault: true })
      } catch (e2) {
        const msg = e2 instanceof Error ? e2.message : (e instanceof Error ? e.message : String(e2))
        throw new Error(
          /activity|Activity|No application/i.test(msg)
            ? 'Нет приложения для открытия PDF. Установите просмотрщик PDF и повторите.'
            : `Не удалось открыть файл: ${msg}`,
        )
      }
    }
    return null
  }
  return URL.createObjectURL(blob)
}

export async function openPdfBlob(blob: Blob, filename: string): Promise<string | null> {
  return openOrShareBlob(blob, filename, 'application/pdf')
}
