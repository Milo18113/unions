// localStorage can be missing or throw (private mode, blocked storage): never let it crash the app.
const PREFIX = 'unions:'

function wrap(area) {
  return {
    get(key, fallback = null) {
      try {
        const v = area().getItem(PREFIX + key)
        return v === null ? fallback : JSON.parse(v)
      } catch {
        return fallback
      }
    },
    set(key, value) {
      try { area().setItem(PREFIX + key, JSON.stringify(value)) } catch { /* ignore */ }
    },
    remove(key) {
      try { area().removeItem(PREFIX + key) } catch { /* ignore */ }
    },
    clear() {
      try {
        Object.keys(area()).filter((k) => k.startsWith(PREFIX)).forEach((k) => area().removeItem(k))
      } catch { /* ignore */ }
    },
  }
}

export const local = wrap(() => window.localStorage)
export const session = wrap(() => window.sessionStorage)
