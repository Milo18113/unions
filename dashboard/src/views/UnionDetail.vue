<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import Cover from '../components/Cover.vue'
import StatusLabel from '../components/StatusLabel.vue'
import Modal from '../components/Modal.vue'
import { describe, saveConfig, store, syncNow, toast } from '../lib/store.js'
import { NeedsLogin, hasSession, spotify, startLogin } from '../lib/spotify.js'
import { changeSummary, clock, dayLabel, plural, shortDate, timeAgo } from '../lib/format.js'
import { missingSources, shade, sourceKey, sourcesLabel, unionStatus, usedBy } from '../lib/unions.js'

const route = useRoute()
const router = useRouter()
const union = computed(() => (store.config?.unions || []).find((u) => u.id === route.params.id))
const st = computed(() => store.state?.unions?.[union.value?.id] || null)
const status = computed(() => union.value ? unionStatus(union.value, store.state, store.config?.settings) : 'pending')
const missing = computed(() => missingSources(store.state, union.value?.id))
const syncing = computed(() => Boolean(store.syncing && (!store.syncing.union || store.syncing.union === union.value?.id)))
const busy = ref(false)
const confirmDelete = ref(false)
const dependents = computed(() => union.value ? usedBy(store.config.unions, union.value.id) : [])

const sources = computed(() => {
  const reported = Object.fromEntries((st.value?.sources || []).map((s) => [s.key, s]))
  return (union.value?.sources || []).map((s) => ({ ...s, report: reported[sourceKey(s)] || null }))
})

const history = computed(() => {
  const rows = []
  for (const run of store.state?.runs || []) {
    const r = (run.results || []).find((x) => x.union === union.value?.id)
    if (r) rows.push({ ...r, time: run.started_at })
    if (rows.length >= 8) break
  }
  return rows
})

const meta = computed(() => {
  const parts = [sourcesLabel(union.value)]
  if (st.value?.tracks != null) parts.push(plural(st.value.tracks, 'song'))
  if (st.value?.last_sync) parts.push(`synced ${timeAgo(st.value.last_sync)}`)
  return parts.join(' · ')
})

async function run(fn, okMessage) {
  busy.value = true
  try {
    await fn()
    if (okMessage) toast(okMessage)
  } catch (e) {
    if (e instanceof NeedsLogin) {
      toast('Sign in to Spotify first.', 'error')
      startLogin({ clientId: store.clientId, purpose: 'session', returnTo: `#${route.fullPath}` })
      return
    }
    toast(describe(e), 'error')
  } finally {
    busy.value = false
  }
}

const sync = () => run(() => syncNow(union.value.id), `Syncing ${union.value.name}…`)
const togglePause = () => run(() => saveConfig((cfg) => {
  const u = cfg.unions.find((x) => x.id === union.value.id)
  if (u) u.paused = !u.paused
}, `${union.value.paused ? 'Resume' : 'Pause'} ${union.value.name}`), union.value.paused ? 'Resumed' : 'Paused')

const removeSource = (src) => run(() => saveConfig((cfg) => {
  const u = cfg.unions.find((x) => x.id === union.value.id)
  if (u) u.sources = u.sources.filter((s) => sourceKey(s) !== src.key)
}, `Remove ${src.name} from ${union.value.name}`), `Removed ${src.name}. Its songs leave the union on the next sync.`)

async function doDelete() {
  const u = union.value
  await run(async () => {
    if (!hasSession()) throw new NeedsLogin()
    await spotify.deletePlaylist(u.target)
    await saveConfig((cfg) => { cfg.unions = cfg.unions.filter((x) => x.id !== u.id) }, `Delete union ${u.name}`)
    confirmDelete.value = false
    router.push('/')
  }, `Deleted ${u.name}. You can restore the playlist from your Spotify account page for 90 days.`)
}
</script>

<template>
  <div v-if="!union" class="main-pad">
    <div class="empty">
      <p>{{ store.loaded ? 'This union doesn’t exist anymore.' : 'Loading…' }}</p>
      <router-link v-if="store.loaded" to="/" class="pill">Back to Home</router-link>
    </div>
  </div>
  <template v-else>
    <header class="hero" :style="{ background: shade(union.color || '#2a2a2a', 0.6) }">
      <Cover :color="union.color" :count="union.sources.length" :size="200" :radius="6" glyph="45%"
             style="box-shadow: 0 8px 40px rgba(0,0,0,.5)" class="hero-cover" />
      <div class="stack grow" style="gap: 8px; flex: 1 1 320px">
        <span style="font-size: 14px; font-weight: 700">Union</span>
        <h1 class="title">{{ union.name }}</h1>
        <p style="margin-top: 8px; font-size: 14px; color: #e6e6e6">{{ meta }}</p>
      </div>
    </header>

    <div class="main-pad">
      <div class="row wrap">
        <button class="bigsync" :aria-label="`Sync ${union.name} now`" :disabled="Boolean(store.syncing) || busy" @click="sync">
          <Icon name="sync" :size="26" :class="{ spin: syncing }" />
        </button>
        <router-link :to="`/union/${union.id}/edit`" class="pill">Edit</router-link>
        <button class="pill" :disabled="busy" @click="togglePause">{{ union.paused ? 'Resume' : 'Pause' }}</button>
        <a class="pill" :href="`https://open.spotify.com/playlist/${union.target}`" target="_blank" rel="noopener">
          Open in Spotify <Icon name="external" :size="14" />
        </a>
        <button class="pill quiet" @click="confirmDelete = true">Delete</button>
      </div>

      <div v-if="syncing" class="banner"><Icon name="sync" class="spin" /><div class="text"><strong>Syncing…</strong><span>This takes about a minute on GitHub Actions.</span></div></div>

      <div v-if="status === 'error'" class="banner">
        <Icon name="error" class="err" />
        <div class="text"><strong>This union couldn’t sync</strong><span>{{ st?.message }}</span></div>
        <router-link :to="`/union/${union.id}/edit`" class="pill sm">Edit union</router-link>
      </div>

      <div v-for="m in missing" :key="m.key" class="banner">
        <Icon name="alert" class="warn" />
        <div class="text">
          <strong>{{ missing.length }} of {{ union.sources.length }} sources {{ missing.length === 1 ? 'is' : 'are' }} missing</strong>
          <span>“{{ m.name }}” was deleted or you lost access. Unions keeps syncing from the other sources. The {{ plural(m.tracks, 'song') }} that came from it stay until you remove it. If you deleted it by mistake, restore it from your Spotify account page (Recover playlists).</span>
        </div>
        <div class="row" style="gap: 8px">
          <router-link :to="`/union/${union.id}/edit`" class="pill sm">Replace</router-link>
          <button class="pill sm" :disabled="busy" @click="removeSource(m)">Remove source</button>
        </div>
      </div>

      <section class="stack" style="gap: 12px">
        <h2 class="h2">Sources</h2>
        <div class="table-wrap">
          <table class="t">
            <thead><tr><th scope="col" style="width: 50%">Source</th><th scope="col" style="width: 20%">Songs</th><th scope="col" style="width: 30%">Status</th></tr></thead>
            <tbody>
              <tr v-for="s in sources" :key="sourceKey(s)">
                <td>
                  <div class="union-cell">
                    <Cover v-if="s.type === 'union'" :color="store.config.unions.find((u) => u.id === s.id)?.color" :size="40" glyph="60%" />
                    <span v-else class="tile" :class="{ heart: s.type === 'liked' }">
                      <svg v-if="s.type === 'liked'" width="20" height="20" viewBox="0 0 24 24" fill="var(--accent)" aria-hidden="true"><path d="M12 21s-7.5-4.6-9.6-9.3C.9 8.3 3 4.5 6.6 4.5c2.1 0 3.9 1.2 5.4 3.2 1.5-2 3.3-3.2 5.4-3.2 3.6 0 5.7 3.8 4.2 7.2C19.5 16.4 12 21 12 21z" /></svg>
                      <Icon v-else name="note" :size="20" />
                    </span>
                    <span class="stack" style="gap: 2px">
                      <router-link v-if="s.type === 'union'" :to="`/union/${s.id}`" style="color: var(--text)">{{ s.name }}</router-link>
                      <span v-else>{{ s.name }}</span>
                      <span style="color: var(--muted); font-size: 13px">{{ s.type === 'liked' ? 'Your library' : s.type === 'union' ? 'Union · syncs first' : 'Playlist' }}</span>
                    </span>
                  </div>
                </td>
                <td>{{ s.report ? (s.report.state === 'missing' ? `${s.report.tracks} kept` : s.report.tracks) : '—' }}</td>
                <td>
                  <StatusLabel v-if="s.report?.state === 'missing'" state="warning" :text="`Missing since ${shortDate(s.report.missing_since)}`" style="font-size: 14px" />
                  <StatusLabel v-else-if="s.report" state="synced" text="Synced" style="font-size: 14px; color: var(--text)" />
                  <StatusLabel v-else state="pending" text="Next sync" style="font-size: 14px" />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="stack" style="gap: 12px">
        <div class="row between" style="align-items: baseline">
          <h2 class="h2">History</h2>
          <router-link :to="{ path: '/activity', query: { union: union.id } }" style="font-size: 14px; font-weight: 700">See all activity</router-link>
        </div>
        <p v-if="!history.length" class="sub">No syncs yet. The first one starts within a minute of creating the union.</p>
        <div v-else class="table-wrap">
          <table class="t">
            <thead><tr><th scope="col" style="width: 22%">Time</th><th scope="col" style="width: 52%">Changes</th><th scope="col" style="width: 26%">Status</th></tr></thead>
            <tbody>
              <tr v-for="(h, i) in history" :key="i">
                <td style="padding: 14px 16px">{{ dayLabel(h.time) }}, {{ clock(h.time) }}</td>
                <td class="strong" style="padding: 14px 16px">{{ changeSummary(h) }}</td>
                <td style="padding: 14px 16px"><StatusLabel :state="h.state" :text="h.state === 'warning' ? 'Source missing' : ''" style="font-size: 14px" /></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>

    <Modal v-if="confirmDelete" :title="`Delete “${union.name}”?`" @close="confirmDelete = false">
      <template v-if="dependents.length">
        <p class="sub" style="font-size: 15px; line-height: 1.5">{{ dependents.map((d) => d.name).join(', ') }} {{ dependents.length === 1 ? 'uses' : 'use' }} this union as a source. Remove it there first.</p>
        <div class="row" style="justify-content: flex-end; margin-top: 12px"><button class="pill" style="min-height: 48px" @click="confirmDelete = false">OK</button></div>
      </template>
      <template v-else>
        <p class="sub" style="font-size: 15px; line-height: 1.5">Unions stops syncing it and deletes the playlist from your Spotify library. You can restore the playlist from your Spotify account page (Recover playlists) for 90 days.</p>
        <p class="help" v-if="!hasSession()">You’ll be asked to sign in to Spotify first.</p>
        <div class="row" style="justify-content: flex-end; margin-top: 12px; gap: 12px">
          <button class="pill" style="min-height: 48px" @click="confirmDelete = false">Cancel</button>
          <button class="danger-btn" :disabled="busy" @click="doDelete">Delete union</button>
        </div>
      </template>
    </Modal>
  </template>
</template>

<style scoped>
.hero { padding: 48px 32px 28px; display: flex; flex-wrap: wrap; align-items: flex-end; gap: 24px; }
.title { font-size: clamp(40px, 6vw, 72px); line-height: 1; font-weight: 800; letter-spacing: -0.04em; word-break: break-word; }
.main-pad { padding: 24px 32px 40px; display: flex; flex-direction: column; gap: 28px; }
.bigsync { width: 56px; height: 56px; border-radius: 9999px; border: 0; background: var(--accent); color: #000; display: grid; place-items: center; margin-right: 8px; }
.bigsync:hover:not(:disabled) { transform: scale(1.04); }
.tile { width: 40px; height: 40px; flex: 0 0 40px; border-radius: 4px; background: var(--raised-2); display: grid; place-items: center; color: var(--muted); }
@media (max-width: 640px) { .hero { padding: 32px 16px 20px; } .main-pad { padding: 20px 16px 32px; } :deep(.hero-cover) { width: 140px !important; height: 140px !important; flex-basis: 140px !important; } }
</style>
