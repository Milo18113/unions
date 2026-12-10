<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import SpotifyLogo from '../components/SpotifyLogo.vue'
import { beginConnect, describe, gh, loadAll, remember, store, toast } from '../lib/store.js'
import { GitHub } from '../lib/github.js'
import { redirectUri } from '../lib/spotify.js'
import { randomTopic } from '../lib/crypto.js'
import { local } from '../lib/storage.js'

const TEMPLATE = 'https://github.com/Milo18113/unions/generate'
const TOKEN_URL = 'https://github.com/settings/personal-access-tokens/new?name=Unions&description=Unions+dashboard&expires_in=365&contents=write&actions=write&secrets=write'
const router = useRouter()
const step = ref(local.get('setupStep', store.repo && store.ghToken ? 2 : 1))
const setStep = (n) => { step.value = n; local.set('setupStep', n) }

const repo = ref(store.repo || '')
const token = ref('')
const clientId = ref(store.clientId || '')
const busy = ref(false)
const error = ref('')
const redirect = redirectUri()

// Coming back from Spotify: move on once the token is saved.
watch(() => store.connect?.status, (s) => { if (s === 'done' && step.value === 2) setStep(3) }, { immediate: true })

async function checkGitHub() {
  error.value = ''
  const name = repo.value.trim().replace(/^https:\/\/github\.com\//, '').replace(/\.git$/, '').replace(/\/$/, '')
  if (!/^[\w.-]+\/[\w.-]+$/.test(name)) return (error.value = 'Use the form owner/repo, for example milo/my-unions.')
  const t = token.value.trim() || store.ghToken
  if (!t) return (error.value = 'Paste your GitHub token.')
  busy.value = true
  try {
    const client = new GitHub(name, t)
    await client.getRepo()
    try { await client.workflow() } catch (e) {
      if (e.status === 404) throw new Error('This repo doesn’t have the Unions sync workflow. Create your repo from the Unions template (step 1).')
      throw e
    }
    try { await client.secretsPublicKey() } catch (e) {
      if (e.status === 403 || e.status === 404) throw new Error('Your token needs the “Secrets: Read and write” permission.')
      throw e
    }
    remember('repo', name)
    remember('ghToken', t)
    const cfg = await client.readFile('unions.json').catch(() => null)
    const saved = cfg ? JSON.parse(cfg.text)?.settings?.spotify_client_id : null
    if (saved && !clientId.value) clientId.value = saved
    setStep(2)
  } catch (e) {
    error.value = e.status ? describe(e) : e.message
  } finally {
    busy.value = false
  }
}

function connect() {
  error.value = ''
  const id = clientId.value.trim()
  if (!/^[0-9a-f]{32}$/i.test(id)) return (error.value = 'The Client ID is 32 letters and numbers. Copy it from your app’s settings.')
  remember('clientId', id)
  beginConnect('#/setup')
}

const alertsOn = ref(false)
async function enableAlerts() {
  busy.value = true
  error.value = ''
  try {
    const topic = store.topic || randomTopic()
    await gh().setSecret('NTFY_TOPIC', topic)
    remember('topic', topic)
    store.alertsOn = true
    alertsOn.value = true
  } catch (e) {
    error.value = describe(e)
  } finally {
    busy.value = false
  }
}

async function finish() {
  remember('setupDone', true)
  local.remove('setupStep')
  await loadAll()
  router.push(store.config?.unions?.length ? '/' : '/new')
}

const copy = (text) => navigator.clipboard.writeText(text).then(() => toast('Copied.'), () => toast('Couldn’t copy.', 'error'))
const steps = computed(() => [
  { n: 1, label: 'GitHub' }, { n: 2, label: 'Spotify' }, { n: 3, label: 'Phone alerts' },
])
</script>

<template>
  <div class="page">
    <div class="brand">
      <svg width="32" height="32" viewBox="0 0 48 48" fill="none" stroke="var(--accent)" stroke-width="4" aria-hidden="true"><circle cx="18" cy="24" r="12" /><circle cx="30" cy="24" r="12" /></svg>
      <span>Unions <span style="font-weight: 500; color: var(--muted)">for Spotify</span></span>
    </div>

    <div class="card-setup">
      <ol class="stepper" aria-label="Setup steps">
        <template v-for="(s, i) in steps" :key="s.n">
          <li v-if="i" aria-hidden="true" class="line" />
          <li :aria-current="step === s.n ? 'step' : undefined" class="step" :class="{ done: step > s.n, now: step === s.n }">
            <span class="num"><Icon v-if="step > s.n" name="check" :size="14" style="stroke-width: 3.5" /><template v-else>{{ s.n }}</template></span>{{ s.label }}
          </li>
        </template>
      </ol>

      <!-- Step 1 -->
      <template v-if="step === 1">
        <div class="stack" style="gap: 8px">
          <h1 class="h1">Connect your GitHub repo</h1>
          <p class="lead">Unions runs on GitHub Actions in a repo of your own, so it costs nothing and your data stays with you.</p>
        </div>
        <ol class="howto">
          <li>
            <span class="n">1</span>
            <div class="stack" style="gap: 10px">
              <strong>Create your copy of Unions</strong>
              <span class="sub">GitHub opens “Create a new repository” from the Unions template. Pick a name; private is recommended.</span>
              <a :href="TEMPLATE" target="_blank" rel="noopener" class="pill sm" style="align-self: flex-start">Open the template <Icon name="external" :size="14" /></a>
            </div>
          </li>
          <li>
            <span class="n">2</span>
            <div class="stack" style="gap: 10px">
              <strong>Create a fine-grained token for that repo only</strong>
              <span class="sub">The link pre-fills the permissions (<b>Actions</b>, <b>Contents</b> and <b>Secrets</b>, read and write). Under Repository access, choose “Only select repositories” and pick your copy.</span>
              <a :href="TOKEN_URL" target="_blank" rel="noopener" class="pill sm" style="align-self: flex-start">Create a token <Icon name="external" :size="14" /></a>
            </div>
          </li>
          <li>
            <span class="n">3</span>
            <form class="stack" style="gap: 12px; flex: 1" @submit.prevent="checkGitHub">
              <label class="stack" style="gap: 8px"><strong>Your repo</strong><input v-model="repo" class="field" placeholder="owner/my-unions" autocomplete="off" /></label>
              <label class="stack" style="gap: 8px"><strong>Token</strong><input v-model="token" type="password" class="field mono" :placeholder="store.ghToken ? 'Saved · paste to replace' : 'github_pat_…'" autocomplete="off" /></label>
              <span class="help">The token is saved in this browser only and is sent only to GitHub.</span>
              <button type="submit" class="btn" style="align-self: flex-start" :disabled="busy">{{ busy ? 'Checking…' : 'Continue' }}</button>
            </form>
          </li>
        </ol>
      </template>

      <!-- Step 2 -->
      <template v-else-if="step === 2">
        <div class="done-row">
          <Icon name="branch" :size="16" />
          <span class="grow">Connected to <strong style="color: var(--text)">{{ store.repo }}</strong></span>
          <button class="link" @click="setStep(1)">Change</button>
        </div>
        <div class="stack" style="gap: 8px">
          <h1 class="h1">Connect Spotify</h1>
          <p class="lead">Unions uses a Spotify app of your own, so your account only talks to Spotify and your GitHub repo.</p>
        </div>
        <ol class="howto">
          <li>
            <span class="n">1</span>
            <div class="stack" style="gap: 10px">
              <strong>Create an app in the Spotify Developer Dashboard</strong>
              <span class="sub">Any name works. Tick “Web API” when it asks which APIs you’ll use. Spotify requires Premium for developer apps.</span>
              <a href="https://developer.spotify.com/dashboard/create" target="_blank" rel="noopener" class="pill sm" style="align-self: flex-start">Open the dashboard <Icon name="external" :size="14" /></a>
            </div>
          </li>
          <li>
            <span class="n">2</span>
            <div class="stack" style="gap: 10px; min-width: 0; flex: 1">
              <strong>Add this Redirect URI to the app</strong>
              <div class="copybox"><code class="grow ellipsis">{{ redirect }}</code><button class="pill sm" @click="copy(redirect)">Copy</button></div>
            </div>
          </li>
          <li>
            <span class="n">3</span>
            <div class="stack" style="gap: 10px; flex: 1">
              <label for="client" ><strong>Paste the app’s Client ID</strong></label>
              <input id="client" v-model="clientId" class="field mono" placeholder="e.g. 5f2c0e8b9a7d4c3e…" autocomplete="off" />
            </div>
          </li>
        </ol>
        <p v-if="store.connect?.status === 'working'" class="sub">{{ store.connect.message }}</p>
        <p v-if="store.connect?.status === 'error'" class="error-text">{{ store.connect.message }}</p>
        <div class="foot-row">
          <button class="pill" style="min-height: 48px" @click="setStep(1)">Back</button>
          <button class="btn" :disabled="store.connect?.status === 'working'" @click="connect">Connect Spotify</button>
        </div>
        <p class="help" style="margin-top: -12px">You’ll sign in on Spotify and come right back (twice: once for this dashboard, once for the hourly sync). Access lasts 6 months; Unions reminds you before it runs out.</p>
      </template>

      <!-- Step 3 -->
      <template v-else>
        <div class="done-row"><Icon name="check" :size="16" class="ok" /><span class="grow">GitHub and Spotify are connected.</span></div>
        <div class="stack" style="gap: 8px">
          <h1 class="h1">Phone alerts</h1>
          <p class="lead">Get a notification only when something needs you: a union fails, loses a source, or Spotify access is about to expire.</p>
        </div>
        <template v-if="!alertsOn">
          <p class="sub">Alerts use <a href="https://ntfy.sh" target="_blank" rel="noopener" class="link">ntfy</a>, a free app for iPhone and Android. No account needed.</p>
          <div class="foot-row">
            <button class="pill" style="min-height: 48px" @click="finish">Skip for now</button>
            <button class="btn" :disabled="busy" @click="enableAlerts">{{ busy ? 'Turning on…' : 'Turn on alerts' }}</button>
          </div>
        </template>
        <template v-else>
          <ol class="howto">
            <li><span class="n">1</span><div class="stack" style="gap: 6px"><strong>Install ntfy on your phone</strong><span class="sub">From the App Store or Google Play.</span></div></li>
            <li><span class="n">2</span>
              <div class="stack" style="gap: 10px; min-width: 0; flex: 1">
                <strong>Tap + and subscribe to this topic</strong>
                <div class="copybox"><code class="grow ellipsis">{{ store.topic }}</code><button class="pill sm" @click="copy(store.topic)">Copy</button></div>
                <span class="help">Keep it to yourself: anyone with the topic name can read your alerts.</span>
              </div>
            </li>
          </ol>
          <div class="foot-row"><span /><button class="btn" @click="finish">Finish</button></div>
        </template>
      </template>

      <p v-if="error" class="error-text" role="alert">{{ error }}</p>
    </div>

    <div class="row" style="gap: 12px; color: var(--dim); font-size: 12px">
      <span>Unions is an independent project, not affiliated with Spotify.</span>
      <SpotifyLogo :height="20" />
    </div>
  </div>
</template>

<style scoped>
.page { min-height: 100vh; padding: 24px 24px 48px; display: flex; flex-direction: column; align-items: center; gap: 32px; }
.brand { align-self: stretch; display: flex; align-items: center; gap: 10px; padding: 0 8px; font-size: 22px; font-weight: 800; letter-spacing: -0.02em; }
.card-setup { width: 100%; max-width: 640px; background: var(--panel); border-radius: var(--radius); padding: 40px; display: flex; flex-direction: column; gap: 28px; }
@media (max-width: 640px) { .card-setup { padding: 24px 20px; } .page { padding: 16px 12px 32px; } }
.stepper { list-style: none; margin: 0; padding: 0; display: flex; align-items: center; gap: 12px; font-size: 14px; font-weight: 700; }
.step { display: flex; align-items: center; gap: 8px; color: var(--dim); }
.step.now { color: var(--text); }
.step.done { color: var(--muted); }
.num { width: 28px; height: 28px; border-radius: 9999px; border: 1px solid var(--outline); display: grid; place-items: center; }
.step.now .num { background: var(--accent); color: #000; border-color: var(--accent); }
.step.done .num { background: var(--raised-2); color: var(--accent); border-color: transparent; }
.line { flex: 1 1 24px; height: 1px; background: #3e3e3e; }
.lead { font-size: 15px; color: var(--muted); line-height: 1.5; }
.howto { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 24px; }
.howto li { display: flex; gap: 16px; }
.howto strong { font-size: 16px; }
.n { flex: 0 0 28px; height: 28px; border-radius: 9999px; background: var(--raised-2); display: grid; place-items: center; font-size: 14px; font-weight: 700; }
.copybox { display: flex; align-items: center; gap: 8px; padding: 6px 6px 6px 14px; border-radius: 6px; background: var(--raised); min-width: 0; }
.ellipsis { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.done-row { display: flex; align-items: center; gap: 10px; padding: 12px 16px; border-radius: var(--radius); background: var(--raised); font-size: 14px; color: var(--muted); }
.ok { color: var(--accent); }
.foot-row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding-top: 8px; border-top: 1px solid var(--line); }
</style>
