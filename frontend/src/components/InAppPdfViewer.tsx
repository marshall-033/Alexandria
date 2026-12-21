import { useEffect, useRef, useState } from 'react'
import * as pdfjsLib from 'pdfjs-dist'
import pdfjsWorker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { t } from '../i18n'

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfjsWorker

type Props = {
  blob: Blob
  className?: string
}

/** Встроенный просмотр PDF (canvas) — для Android WebView без внешнего приложения. */
export default function InAppPdfViewer({ blob, className }: Props) {
  const hostRef = useRef<HTMLDivElement>(null)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    const host = hostRef.current
    if (!host) return

    const run = async () => {
      setBusy(true)
      setError('')
      host.innerHTML = ''
      try {
        if (!(blob instanceof Blob) || blob.size < 32) {
          throw new Error(t('Файл пустой или не получен с сервера'))
        }
        const head = (await blob.slice(0, 16).text()).trim().toLowerCase()
        if (head.startsWith('<!doctype') || head.startsWith('<html')) {
          throw new Error(t('Сервер вернул страницу ошибки вместо PDF'))
        }

        const data = await blob.arrayBuffer()
        const pdf = await pdfjsLib.getDocument({ data }).promise
        if (cancelled) return

        const containerWidth = host.clientWidth || 360
        for (let pageNum = 1; pageNum <= pdf.numPages; pageNum++) {
          const page = await pdf.getPage(pageNum)
          if (cancelled) return
          const baseViewport = page.getViewport({ scale: 1 })
          const scale = Math.min(2, Math.max(0.85, containerWidth / baseViewport.width))
          const viewport = page.getViewport({ scale })
          const canvas = document.createElement('canvas')
          const ctx = canvas.getContext('2d')
          if (!ctx) throw new Error(t('Canvas недоступен'))
          canvas.width = viewport.width
          canvas.height = viewport.height
          canvas.className = 'in-app-pdf-page'
          host.appendChild(canvas)
          await page.render({ canvasContext: ctx, viewport }).promise
        }
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : t('Не удалось показать PDF'))
        }
      } finally {
        if (!cancelled) setBusy(false)
      }
    }

    void run()
    return () => { cancelled = true }
  }, [blob])

  return (
    <div className={`in-app-pdf-viewer${className ? ` ${className}` : ''}`}>
      {busy && <div className="empty" style={{ border: 'none', padding: 24 }}>{t('Загрузка PDF…')}</div>}
      {error && <div style={{ color: '#f87171', fontSize: 13, padding: 12 }}>{error}</div>}
      <div ref={hostRef} className="in-app-pdf-pages" />
    </div>
  )
}
