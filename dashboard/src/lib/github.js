import { b64ToUtf8, utf8ToB64 } from './b64.js'

const API = 'https://api.github.com'
export const STATE_BRANCH = 'unions-state'
export const WORKFLOW = 'sync.yml'

export class GitHubError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

export class GitHub {
  constructor(repo, token) {
    this.repo = repo
    this.token = token
  }

  async req(method, path, { body, accept, raw } = {}) {
    let res
    try {
      res = await fetch(API + path, {
        method,
        cache: 'no-store',
        headers: {
          Authorization: `Bearer ${this.token}`,
          Accept: accept || 'application/vnd.github+json',
          'X-GitHub-Api-Version': '2022-11-28',
          ...(body ? { 'Content-Type': 'application/json' } : {}),
        },
        body: body ? JSON.stringify(body) : undefined,
      })
    } catch {
      throw new GitHubError(0, "Couldn't reach GitHub. Check your connection.")
    }
    if (!res.ok) {
      let message = res.statusText
      try { message = (await res.json()).message || message } catch { /* not json */ }
      throw new GitHubError(res.status, message)
    }
    const text = await res.text()
    if (!text) return null
    return raw ? text : JSON.parse(text)
  }

  r(path) {
    return `/repos/${this.repo}${path}`
  }

  getRepo() {
    return this.req('GET', `/repos/${this.repo}`)
  }

  workflow() {
    return this.req('GET', this.r(`/actions/workflows/${WORKFLOW}`))
  }

  /** Small text file with its sha (for optimistic writes). null if missing. */
  async readFile(path, ref) {
    try {
      const f = await this.req('GET', this.r(`/contents/${path}${ref ? `?ref=${encodeURIComponent(ref)}` : ''}`))
      return { text: b64ToUtf8(f.content || ''), sha: f.sha }
    } catch (e) {
      if (e.status === 404) return null
      throw e
    }
  }

  /** Any-size JSON file, raw. null if missing. */
  async readRawJson(path, ref) {
    try {
      const text = await this.req('GET', this.r(`/contents/${path}?ref=${encodeURIComponent(ref)}`),
        { accept: 'application/vnd.github.raw+json', raw: true })
      return text ? JSON.parse(text) : null
    } catch (e) {
      if (e.status === 404) return null
      throw e
    }
  }

  writeFile(path, text, { sha, message, branch }) {
    return this.req('PUT', this.r(`/contents/${path}`), {
      body: { message, content: utf8ToB64(text), ...(sha ? { sha } : {}), ...(branch ? { branch } : {}) },
    })
  }

  readState(name) {
    return this.readRawJson(name, STATE_BRANCH)
  }

  /** Replace files on the state branch, keeping the others (same orphan-commit scheme as the engine). */
  async writeState(changes, message) {
    const files = {}
    for (const name of ['state.json', 'cache.json', 'token.json']) {
      files[name] = name in changes ? changes[name] : await this.readState(name)
    }
    const tree = await this.req('POST', this.r('/git/trees'), {
      body: {
        tree: Object.entries(files).filter(([, v]) => v != null).map(([path, v]) => ({
          path, mode: '100644', type: 'blob', content: JSON.stringify(v),
        })),
      },
    })
    const commit = await this.req('POST', this.r('/git/commits'), {
      body: { message, tree: tree.sha, parents: [] },
    })
    try {
      await this.req('PATCH', this.r(`/git/refs/heads/${STATE_BRANCH}`), { body: { sha: commit.sha, force: true } })
    } catch (e) {
      if (e.status !== 404 && e.status !== 422) throw e
      await this.req('POST', this.r('/git/refs'), { body: { ref: `refs/heads/${STATE_BRANCH}`, sha: commit.sha } })
    }
  }

  dispatch(ref, inputs = {}) {
    return this.req('POST', this.r(`/actions/workflows/${WORKFLOW}/dispatches`), { body: { ref, inputs } })
  }

  async runs(perPage = 5) {
    const res = await this.req('GET', this.r(`/actions/workflows/${WORKFLOW}/runs?per_page=${perPage}`))
    return res?.workflow_runs || []
  }

  async setSecret(name, value) {
    const { default: sodium } = await import('libsodium-wrappers') // big: load only when needed
    await sodium.ready
    const { key, key_id } = await this.req('GET', this.r('/actions/secrets/public-key'))
    const sealed = sodium.crypto_box_seal(sodium.from_string(value),
      sodium.from_base64(key, sodium.base64_variants.ORIGINAL))
    await this.req('PUT', this.r(`/actions/secrets/${name}`), {
      body: { encrypted_value: sodium.to_base64(sealed, sodium.base64_variants.ORIGINAL), key_id },
    })
  }

  async deleteSecret(name) {
    try {
      await this.req('DELETE', this.r(`/actions/secrets/${name}`))
    } catch (e) {
      if (e.status !== 404) throw e
    }
  }

  async hasSecret(name) {
    try {
      await this.req('GET', this.r(`/actions/secrets/${name}`))
      return true
    } catch (e) {
      if (e.status === 404) return false
      throw e
    }
  }

  secretsPublicKey() {
    return this.req('GET', this.r('/actions/secrets/public-key'))
  }
}
