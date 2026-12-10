<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import Icon from './Icon.vue'
import Cover from './Cover.vue'
import { store } from '../lib/store.js'
import { missingSources, unionStatus } from '../lib/unions.js'
import { plural } from '../lib/format.js'

const route = useRoute()
const unions = computed(() => store.config?.unions || [])

function subtitle(u) {
  const st = unionStatus(u, store.state, store.config?.settings)
  const missing = missingSources(store.state, u.id).length
  if (st === 'paused') return { text: 'Paused', cls: '' }
  if (st === 'error') return { text: 'Error · open to fix', cls: 'err' }
  if (missing) return { text: `${plural(missing, 'source')} missing`, cls: 'warn' }
  const allUnions = (u.sources || []).length && u.sources.every((s) => s.type === 'union')
  return { text: allUnions ? 'Union of unions' : `Union · ${plural((u.sources || []).length, 'source')}`, cls: '' }
}
const isActive = (name) => route.name === name
</script>

<template>
  <aside class="side">
    <div class="panel top">
      <router-link to="/" class="brand">
        <svg width="32" height="32" viewBox="0 0 48 48" fill="none" stroke="var(--accent)" stroke-width="4" aria-hidden="true"><circle cx="18" cy="24" r="12" /><circle cx="30" cy="24" r="12" /></svg>
        <span>Unions</span>
      </router-link>
      <nav class="nav" aria-label="Main">
        <router-link to="/" :class="{ on: isActive('home') }"><Icon name="home" />Home</router-link>
        <router-link to="/activity" :class="{ on: isActive('activity') }"><Icon name="activity" />Activity</router-link>
        <router-link to="/settings" :class="{ on: isActive('settings') }"><Icon name="settings" />Settings</router-link>
      </nav>
    </div>

    <div class="panel lib">
      <div class="lib-head">
        <span class="row" style="gap: 12px"><Icon name="union" />Your unions</span>
        <router-link to="/new" class="round" aria-label="New union"><Icon name="plus" :size="18" /></router-link>
      </div>
      <router-link v-for="u in unions" :key="u.id" :to="`/union/${u.id}`" class="item"
                   :class="{ current: route.params.id === u.id }">
        <Cover :color="u.color" :count="(u.sources || []).length" :size="48" />
        <span class="grow stack" style="gap: 2px">
          <span class="name">{{ u.name }}</span>
          <span class="meta" :class="subtitle(u).cls">{{ subtitle(u).text }}</span>
        </span>
        <Icon v-if="subtitle(u).cls === 'warn'" name="alert" :size="16" class="warn" />
        <Icon v-else-if="subtitle(u).cls === 'err'" name="error" :size="16" class="err" />
      </router-link>
      <p v-if="store.loaded && !unions.length" class="help" style="padding: 8px 12px">No unions yet.</p>

      <div class="foot">
        <span class="row" style="gap: 8px"><Icon name="branch" :size="16" />{{ store.repo }}</span>
        <span class="row" style="gap: 8px"><Icon name="bell" :size="16" />Phone alerts {{ store.alertsOn ? 'on' : 'off' }}</span>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.side { flex: 1 1 280px; min-width: 0; display: flex; flex-direction: column; gap: 8px; }
.top { padding: 20px 12px 12px; display: flex; flex-direction: column; gap: 8px; }
.brand { display: flex; align-items: center; gap: 10px; padding: 0 12px 12px; color: var(--text); font-size: 22px; font-weight: 800; letter-spacing: -0.02em; }
.nav { display: flex; flex-direction: column; }
.nav a { display: flex; align-items: center; gap: 16px; min-height: 44px; padding: 0 12px; font-size: 16px; font-weight: 700; }
.nav a.on { color: var(--text); }
.lib { flex: 1 1 auto; padding: 12px 8px; display: flex; flex-direction: column; gap: 4px; }
.lib-head { display: flex; align-items: center; justify-content: space-between; padding: 4px 8px 12px 12px; color: var(--muted); font-size: 16px; font-weight: 700; }
.item { display: flex; align-items: center; gap: 12px; padding: 8px; border-radius: 6px; }
.item:hover { background: var(--raised); }
.item.current { background: var(--raised-2); }
.item.current .name { color: var(--accent); }
.name { color: var(--text); font-size: 16px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.meta { font-size: 14px; color: var(--muted); }
.foot { margin-top: auto; border-top: 1px solid #282828; padding: 16px 12px 4px; display: flex; flex-direction: column; gap: 10px; font-size: 13px; color: var(--dim); word-break: break-all; }
@media (max-width: 860px) { .lib .item, .foot { display: none; } .lib { flex: 0 0 auto; } }
</style>
