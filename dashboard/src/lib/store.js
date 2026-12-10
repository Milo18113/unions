import { reactive } from 'vue'
import { GitHub, GitHubError } from './github.js'
import { local } from './storage.js'
import { NeedsLogin, SpotifyError, hasSession, saveSession, spotify, startLogin } from './spotify.js'
import { encryptToken, randomKey } from './crypto.js'

export const store = reactive({
  repo: local.get('repo'),
  ghToken: local.get('ghToken'),
  clientId: local.get('clientId'),
  setupDone: local.get('setupDone', false),
  topic: local.get('ntfyTopic'),
  defaultBranch: 'main',
  config: null,
  configSha: null,
  state: null,
  loaded: false,
  loading: false,
  error: null,
  syncing: null, // { since, union } while a sync run is queued or running
  me: null,
  alertsOn: false,
  toast: null,
  connect: null, // { status: 'working' | 'done' | 'error', message }
})

let client = null
export function gh() {
  if (!client || client.repo !== store.repo || client.token !== store.ghToken) {
    client = new GitHub(store.repo, store.ghToken)
  }
  return client
}

export const isConfigured = () => Boolean(store.repo && store.ghToken && store.clientId && store.setupDone)

export function remember(key, value) {
  store[key] = value
  const storageKey = { topic: 'ntfyTopic' }[key] || key
  if (value === null || value === undefined) local.remove(storageKey)
  else local.set(storageKey, value)
}

export function toast(message, kind = 'info') {
  const id = Date.now() + Math.random()
  store.toast = { message, kind, id }
  setTimeout(() => { if (store.toast?.id === id) store.toast = null }, 5000)
}

export function describe(e) {
  if (e instanceof NeedsLogin) return 'Sign in to Spotify to continue.'
  if (e instanceof GitHubError) {
    if (e.status === 401) return 'Your GitHub token is invalid or expired. Update it in Settings.'
    if (e.status === 403) return `GitHub refused the request (${e.message}). Check your token's permissions.`
    if (e.status === 404) return 'GitHub couldn’t find that. Check the repo name and that the token can access it.'
    return e.message
  }
  if (e instanceof SpotifyError) return `Spotify: ${e.message}`
  return e?.message || String(e)
}

export function emptyConfig() {
  return { version: 1, settings: { paused: false, alerts: { problems: true, token: true } }, unions: [] }
}

function normalize(cfg) {
  const base = emptyConfig()
  cfg.version ||= 1
  cfg.unions ||= []
  cfg.settings = { ...base.settings, ...(cfg.settings || {}) }
  cfg.settings.alerts = { ...base.settings.alerts, ...(cfg.settings.alerts || {}) }
  return cfg
}

// ---------------------------------------------------------------- loading

export async function loadAll() {
  store.loading = true
  try {
    const repo = await gh().getRepo()
    store.defaultBranch = repo.default_branch || 'main'
    const [cfg, state] = await Promise.all([gh().readFile('unions.json'), gh().readState('state.json')])
    store.config = normalize(cfg ? JSON.parse(cfg.text) : emptyConfig())
    store.configSha = cfg?.sha || null
    store.state = state || { unions: {}, runs: [] }
    store.error = null
    store.loaded = true
    checkRunning()
    gh().hasSecret('NTFY_TOPIC').then((v) => { store.alertsOn = v }).catch(() => {})
  } catch (e) {
    store.error = describe(e)
  } finally {
    store.loading = false
  }
  if (hasSession() && !store.me) spotify.me().then((me) => { store.me = me }).catch(() => {})
}

export async function refreshState() {
  try {
    const s = await gh().readState('state.json')
    if (s) store.state = s
  } catch { /* keep what we have */ }
}

let refreshTimer = null
export function startAutoRefresh() {
  if (refreshTimer) return
  refreshTimer = setInterval(() => {
    if (document.visibilityState === 'visible' && isConfigured() && !store.syncing) refreshState()
  }, 60_000)
}

// ---------------------------------------------------------------- config writes

/** Read-modify-write of unions.json with the file's sha, retrying once on a conflict. */
export async function saveConfig(mutate, message) {
  for (let attempt = 0; attempt < 3; attempt++) {
    const cur = await gh().readFile('unions.json')
    const cfg = normalize(cur ? JSON.parse(cur.text) : emptyConfig())
    const before = JSON.stringify(cfg)
    const result = mutate(cfg)
    if (JSON.stringify(cfg) === before && cur) {
      store.config = cfg
      return result
    }
    try {
      const res = await gh().writeFile('unions.json', JSON.stringify(cfg, null, 2) + '\n', {
        sha: cur?.sha, message, branch: store.defaultBranch,
      })
      store.config = cfg
      store.configSha = res?.content?.sha || null
      watchSync(null) // a change to unions.json starts a sync run
      return result
    } catch (e) {
      if ((e.status === 409 || e.status === 422) && attempt < 2) continue
      throw e
    }
  }
}

// ---------------------------------------------------------------- syncing

export async function syncNow(unionId = null) {
  await gh().dispatch(store.defaultBranch, unionId ? { union: unionId } : {})
  watchSync(unionId)
}

let pollTimer = null
export function watchSync(union) {
  store.syncing = { since: Date.now(), union }
  if (pollTimer) clearTimeout(pollTimer)
  poll()
}

async function poll() {
  const since = store.syncing?.since
  if (!since) return
  let done = false
  try {
    const runs = await gh().runs(5)
    const recent = runs.filter((r) => new Date(r.created_at).getTime() >= since - 90_000)
    if (recent.length && recent.every((r) => r.status === 'completed')) done = true
    else if (!recent.length && Date.now() - since > 90_000) done = true // nothing started
  } catch {
    done = Date.now() - since > 120_000
  }
  if (done || Date.now() - since > 15 * 60_000) {
    await refreshState()
    store.syncing = null
    return
  }
  pollTimer = setTimeout(poll, 6000)
}

async function checkRunning() {
  try {
    const [run] = await gh().runs(1)
    if (run && run.status !== 'completed') {
      store.syncing = { since: new Date(run.created_at).getTime(), union: null }
      poll()
    }
  } catch { /* not important */ }
}

// ---------------------------------------------------------------- Spotify connection

export function beginConnect(returnTo) {
  store.connect = { status: 'working', message: 'Opening Spotify…' }
  // 1st sign-in: the dashboard's own session. 2nd (automatic): the token for the hourly job.
  return startLogin({ clientId: store.clientId, purpose: 'session', returnTo, next: 'automation' })
}

export async function handleLoginResult(result) {
  if (!result) return null
  if (result.error) {
    store.connect = { status: 'error', message: result.error }
    return null
  }
  if (result.purpose === 'session') {
    saveSession(result.clientId, result.token)
    if (result.next === 'automation') {
      await startLogin({ clientId: result.clientId, purpose: 'automation', returnTo: result.returnTo })
      return 'redirecting'
    }
    store.connect = null
    return null
  }
  if (result.purpose === 'automation') {
    store.connect = { status: 'working', message: 'Saving Spotify access to your repo…' }
    try {
      const key = randomKey()
      const enc = await encryptToken(result.token.refresh_token, key)
      const now = new Date()
      await gh().setSecret('UNIONS_KEY', key)
      await gh().writeState({
        'token.json': {
          v: 1, gen: now.getTime(), client_id: result.clientId,
          authorized_at: now.toISOString().replace(/\.\d+Z$/, 'Z'), alg: 'A256GCM', ...enc,
        },
      }, 'Connect Spotify')
      const url = window.location.origin + window.location.pathname
      await saveConfig((cfg) => {
        cfg.settings.spotify_client_id = result.clientId
        cfg.settings.dashboard_url = url
      }, 'Connect Spotify')
      if (store.state) {
        store.state.token = {
          authorized_at: now.toISOString(),
          expires_at: new Date(now.getTime() + 180 * 86_400_000).toISOString(),
        }
      }
      store.connect = { status: 'done' }
      spotify.me().then((me) => { store.me = me }).catch(() => {})
    } catch (e) {
      store.connect = { status: 'error', message: describe(e) }
    }
  }
  return null
}

export function signOut() {
  local.clear()
  window.location.hash = '#/setup'
  window.location.reload()
}
