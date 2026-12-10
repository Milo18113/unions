<script setup>
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import Toggle from '../components/Toggle.vue'
import SpotifyLogo from '../components/SpotifyLogo.vue'
import { beginConnect, describe, gh, remember, saveConfig, signOut, store, toast } from '../lib/store.js'
import { GitHub } from '../lib/github.js'
import { randomTopic } from '../lib/crypto.js'
import { clock, nextRun, shortDate, untilLabel } from '../lib/format.js'

const VERSION = '0.1.0'
const SOURCE = 'https://github.com/Milo18113/unions'
const router = useRouter()
const busy = ref('')
const editingClient = ref(false)
const clientDraft = ref(store.clientId || '')
const editingToken = ref(false)
const tokenDraft = ref('')

const token = computed(() => store.state?.token)
const settings = computed(() => store.config?.settings || { alerts: {} })
const maskedClient = computed(() => store.clientId ? '••••••••' + store.clientId.slice(-4) : 'Not set')
const subscribeUrl = computed(() => store.topic ? `https://ntfy.sh/${store.topic}` : '')

async function act(key, fn, ok) {
  busy.value = key
  try {
    await fn()
    if (ok) toast(ok)
  } catch (e) {
    toast(describe(e), 'error')
  } finally {
    busy.value = ''
  }
}

const reconnect = () => beginConnect('#/settings')

const saveClient = () => act('client', async () => {
  const id = clientDraft.value.trim()
  if (!/^[0-9a-f]{32}$/i.test(id)) throw new Error('That doesn’t look like a Spotify Client ID (32 letters and numbers).')
  remember('clientId', id)
  await saveConfig((cfg) => { cfg.settings.spotify_client_id = id }, 'Change Spotify Client ID')
  editingClient.value = false
}, 'Client ID saved. Reconnect Spotify so the hourly sync uses it.')

const saveToken = () => act('token', async () => {
  const t = tokenDraft.value.trim()
  await new GitHub(store.repo, t).getRepo()
  remember('ghToken', t)
  tokenDraft.value = ''
  editingToken.value = false
}, 'GitHub token updated.')

function changeRepo() {
  remember('setupDone', false)
  router.push('/setup')
}

const setAlerts = (on) => act('alerts', async () => {
  if (on) {
    const topic = store.topic || randomTopic()
    await gh().setSecret('NTFY_TOPIC', topic)
    remember('topic', topic)
    store.alertsOn = true
  } else {
    await gh().deleteSecret('NTFY_TOPIC')
    store.alertsOn = false
  }
}, on ? 'Phone alerts on. Subscribe to your topic in the ntfy app.' : 'Phone alerts off.')

const setAlertKind = (kind, value) => act('kinds', () => saveConfig((cfg) => {
  cfg.settings.alerts[kind] = value
}, 'Update alert settings'))

const setPausedAll = (value) => act('pause', () => saveConfig((cfg) => {
  cfg.settings.paused = value
}, value ? 'Pause all unions' : 'Resume all unions'), value ? 'All unions paused.' : 'All unions resumed.')

const copyLink = () => act('copy', () => navigator.clipboard.writeText(subscribeUrl.value), 'Subscribe link copied.')

const sendTest = () => act('test', async () => {
  const res = await fetch('https://ntfy.sh/', {
    method: 'POST',
    body: JSON.stringify({ topic: store.topic, title: 'Unions', message: 'Phone alerts work. You’ll only hear from Unions when something needs attention.', tags: ['white_check_mark'] }),
  })
  if (!res.ok) throw new Error('ntfy didn’t accept the test message.')
}, 'Test alert sent.')
</script>

<template>
  <h1 class="h1">Settings</h1>

  <section class="sec">
    <h2 class="sh">Spotify</h2>
    <div class="srow">
      <div class="row" style="gap: 14px">
        <span class="avatar">{{ (store.me?.display_name || '?').slice(0, 1).toUpperCase() }}</span>
        <div class="sl">
          <span class="st">{{ store.me ? `Connected as ${store.me.display_name || store.me.id}` : 'Connected' }}</span>
          <span v-if="token?.needs_reconnect" class="sd err">Access expired. Reconnect to keep syncing.</span>
          <span v-else-if="token" class="sd">Access expires {{ shortDate(token.expires_at) }} · {{ untilLabel(token.expires_at) }}</span>
          <span v-else class="sd">Waiting for the first sync to confirm access</span>
        </div>
      </div>
      <button class="pill" :disabled="store.connect?.status === 'working'" @click="reconnect">Reconnect</button>
    </div>
    <p v-if="store.connect?.status === 'error'" class="error-text">{{ store.connect.message }}</p>
    <p v-else-if="store.connect?.status === 'working'" class="sub">{{ store.connect.message }}</p>
    <p v-else-if="store.connect?.status === 'done'" class="sub">Spotify reconnected. Access lasts 6 months.</p>
    <div class="srow">
      <div class="sl"><span class="st">Client ID</span><span class="sd">From your app in the Spotify Developer Dashboard</span></div>
      <div v-if="!editingClient" class="row"><code style="color: var(--muted)">{{ maskedClient }}</code><button class="pill" @click="editingClient = true">Change</button></div>
      <form v-else class="row wrap" @submit.prevent="saveClient">
        <input v-model="clientDraft" class="field mono" style="width: 300px; height: 44px" aria-label="Spotify Client ID" />
        <button class="pill" :disabled="busy === 'client'">Save</button>
        <button type="button" class="pill quiet" @click="editingClient = false">Cancel</button>
      </form>
    </div>
  </section>

  <section class="sec">
    <h2 class="sh">GitHub</h2>
    <div class="srow">
      <div class="sl"><span class="st">Repository</span><span class="sd">{{ store.repo }} · your unions and their history live here</span></div>
      <button class="pill" @click="changeRepo">Change</button>
    </div>
    <div class="srow">
      <div class="sl"><span class="st">Access token</span><span class="sd">Fine-grained, this repo only · saved in this browser only</span></div>
      <button v-if="!editingToken" class="pill" @click="editingToken = true">Update</button>
      <form v-else class="row wrap" @submit.prevent="saveToken">
        <input v-model="tokenDraft" type="password" class="field mono" style="width: 300px; height: 44px" aria-label="New GitHub token" placeholder="github_pat_…" />
        <button class="pill" :disabled="busy === 'token' || !tokenDraft">Save</button>
        <button type="button" class="pill quiet" @click="editingToken = false">Cancel</button>
      </form>
    </div>
  </section>

  <section class="sec">
    <h2 class="sh">Phone alerts</h2>
    <div class="srow">
      <div class="sl"><span class="st">Send alerts to my phone</span><span class="sd">Uses the free ntfy app. Subscribe to your topic once and you’re set.</span></div>
      <Toggle :model-value="store.alertsOn" label="Send alerts to my phone" :disabled="busy === 'alerts'" @update:model-value="setAlerts" />
    </div>
    <div v-if="store.alertsOn" class="srow">
      <div class="sl">
        <span class="st">Your topic</span>
        <code v-if="store.topic" style="color: var(--muted)">{{ store.topic }}</code>
        <span v-else class="sd">Saved in your repo from another browser. Turn alerts off and on to see a new one here.</span>
      </div>
      <div v-if="store.topic" class="row wrap" style="gap: 8px">
        <button class="pill" @click="copyLink">Copy subscribe link</button>
        <button class="pill" :disabled="busy === 'test'" @click="sendTest">Send test alert</button>
      </div>
    </div>
    <div class="srow">
      <div class="sl"><span class="st">Alert me when</span><span class="sd">Nothing else: no alerts for regular syncs.</span></div>
      <div class="stack" style="gap: 10px; font-size: 14px">
        <label class="row" style="gap: 10px"><input type="checkbox" class="cb" :checked="settings.alerts?.problems !== false" @change="setAlertKind('problems', $event.target.checked)" />A union fails or loses a source</label>
        <label class="row" style="gap: 10px"><input type="checkbox" class="cb" :checked="settings.alerts?.token !== false" @change="setAlertKind('token', $event.target.checked)" />Spotify access expires in 14 days</label>
      </div>
    </div>
  </section>

  <section class="sec">
    <h2 class="sh">Sync</h2>
    <div class="srow">
      <div class="sl"><span class="st">Schedule</span><span class="sd">Every hour at minute 07 (UTC), on your GitHub Actions minutes</span></div>
      <span class="sub">Next run at {{ clock(nextRun().toISOString()) }}</span>
    </div>
    <div class="srow">
      <div class="sl"><span class="st">Pause all unions</span><span class="sd">Stops every sync until you turn it back on</span></div>
      <Toggle :model-value="Boolean(settings.paused)" label="Pause all unions" :disabled="busy === 'pause'" @update:model-value="setPausedAll" />
    </div>
  </section>

  <section class="sec">
    <h2 class="sh">About</h2>
    <div class="srow" style="align-items: flex-start">
      <div class="row" style="gap: 14px">
        <svg width="44" height="44" viewBox="0 0 48 48" fill="none" stroke="var(--accent)" stroke-width="4" aria-hidden="true"><circle cx="18" cy="24" r="12" /><circle cx="30" cy="24" r="12" /></svg>
        <div class="sl"><span class="st" style="font-size: 18px; font-weight: 800">Unions <span style="font-weight: 500; color: var(--muted)">for Spotify</span></span><span class="sd">Version {{ VERSION }} · keeps a playlist synced as the union of others</span></div>
      </div>
      <div class="row wrap" style="gap: 8px">
        <a :href="SOURCE" target="_blank" rel="noopener" class="pill">Source code on GitHub</a>
        <button class="pill danger" @click="signOut">Sign out of this browser</button>
      </div>
    </div>
    <div class="srow">
      <span class="help" style="flex: 1 1 320px">Content provided by Spotify. Unions is an independent project and isn’t affiliated with or endorsed by Spotify.</span>
      <SpotifyLogo :height="28" />
    </div>
  </section>
</template>

<style scoped>
.sec { background: var(--card); border-radius: var(--radius); padding: 8px 24px; display: flex; flex-direction: column; }
.sh { margin: 12px 0 4px; font-size: 20px; font-weight: 700; }
.srow { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 16px; padding: 16px 0; border-top: 1px solid var(--line); }
.sh + .srow { border-top: 0; }
.sl { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.st { font-size: 16px; font-weight: 700; }
.sd { font-size: 14px; color: var(--muted); }
.sd.err { color: var(--error); }
.avatar { width: 44px; height: 44px; flex: 0 0 44px; border-radius: 9999px; background: #8D67AB; display: grid; place-items: center; font-weight: 700; }
.cb { width: 18px; height: 18px; margin: 0; accent-color: var(--accent); }
@media (max-width: 640px) { .sec { padding: 8px 16px; } }
</style>
