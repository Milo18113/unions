// Pure helpers shared by the views (and mirrored by the engine in engine/unions.py).

export const DESCRIPTION_LIMIT = 300
export const COLORS = ['#1E3264', '#E8115B', '#477D95', '#8D67AB', '#BA5D07', '#AF2896', '#27856A', '#8C1932', '#503750', '#E13300']

export function sourceKey(src) {
  return src.type === 'liked' ? 'liked' : `${src.type}:${src.id}`
}

export function buildDescription(sourceNames) {
  const names = sourceNames.filter(Boolean)
  const tail = " Don't add or remove songs here: changes are undone every hour."
  for (let shown = names.length; shown > 0; shown--) {
    const listed = names.slice(0, shown).join(' + ')
    const more = shown < names.length ? ` and ${names.length - shown} more` : ''
    const text = `Auto-synced by Unions from ${listed}${more}.${tail}`
    if (text.length <= DESCRIPTION_LIMIT) return text
  }
  return `Auto-synced by Unions.${tail}`
}

export function sourcesLabel(union) {
  return (union.sources || []).map((s) => s.name).join(' + ')
}

/** Ids of unions that include `id`, directly or through other unions. */
export function dependentsOf(unions, id) {
  const out = new Set()
  let frontier = [id]
  while (frontier.length) {
    const next = []
    for (const u of unions) {
      if (out.has(u.id)) continue
      if ((u.sources || []).some((s) => s.type === 'union' && frontier.includes(s.id))) {
        out.add(u.id)
        next.push(u.id)
      }
    }
    frontier = next
  }
  return out
}

/** Unions that list `id` directly as a source. */
export function usedBy(unions, id) {
  return unions.filter((u) => (u.sources || []).some((s) => s.type === 'union' && s.id === id))
}

/** Could `candidateId` be added as a source of `unionId` without creating a loop? */
export function canInclude(unions, unionId, candidateId) {
  if (!unionId) return true // a new union has no dependents yet
  if (candidateId === unionId) return false
  return !dependentsOf(unions, unionId).has(candidateId)
}

export function nextColor(unions) {
  const used = new Set(unions.map((u) => u.color))
  return COLORS.find((c) => !used.has(c)) || COLORS[unions.length % COLORS.length]
}

/** Darker shade for the detail header band. */
export function shade(hex, amount = 0.6) {
  const n = parseInt(hex.replace('#', ''), 16)
  const ch = (shift) => Math.round(((n >> shift) & 255) * (1 - amount))
  return `rgb(${ch(16)}, ${ch(8)}, ${ch(0)})`
}

/** Status of a union for the UI: synced | warning | error | paused | pending */
export function unionStatus(union, state, settings) {
  if (settings?.paused || union.paused) return 'paused'
  const st = state?.unions?.[union.id]
  if (!st) return 'pending'
  return st.state === 'synced' ? 'synced' : st.state
}

export function missingSources(state, unionId) {
  return (state?.unions?.[unionId]?.sources || []).filter((s) => s.state === 'missing')
}
