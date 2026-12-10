const MINUTE = 60_000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR

export function timeAgo(iso, now = Date.now()) {
  if (!iso) return 'never'
  const diff = now - new Date(iso).getTime()
  if (diff < MINUTE) return 'just now'
  if (diff < HOUR) return `${Math.floor(diff / MINUTE)} min ago`
  if (diff < DAY) return `${Math.floor(diff / HOUR)} h ago`
  const days = Math.floor(diff / DAY)
  return days === 1 ? 'yesterday' : `${days} days ago`
}

export function clock(iso) {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })
}

export function dayLabel(iso, now = new Date()) {
  const d = new Date(iso)
  const start = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime()
  const diff = Math.round((start(now) - start(d)) / DAY)
  if (diff === 0) return 'Today'
  if (diff === 1) return 'Yesterday'
  return d.toLocaleDateString([], { month: 'short', day: 'numeric' })
}

export function shortDate(iso) {
  return new Date(iso).toLocaleDateString([], { month: 'short', day: 'numeric', year: 'numeric' })
}

/** The hourly job runs at minute 07 UTC; most time zones share the minute. */
export function nextRun(now = new Date()) {
  const next = new Date(now)
  next.setUTCSeconds(0, 0)
  next.setUTCMinutes(7)
  if (next <= now) next.setUTCHours(next.getUTCHours() + 1)
  return next
}

export function greeting(name, now = new Date()) {
  const h = now.getHours()
  const part = h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
  return name ? `${part}, ${name}` : part
}

export function untilLabel(iso, now = Date.now()) {
  const days = Math.floor((new Date(iso).getTime() - now) / DAY)
  if (days < 0) return 'expired'
  if (days < 1) return 'today'
  if (days < 45) return `in ${days} day${days === 1 ? '' : 's'}`
  const months = Math.round(days / 30)
  return `in ${months} months`
}

export const plural = (n, word, many = word + 's') => `${n} ${n === 1 ? word : many}`

export function changeSummary(r) {
  if (r.state === 'paused') return 'Paused'
  if (r.state === 'error') return r.message || 'Error'
  const parts = []
  const fresh = (r.added || 0) - (r.restored || 0)
  if (fresh > 0) parts.push(`Added ${plural(fresh, 'song')}`)
  if (r.restored) parts.push(`restored ${plural(r.restored, 'song')} removed by hand`)
  const removed = (r.removed || 0) - (r.undone || 0)
  if (removed > 0) parts.push(`removed ${plural(removed, 'song')}`)
  if (r.undone) parts.push(`undid ${plural(r.undone, 'song')} added by hand`)
  const text = parts.join(', ')
  return text ? text[0].toUpperCase() + text.slice(1) : 'No changes'
}

export const hasChanges = (r) => (r.added || 0) + (r.removed || 0) > 0
