<script setup>
import { computed, ref } from 'vue'
import Icon from '../components/Icon.vue'
import Cover from '../components/Cover.vue'
import StatusLabel from '../components/StatusLabel.vue'
import { describe, store, syncNow, toast } from '../lib/store.js'
import { changeSummary, clock, greeting, hasChanges, nextRun, plural, timeAgo, untilLabel } from '../lib/format.js'
import { missingSources, sourcesLabel, unionStatus } from '../lib/unions.js'

const filter = ref('all')
const unions = computed(() => store.config?.unions || [])
const settings = computed(() => store.config?.settings || {})
const baseStatus = (u) => unionStatus(u, store.state, settings.value)
const isSyncing = (u) => Boolean(store.syncing && (!store.syncing.union || store.syncing.union === u.id))

const filtered = computed(() => unions.value.filter((u) => {
  const s = baseStatus(u)
  if (filter.value === 'synced') return s === 'synced'
  if (filter.value === 'attention') return s === 'warning' || s === 'error'
  if (filter.value === 'paused') return s === 'paused'
  return true
}))
const attention = computed(() => unions.value.filter((u) => ['warning', 'error'].includes(baseStatus(u))))
const lastRun = computed(() => store.state?.runs?.[0])
const runProblem = computed(() => (lastRun.value?.state === 'failed' && lastRun.value?.error) || null)
const token = computed(() => store.state?.token)
const tokenPill = computed(() => {
  const t = token.value
  if (!t) return { text: 'Spotify connected', cls: '' }
  if (t.needs_reconnect) return { text: 'Reconnect Spotify', cls: 'err' }
  return { text: `Spotify connected · expires ${untilLabel(t.expires_at)}`, cls: t.days_left <= 14 ? 'warn' : '' }
})
const firstName = computed(() => (store.me?.display_name || '').split(' ')[0])
const nextAt = computed(() => clock(nextRun().toISOString()))

const recent = computed(() => {
  const rows = []
  for (const run of store.state?.runs || []) {
    for (const r of run.results || []) {
      if (hasChanges(r) || r.state === 'warning' || r.state === 'error') rows.push({ ...r, time: run.started_at })
      if (rows.length >= 5) return rows
    }
  }
  return rows
})
const unionById = (id) => unions.value.find((u) => u.id === id)

function statusLine(u) {
  if (isSyncing(u)) return { state: 'syncing' }
  const st = baseStatus(u)
  const s = store.state?.unions?.[u.id]
  if (st === 'synced') return { state: st, text: `Synced · ${timeAgo(s?.last_sync)}` }
  if (st === 'warning') {
    const m = missingSources(store.state, u.id).length
    return { state: st, text: m ? `${plural(m, 'source')} missing` : 'Needs attention' }
  }
  return { state: st }
}

function problemText(u) {
  const s = store.state?.unions?.[u.id]
  return `${u.name}: ${s?.message || 'needs attention.'}`
}

async function sync(u = null) {
  try {
    await syncNow(u?.id || null)
    toast(u ? `Syncing ${u.name}…` : 'Syncing all unions…')
  } catch (e) {
    toast(describe(e), 'error')
  }
}
</script>

<template>
  <div class="row wrap between" style="gap: 16px">
    <div class="stack" style="gap: 4px">
      <h1 class="h1">{{ greeting(firstName) }}</h1>
      <p class="sub">{{ plural(unions.length, 'union') }} · next automatic sync at {{ nextAt }}</p>
    </div>
    <div class="row wrap">
      <router-link to="/settings" class="pill" :class="tokenPill.cls">
        <span v-if="!tokenPill.cls" class="dot" />
        <Icon v-else :name="tokenPill.cls === 'err' ? 'error' : 'alert'" :size="16" />
        {{ tokenPill.text }}
      </router-link>
      <button class="btn" :disabled="Boolean(store.syncing) || !unions.length" @click="sync()">
        <Icon name="sync" :size="20" :class="{ spin: store.syncing && !store.syncing.union }" />
        {{ store.syncing && !store.syncing.union ? 'Syncing…' : 'Sync all' }}
      </button>
    </div>
  </div>

  <div v-if="store.error" class="banner">
    <Icon name="error" class="err" />
    <div class="text"><strong>Couldn’t load your unions</strong><span>{{ store.error }}</span></div>
  </div>

  <div v-if="runProblem" class="banner">
    <Icon name="error" class="err" />
    <div class="text"><strong>The last sync failed</strong><span>{{ runProblem }}</span></div>
    <router-link to="/settings" class="pill sm">Open Settings</router-link>
  </div>

  <div v-if="attention.length" class="banner">
    <Icon name="alert" class="warn" />
    <div class="text">
      <strong>{{ plural(attention.length, 'union needs', 'unions need') }} attention</strong>
      <span v-for="u in attention.slice(0, 3)" :key="u.id">{{ problemText(u) }}</span>
    </div>
    <router-link :to="`/union/${attention[0].id}`" class="pill sm">Review</router-link>
  </div>

  <div class="row wrap" style="gap: 8px">
    <button v-for="f in [['all', 'All'], ['synced', 'Synced'], ['attention', 'Needs attention'], ['paused', 'Paused']]"
            :key="f[0]" class="chip" :class="{ on: filter === f[0] }" @click="filter = f[0]">{{ f[1] }}</button>
  </div>

  <section class="stack" style="gap: 12px">
    <div class="row between" style="align-items: baseline">
      <h2 class="h2">Your unions</h2>
    </div>
    <div v-if="!store.loaded && !store.error" class="skeleton" />
    <div v-else class="grid-cards">
      <div v-for="u in filtered" :key="u.id" class="card">
        <div class="cover-wrap">
          <Cover :color="u.color" :count="(u.sources || []).length" size="100%" :radius="6" glyph="45%"
                 style="box-shadow: 0 8px 24px rgba(0,0,0,.5)" />
          <button class="sync" :class="{ busy: isSyncing(u) }" :aria-label="`Sync ${u.name}`"
                  :disabled="Boolean(store.syncing)" @click="sync(u)">
            <Icon name="sync" :size="22" :class="{ spin: isSyncing(u) }" />
          </button>
        </div>
        <router-link :to="`/union/${u.id}`" class="card-title">{{ u.name }}</router-link>
        <span class="clamp">{{ sourcesLabel(u) }}</span>
        <StatusLabel v-bind="statusLine(u)" />
      </div>
      <router-link to="/new" class="card">
        <span style="aspect-ratio: 1 / 1; border-radius: 6px; background: #242424; display: grid; place-items: center; color: var(--muted)">
          <Icon name="plus" size="40%" style="stroke-width: 1.5" />
        </span>
        <span class="card-title">New union</span>
        <span class="clamp">Pick playlists, Liked Songs or other unions</span>
      </router-link>
    </div>
  </section>

  <section v-if="recent.length" class="stack" style="gap: 12px">
    <div class="row between" style="align-items: baseline">
      <h2 class="h2">Recent activity</h2>
      <router-link to="/activity" style="font-size: 14px; font-weight: 700">See all</router-link>
    </div>
    <div class="table-wrap">
      <table class="t">
        <thead>
          <tr>
            <th scope="col" style="width: 12%">Time</th>
            <th scope="col" style="width: 30%">Union</th>
            <th scope="col" style="width: 40%">Changes</th>
            <th scope="col" style="width: 18%">Status</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(r, i) in recent" :key="i">
            <td>{{ clock(r.time) }}</td>
            <td>
              <router-link :to="`/union/${r.union}`" class="union-cell">
                <Cover :color="unionById(r.union)?.color" :count="(unionById(r.union)?.sources || []).length" :size="40" glyph="0" />
                {{ r.name }}
              </router-link>
            </td>
            <td>{{ changeSummary(r) }}</td>
            <td><StatusLabel :state="r.state" :text="r.state === 'warning' ? 'Source missing' : ''" style="font-size: 14px" /></td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
