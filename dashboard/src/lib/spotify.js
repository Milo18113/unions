import { b64url, randomString } from './b64.js'
import { local, session } from './storage.js'

const AUTH = 'https://accounts.spotify.com'
const API = 'https://api.spotify.com/v1'
export const SCOPES = [
  'playlist-read-private',
  'playlist-read-collaborative',
  'playlist-modify-private',
  'playlist-modify-public',
  'user-library-read',
].join(' ')
// The dashboard's own session also uploads covers for new unions; the hourly job never needs that.
export const SESSION_SCOPES = `${SCOPES} ugc-image-upload`

export class SpotifyError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}
export class NeedsLogin extends Error {}

/** The exact URL Spotify sends people back to; must be listed in the user's Spotify app. */
export function redirectUri() {
  return window.location.origin + window.location.pathname
}

async function sha256(text) {
  return new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)))
}

/**
 * Sends the browser to Spotify's consent screen (PKCE, no client secret).
 * purpose: 'session' (the dashboard's own access) or 'automation' (the token the hourly job uses).
 */
export async function startLogin({ clientId, purpose, returnTo, next = null }) {
  const verifier = randomString(64, 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~')
  const state = randomString(24)
  session.set('pkce', { verifier, state, purpose, returnTo, next, clientId })
  const params = new URLSearchParams({
    client_id: clientId,
    response_type: 'code',
    redirect_uri: redirectUri(),
    code_challenge_method: 'S256',
    code_challenge: b64url(await sha256(verifier)),
    scope: purpose === 'session' ? SESSION_SCOPES : SCOPES,
    state,
  })
  window.location.assign(`${AUTH}/authorize?${params}`)
}

/** Call once at startup. Returns null when the URL isn't a Spotify redirect. */
export async function completeLogin() {
  const url = new URL(window.location.href)
  const code = url.searchParams.get('code')
  const error = url.searchParams.get('error')
  if (!code && !error) return null
  const pkce = session.get('pkce')
  session.remove('pkce')
  window.history.replaceState(null, '', window.location.pathname + (pkce?.returnTo || '#/'))
  if (!pkce || pkce.state !== url.searchParams.get('state')) {
    return { error: 'The Spotify sign-in expired. Please try again.' }
  }
  if (error) {
    return { ...pkce, error: error === 'access_denied' ? 'Spotify access was not granted.' : error }
  }
  const res = await fetch(`${AUTH}/api/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      grant_type: 'authorization_code',
      code,
      redirect_uri: redirectUri(),
      client_id: pkce.clientId,
      code_verifier: pkce.verifier,
    }),
  })
  const tok = await res.json().catch(() => ({}))
  if (!res.ok) return { ...pkce, error: tok.error_description || tok.error || 'Spotify sign-in failed.' }
  return {
    ...pkce,
    token: {
      access_token: tok.access_token,
      refresh_token: tok.refresh_token,
      expires_at: Date.now() + (tok.expires_in || 3600) * 1000,
      scope: tok.scope || '',
    },
  }
}

// ---- The dashboard's own Spotify session (separate from the job's token) ----

export function saveSession(clientId, token) {
  local.set('spotify', { clientId, ...token })
}
export function getSession() {
  return local.get('spotify')
}
export function clearSession() {
  local.remove('spotify')
}

async function accessToken(force = false) {
  const s = getSession()
  if (!s?.refresh_token) throw new NeedsLogin()
  if (!force && Date.now() < s.expires_at - 60_000) return s.access_token
  const res = await fetch(`${AUTH}/api/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ grant_type: 'refresh_token', refresh_token: s.refresh_token, client_id: s.clientId }),
  })
  const tok = await res.json().catch(() => ({}))
  if (!res.ok) {
    if (tok.error === 'invalid_grant' || res.status === 400) {
      clearSession()
      throw new NeedsLogin()
    }
    throw new SpotifyError(res.status, tok.error_description || 'Spotify sign-in failed.')
  }
  saveSession(s.clientId, {
    access_token: tok.access_token,
    refresh_token: tok.refresh_token || s.refresh_token,
    expires_at: Date.now() + (tok.expires_in || 3600) * 1000,
    scope: tok.scope || s.scope || '',
  })
  return tok.access_token
}

async function req(method, path, body, retried = false) {
  const token = await accessToken(retried)
  let res
  try {
    res = await fetch(path.startsWith('http') ? path : API + path, {
      method,
      headers: { Authorization: `Bearer ${token}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new SpotifyError(0, "Couldn't reach Spotify. Check your connection.")
  }
  if (res.status === 401 && !retried) return req(method, path, body, true)
  if (res.status === 429 && !retried) {
    await new Promise((r) => setTimeout(r, (Number(res.headers.get('Retry-After')) || 2) * 1000))
    return req(method, path, body, true)
  }
  const text = await res.text()
  const data = text ? (() => { try { return JSON.parse(text) } catch { return text } })() : null
  if (!res.ok) throw new SpotifyError(res.status, data?.error?.message || res.statusText || 'Spotify error')
  return data
}

async function paged(path) {
  const out = []
  let url = path
  while (url) {
    const page = await req('GET', url)
    out.push(...(page?.items || []))
    url = page?.next || null
  }
  return out
}

/** Keep the first copy of each playlist id. */
export function uniqueById(items) {
  const seen = new Map()
  for (const p of items) if (p?.id && !seen.has(p.id)) seen.set(p.id, p)
  return [...seen.values()]
}

/**
 * Your playlists, each once. Spotify orders this list by recent activity, so while you
 * listen, a playlist can move between two page requests and show up twice (and another
 * one go missing). Fetch the pages together, drop repeats, and read again if any are missing.
 */
async function allPlaylists() {
  let best = []
  for (let attempt = 0; attempt < 3; attempt++) {
    const first = await req('GET', '/me/playlists?limit=50')
    const total = first?.total ?? 0
    const offsets = []
    for (let o = 50; o < total; o += 50) offsets.push(o)
    const rest = await Promise.all(offsets.map((o) => req('GET', `/me/playlists?limit=50&offset=${o}`)))
    const items = uniqueById([first, ...rest].flatMap((page) => page?.items || []))
    if (items.length > best.length) best = items
    if (items.length >= total) break
  }
  return best
}

export const spotify = {
  me: () => req('GET', '/me'),
  playlists: allPlaylists,
  likedTotal: async () => (await req('GET', '/me/tracks?limit=1'))?.total ?? null,
  createPlaylist: (name, description) =>
    req('POST', '/me/playlists', { name, description, public: false }),
  updatePlaylist: (id, fields) => req('PUT', `/playlists/${id}`, fields),
  async uploadCover(id, base64Jpeg) {
    const token = await accessToken()
    const res = await fetch(`${API}/playlists/${id}/images`, {
      method: 'PUT',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'image/jpeg' },
      body: base64Jpeg,
    })
    if (!res.ok) throw new SpotifyError(res.status, 'Spotify didn’t accept the cover image.')
  },
  async deletePlaylist(id) {
    // "Deleting" your own playlist = removing it from your library; Spotify keeps it
    // recoverable for 90 days (account page → Recover playlists).
    try {
      await req('DELETE', `/me/library?uris=${encodeURIComponent(`spotify:playlist:${id}`)}`)
    } catch (e) {
      if (e.status === 404) return
      if (e.status === 400 || e.status === 405) {
        await req('DELETE', `/playlists/${id}/followers`)
        return
      }
      throw e
    }
  },
}

export function hasSession() {
  return Boolean(getSession()?.refresh_token)
}

export function sessionHasScope(scope) {
  return (getSession()?.scope || '').split(' ').includes(scope)
}

export const trackCount = (p) => p?.items?.total ?? p?.tracks?.total ?? null
export const imageOf = (p) => p?.images?.[p.images.length > 1 ? p.images.length - 1 : 0]?.url || null
