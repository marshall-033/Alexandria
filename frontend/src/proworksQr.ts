/** Разбор QR для входа в Alexandria. */

export type ProWorksQrPayload = {
  server?: string
  token: string
}

function normalizeServer(url: string): string {
  let base = url.trim().replace(/\/+$/, '')
  if (!base) return ''
  if (!/^https?:\/\//i.test(base)) base = `http://${base}`
  return base
}

/** Собрать строку для QR (сервер + одноразовый токен). */
export function buildLoginQrPayload(serverUrl: string, token: string): string {
  const server = normalizeServer(serverUrl)
  const u = new URL('proworks://login')
  u.searchParams.set('server', server)
  u.searchParams.set('token', token.trim())
  return u.toString()
}

export function parseProWorksQr(raw: string): ProWorksQrPayload {
  const s = raw.trim()
  if (!s) throw new Error('Пустой QR')

  // JSON: {"server":"http://...","token":"..."}
  if (s.startsWith('{')) {
    try {
      const j = JSON.parse(s) as { server?: string; token?: string; url?: string }
      const token = (j.token || '').trim()
      if (!token) throw new Error('В QR нет токена')
      const server = normalizeServer(j.server || j.url || '')
      return server ? { server, token } : { token }
    } catch (e) {
      if (e instanceof Error && e.message.includes('токен')) throw e
      /* fall through */
    }
  }

  // proworks://login?server=...&token=...  или https://...?token=
  try {
    const withProto = s.includes('://') ? s : `proworks://login?${s.replace(/^\?/, '')}`
    const u = new URL(withProto)
    const token = (u.searchParams.get('token') || '').trim()
    const serverRaw = u.searchParams.get('server') || u.searchParams.get('url') || ''
    if (token) {
      const server = normalizeServer(serverRaw)
      return server ? { server, token } : { token }
    }
  } catch { /* plain */ }

  // сырой токен (старые QR)
  return { token: s }
}
