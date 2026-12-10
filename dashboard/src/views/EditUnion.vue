<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import Cover from '../components/Cover.vue'
import { describe, saveConfig, store, toast } from '../lib/store.js'
import { NeedsLogin, hasSession, imageOf, sessionHasScope, spotify, startLogin, trackCount } from '../lib/spotify.js'
import { renderCoverJpeg } from '../lib/cover.js'
import { randomId } from '../lib/crypto.js'
import { buildDescription, canInclude, nextColor, sourceKey } from '../lib/unions.js'
import { plural } from '../lib/format.js'

const route = useRoute()
const router = useRouter()
const editing = computed(() => route.name === 'edit')
const existing = computed(() => editing.value ? (store.config?.unions || []).find((u) => u.id === route.params.id) : null)

const name = ref(existing.value?.name || '')
const sources = ref(existing.value ? JSON.parse(JSON.stringify(existing.value.sources)) : [])
const targetMode = ref('new')
const existingTarget = ref('')
const confirmReplace = ref(false)
const search = ref('')
const kind = ref('all')
const playlists = ref(null)
const likedTotal = ref(null)
const loadError = ref('')
const needLogin = ref(!hasSession())
// New unions get a cover, which needs one extra Spotify permission (asked once).
const missingScope = ref(!editing.value && hasSession() && !sessionHasScope('ugc-image-upload'))
const busy = ref(false)
const formError = ref('')

const unions = computed(() => store.config?.unions || [])
const unionTargets = computed(() => new Set(unions.value.map((u) => u.target)))
const selected = computed(() => new Set(sources.value.map(sourceKey)))
const playlistOptions = computed(() => (playlists.value || []).filter((p) => !unionTargets.value.has(p.id)))
const q = computed(() => search.value.trim().toLowerCase())
const match = (text) => !q.value || text.toLowerCase().includes(q.value)
const shownPlaylists = computed(() => kind.value === 'unions' ? [] : playlistOptions.value.filter((p) => match(p.name || '')))
const shownLiked = computed(() => kind.value === 'all' && match('Liked Songs'))
const shownUnions = computed(() => kind.value === 'playlists' ? [] : unions.value.filter((u) => u.id !== existing.value?.id && match(u.name)))
const targetChoices = computed(() => playlistOptions.value.filter((p) => !selected.value.has(`playlist:${p.id}`)))
const description = computed(() => buildDescription(sources.value.map((s) => s.name)))

async function load() {
  loadError.value = ''
  try {
    const [me, list, liked] = await Promise.all([spotify.me(), spotify.playlists(), spotify.likedTotal()])
    store.me = me
    likedTotal.value = liked
    // The API only lets Unions read playlists you own or collaborate on.
    playlists.value = list.filter((p) => p && (p.owner?.id === me.id || p.collaborative))
  } catch (e) {
    if (e instanceof NeedsLogin) needLogin.value = true
    else loadError.value = describe(e)
  }
}
onMounted(() => { if (!needLogin.value && !missingScope.value) load() })

function signIn() {
  startLogin({ clientId: store.clientId, purpose: 'session', returnTo: `#${route.fullPath}` })
}

function toggle(src) {
  const key = sourceKey(src)
  if (selected.value.has(key)) sources.value = sources.value.filter((s) => sourceKey(s) !== key)
  else sources.value = [...sources.value, src]
}
const remove = (s) => { sources.value = sources.value.filter((x) => sourceKey(x) !== sourceKey(s)) }

const unionBlocked = (u) => !canInclude(unions.value, existing.value?.id, u.id)

async function save() {
  formError.value = ''
  const trimmed = name.value.trim()
  if (!trimmed) return (formError.value = 'Give your union a name.')
  if (!sources.value.length) return (formError.value = 'Pick at least one source.')
  if (!editing.value && targetMode.value === 'existing') {
    if (!existingTarget.value) return (formError.value = 'Pick the playlist to use.')
    if (!confirmReplace.value) return (formError.value = 'Confirm that its current songs can be replaced.')
  }
  busy.value = true
  try {
    if (editing.value) {
      const u = existing.value
      if (trimmed !== u.name) {
        try { await spotify.updatePlaylist(u.target, { name: trimmed }) } catch (e) { if (!(e instanceof NeedsLogin)) throw e }
      }
      await saveConfig((cfg) => {
        const x = cfg.unions.find((y) => y.id === u.id)
        if (x) { x.name = trimmed; x.sources = sources.value }
      }, `Edit union ${trimmed}`)
      toast('Saved. Syncing now…')
      router.push(`/union/${u.id}`)
    } else {
      const color = nextColor(store.config?.unions || [])
      let target = existingTarget.value
      let coverFailed = false
      if (targetMode.value === 'new') {
        target = (await spotify.createPlaylist(trimmed, description.value)).id
        try {
          await spotify.uploadCover(target, renderCoverJpeg(color, sources.value.length))
        } catch {
          coverFailed = true // never block creating the union over its picture
        }
      }
      const id = randomId()
      await saveConfig((cfg) => {
        cfg.unions.push({ id, name: trimmed, target, color, paused: false, sources: sources.value })
      }, `Create union ${trimmed}`)
      toast(coverFailed
        ? `Created ${trimmed}, but Spotify didn’t take the cover. First sync starting…`
        : `Created ${trimmed}. First sync starting…`)
      router.push(`/union/${id}`)
    }
  } catch (e) {
    if (e instanceof NeedsLogin) needLogin.value = true
    formError.value = describe(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="stack" style="gap: 12px">
    <router-link :to="editing ? `/union/${route.params.id}` : '/'" class="row" style="gap: 6px; font-size: 14px; font-weight: 700; align-self: flex-start">
      <Icon name="back" :size="18" />Back
    </router-link>
    <h1 class="h1">{{ editing ? `Edit ${existing?.name || 'union'}` : 'New union' }}</h1>
  </div>

  <div v-if="editing && !existing" class="empty"><p>This union doesn’t exist anymore.</p></div>

  <div v-else class="cols">
    <form class="stack form" style="gap: 28px" @submit.prevent="save">
      <div class="stack" style="gap: 8px">
        <label for="union-name" class="label">Name</label>
        <input id="union-name" v-model="name" class="field" maxlength="100" autocomplete="off" placeholder="e.g. Warmup" />
      </div>

      <div class="stack" style="gap: 8px">
        <span class="label">Sources <span style="color: var(--muted); font-weight: 400">· {{ sources.length }} selected</span></span>
        <p v-if="!sources.length" class="help">Pick sources from the list. You can mix playlists, Liked Songs and other unions.</p>
        <div v-for="s in sources" :key="sourceKey(s)" class="picked">
          <Cover v-if="s.type === 'union'" :color="unions.find((u) => u.id === s.id)?.color" :size="40" glyph="60%" />
          <span v-else class="tile"><Icon :name="s.type === 'liked' ? 'heart' : 'note'" :size="20" /></span>
          <span class="grow stack" style="gap: 2px">
            <span style="font-size: 15px">{{ s.name }}</span>
            <span style="font-size: 13px; color: var(--muted)">{{ s.type === 'union' ? 'Union · syncs before this one' : s.type === 'liked' ? 'Your library' : 'Playlist' }}</span>
          </span>
          <button type="button" class="icon-btn" :aria-label="`Remove ${s.name}`" @click="remove(s)"><Icon name="close" :size="18" /></button>
        </div>
      </div>

      <fieldset v-if="!editing" class="stack" style="gap: 8px; margin: 0; padding: 0; border: 0">
        <legend class="label" style="padding: 0; margin-bottom: 8px">Target playlist</legend>
        <label class="choice" :class="{ on: targetMode === 'new' }">
          <input v-model="targetMode" type="radio" value="new" />
          <span class="stack" style="gap: 2px"><strong>Create a new playlist</strong><span class="sub">Unions creates “{{ name.trim() || 'your union' }}” in your library.</span></span>
        </label>
        <label class="choice" :class="{ on: targetMode === 'existing' }">
          <input v-model="targetMode" type="radio" value="existing" />
          <span class="stack" style="gap: 2px"><strong>Use an existing playlist</strong><span class="sub">Its current songs get replaced by the union.</span></span>
        </label>
        <template v-if="targetMode === 'existing'">
          <select v-model="existingTarget" class="field" aria-label="Existing playlist">
            <option value="" disabled>Choose a playlist</option>
            <option v-for="p in targetChoices" :key="p.id" :value="p.id">{{ p.name }}</option>
          </select>
          <label class="row" style="gap: 10px; font-size: 14px"><input v-model="confirmReplace" type="checkbox" style="width: 18px; height: 18px; accent-color: var(--accent)" />Replace its current songs</label>
        </template>
      </fieldset>
      <div v-else class="stack" style="gap: 8px">
        <span class="label">Target playlist</span>
        <p class="sub">{{ existing.name }} · <a :href="`https://open.spotify.com/playlist/${existing.target}`" target="_blank" rel="noopener" class="link">open in Spotify</a></p>
      </div>

      <div class="stack" style="gap: 8px">
        <span class="label">Description on Spotify</span>
        <p class="desc">{{ description }}</p>
        <span class="help">Unions writes this for you and puts it back if it’s edited.</span>
      </div>

      <p v-if="formError" class="error-text" role="alert">{{ formError }}</p>
      <div class="row wrap">
        <button type="submit" class="btn" :disabled="busy">{{ busy ? 'Saving…' : editing ? 'Save changes' : 'Create union' }}</button>
        <router-link :to="editing ? `/union/${route.params.id}` : '/'" class="pill" style="min-height: 48px">Cancel</router-link>
      </div>
    </form>

    <section class="picker" aria-label="Add sources">
      <h2 style="margin: 0 8px; font-size: 20px; font-weight: 700">Add sources</h2>
      <div v-if="needLogin || missingScope" class="stack" style="gap: 12px; margin: 0 8px">
        <p v-if="needLogin" class="sub">Sign in to Spotify to see your playlists.</p>
        <p v-else class="sub">New unions get a cover with their circles. Spotify needs you to allow that once: sign in again and you’re set.</p>
        <button class="btn" style="align-self: flex-start" @click="signIn">Sign in to Spotify</button>
      </div>
      <template v-else>
        <label class="search">
          <Icon name="search" :size="18" />
          <input v-model="search" aria-label="Search" placeholder="Search your playlists and unions" />
        </label>
        <div class="row wrap" style="gap: 8px; margin: 0 8px">
          <button v-for="k in [['all', 'All'], ['playlists', 'Playlists'], ['unions', 'Unions']]" :key="k[0]" type="button"
                  class="chip" :class="{ on: kind === k[0] }" @click="kind = k[0]">{{ k[1] }}</button>
        </div>
        <p v-if="loadError" class="error-text" style="margin: 0 8px">{{ loadError }} <button class="link" @click="load">Retry</button></p>
        <div v-else-if="playlists === null" class="skeleton" style="margin: 0 8px" />
        <div v-else class="stack">
          <template v-if="shownLiked">
            <span class="group">Your library</span>
            <div class="opt">
              <span class="tile"><svg width="20" height="20" viewBox="0 0 24 24" fill="var(--accent)" aria-hidden="true"><path d="M12 21s-7.5-4.6-9.6-9.3C.9 8.3 3 4.5 6.6 4.5c2.1 0 3.9 1.2 5.4 3.2 1.5-2 3.3-3.2 5.4-3.2 3.6 0 5.7 3.8 4.2 7.2C19.5 16.4 12 21 12 21z" /></svg></span>
              <span class="grow stack" style="gap: 2px"><span :class="{ chosen: selected.has('liked') }">Liked Songs</span><span class="count">{{ likedTotal != null ? plural(likedTotal, 'song') : '' }}</span></span>
              <button type="button" class="add" :class="{ on: selected.has('liked') }" :aria-label="selected.has('liked') ? 'Remove Liked Songs' : 'Add Liked Songs'" @click="toggle({ type: 'liked', name: 'Liked Songs' })">
                <Icon :name="selected.has('liked') ? 'check' : 'plus'" :size="18" />
              </button>
            </div>
          </template>

          <template v-if="shownPlaylists.length">
            <span class="group">Playlists</span>
            <div v-for="p in shownPlaylists" :key="p.id" class="opt">
              <img v-if="imageOf(p)" :src="imageOf(p)" alt="" class="tile img" referrerpolicy="no-referrer" />
              <span v-else class="tile"><Icon name="note" :size="20" /></span>
              <span class="grow stack" style="gap: 2px"><span class="ellipsis" :class="{ chosen: selected.has(`playlist:${p.id}`) }">{{ p.name }}</span><span class="count">{{ trackCount(p) != null ? plural(trackCount(p), 'song') : 'Playlist' }}</span></span>
              <button type="button" class="add" :class="{ on: selected.has(`playlist:${p.id}`) }" :aria-label="`${selected.has(`playlist:${p.id}`) ? 'Remove' : 'Add'} ${p.name}`"
                      @click="toggle({ type: 'playlist', id: p.id, name: p.name })">
                <Icon :name="selected.has(`playlist:${p.id}`) ? 'check' : 'plus'" :size="18" />
              </button>
            </div>
          </template>

          <template v-if="shownUnions.length">
            <span class="group" style="padding-bottom: 2px">Unions</span>
            <span class="help" style="padding: 0 8px 8px">A union syncs after the unions it uses. Ones that would loop back can’t be added.</span>
            <div v-for="u in shownUnions" :key="u.id" class="opt" :class="{ blocked: unionBlocked(u) }">
              <Cover :color="u.color" :count="u.sources.length" :size="40" glyph="60%" />
              <span class="grow stack" style="gap: 2px"><span :class="{ chosen: selected.has(`union:${u.id}`) }">{{ u.name }}</span>
                <span class="count">{{ unionBlocked(u) ? `Already includes ${existing?.name}` : `Union${store.state?.unions?.[u.id]?.tracks != null ? ` · ${plural(store.state.unions[u.id].tracks, 'song')}` : ''}` }}</span></span>
              <button type="button" class="add" :class="{ on: selected.has(`union:${u.id}`) }" :disabled="unionBlocked(u)"
                      :aria-label="`${selected.has(`union:${u.id}`) ? 'Remove' : 'Add'} ${u.name}`" @click="toggle({ type: 'union', id: u.id, name: u.name })">
                <Icon :name="selected.has(`union:${u.id}`) ? 'check' : 'plus'" :size="18" />
              </button>
            </div>
          </template>
          <p v-if="!shownLiked && !shownPlaylists.length && !shownUnions.length" class="sub" style="padding: 8px">Nothing matches “{{ search }}”.</p>
          <p class="help" style="padding: 12px 8px 0">Only playlists you own or collaborate on can be used: that’s what Spotify lets apps read.</p>
        </div>
      </template>
    </section>
  </div>
</template>

<style scoped>
.cols { display: flex; flex-wrap: wrap; gap: 32px; align-items: flex-start; }
.form { flex: 1 1 420px; min-width: 0; }
.picker { flex: 1 1 380px; min-width: 0; background: var(--card); border-radius: var(--radius); padding: 20px 16px; display: flex; flex-direction: column; gap: 16px; }
.picked { display: flex; align-items: center; gap: 12px; padding: 8px; border-radius: 6px; background: var(--raised); }
.tile { width: 40px; height: 40px; flex: 0 0 40px; border-radius: 4px; background: var(--raised-2); display: grid; place-items: center; color: var(--muted); }
.tile.img { object-fit: cover; }
.choice { display: flex; align-items: flex-start; gap: 12px; padding: 14px 16px; border-radius: var(--radius); background: var(--raised); border: 1px solid transparent; cursor: pointer; }
.choice.on { border-color: var(--accent); }
.choice input { margin: 3px 0 0; width: 18px; height: 18px; accent-color: var(--accent); }
.choice strong { font-size: 15px; }
.desc { padding: 14px 16px; border-radius: var(--radius); background: var(--raised); font-size: 14px; line-height: 1.5; color: var(--muted); }
.search { display: flex; align-items: center; gap: 10px; height: 44px; padding: 0 14px; border-radius: 9999px; background: var(--raised-2); color: var(--muted); margin: 0 8px; }
.search input { flex: 1 1 auto; min-width: 0; height: 100%; border: 0; background: transparent; color: var(--text); font-size: 14px; outline: none; }
.group { font-size: 13px; font-weight: 700; color: var(--muted); padding: 16px 8px 8px; }
.group:first-child { padding-top: 4px; }
.opt { display: flex; align-items: center; gap: 12px; padding: 8px; border-radius: 6px; }
.opt:hover { background: var(--raised-2); }
.opt.blocked { opacity: .55; }
.opt .chosen { color: var(--accent); }
.count { font-size: 13px; color: var(--muted); }
.ellipsis { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.add { flex: 0 0 32px; width: 32px; height: 32px; border-radius: 9999px; border: 1px solid var(--outline); background: transparent; color: var(--text); display: grid; place-items: center; padding: 0; }
.add.on { background: var(--accent); border-color: var(--accent); color: #000; }
</style>
