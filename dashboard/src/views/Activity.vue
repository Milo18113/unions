<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import Icon from '../components/Icon.vue'
import Cover from '../components/Cover.vue'
import StatusLabel from '../components/StatusLabel.vue'
import { store } from '../lib/store.js'
import { changeSummary, clock, dayLabel, hasChanges, nextRun, plural } from '../lib/format.js'

const route = useRoute()
const filter = ref('all')
const unionFilter = ref(route.query.union || '')
const period = ref('7')
const open = reactive({})
watch(() => route.query.union, (v) => { unionFilter.value = v || '' })

const unions = computed(() => store.config?.unions || [])
const unionById = (id) => unions.value.find((u) => u.id === id)
const TRIGGER = { schedule: 'Scheduled run', manual: 'Manual run', config: 'Run after a change' }

const runs = computed(() => {
  const cutoff = Date.now() - Number(period.value) * 86_400_000
  return (store.state?.runs || [])
    .filter((run) => new Date(run.started_at).getTime() >= cutoff)
    .map((run) => {
      let results = run.results || []
      if (unionFilter.value) results = results.filter((r) => r.union === unionFilter.value)
      const shown = results.filter((r) => hasChanges(r) || r.state !== 'synced')
      return { ...run, results, shown, quiet: results.length - shown.length }
    })
    .filter((run) => {
      if (unionFilter.value && !run.results.length) return false
      if (filter.value === 'changes') return run.results.some(hasChanges)
      if (filter.value === 'attention') return run.state !== 'ok' || run.results.some((r) => r.state !== 'synced' && r.state !== 'paused')
      return true
    })
})

const songs = (r) => [
  ...(r.added_tracks || []).map((t) => ({ ...t, change: 'Added' })),
  ...(r.removed_tracks || []).map((t) => ({ ...t, change: 'Removed' })),
]
</script>

<template>
  <div class="stack" style="gap: 4px">
    <h1 class="h1">Activity</h1>
    <p class="sub">Unions runs every hour on GitHub Actions · next run at {{ clock(nextRun().toISOString()) }}</p>
  </div>

  <div class="row wrap" style="gap: 8px">
    <button v-for="f in [['all', 'All runs'], ['changes', 'With changes'], ['attention', 'Needs attention']]" :key="f[0]"
            class="chip" :class="{ on: filter === f[0] }" @click="filter = f[0]">{{ f[1] }}</button>
    <span style="flex: 1 1 auto" />
    <select v-model="unionFilter" class="sel" aria-label="Union">
      <option value="">All unions</option>
      <option v-for="u in unions" :key="u.id" :value="u.id">{{ u.name }}</option>
    </select>
    <select v-model="period" class="sel" aria-label="Period">
      <option value="1">Last 24 hours</option>
      <option value="7">Last 7 days</option>
      <option value="30">Last 30 days</option>
    </select>
  </div>

  <div v-if="!store.loaded" class="skeleton" />
  <div v-else-if="!runs.length" class="empty">
    <p>No runs match these filters yet.</p>
  </div>

  <section v-for="run in runs" :key="run.id" class="box">
    <div class="row wrap between" style="padding: 0 8px">
      <div class="stack" style="gap: 2px">
        <h2 style="font-size: 18px; font-weight: 700">{{ dayLabel(run.started_at) }} · {{ clock(run.started_at) }}</h2>
        <span class="help" style="line-height: 1.3">
          {{ TRIGGER[run.trigger] || 'Run' }}<template v-if="run.results.length"> · {{ plural(run.results.length, 'union') }}</template><template v-if="run.duration_s != null"> · {{ run.duration_s }} s</template>
          <template v-if="!run.shown.length && run.state === 'ok'"> · no changes</template>
        </span>
      </div>
      <div class="row">
        <StatusLabel v-if="run.state === 'failed' && run.error" state="error" text="Failed" style="font-size: 14px" />
        <StatusLabel v-else-if="!run.shown.length" state="synced" text="All synced" style="font-size: 14px; color: var(--text)" />
        <a v-if="run.url" :href="run.url" target="_blank" rel="noopener" class="pill sm">View log <Icon name="external" :size="14" /></a>
      </div>
    </div>

    <p v-if="run.error" class="error-text" style="padding: 0 8px">{{ run.error }}</p>

    <div v-if="run.shown.length" class="table-wrap">
      <table class="t tight">
        <thead><tr><th scope="col" style="width: 34%">Union</th><th scope="col" style="width: 46%">Changes</th><th scope="col" style="width: 20%">Status</th></tr></thead>
        <tbody>
          <template v-for="r in run.shown" :key="r.union">
            <tr>
              <td>
                <router-link :to="`/union/${r.union}`" class="union-cell">
                  <Cover :color="unionById(r.union)?.color || '#2a2a2a'" :size="40" glyph="0" />{{ r.name }}
                </router-link>
              </td>
              <td>
                {{ changeSummary(r) }}
                <template v-if="songs(r).length">
                  · <button class="link" :aria-expanded="Boolean(open[run.id + r.union])" @click="open[run.id + r.union] = !open[run.id + r.union]">
                    {{ open[run.id + r.union] ? 'Hide songs' : 'Show songs' }}
                  </button>
                </template>
              </td>
              <td><StatusLabel :state="r.state" :text="r.state === 'warning' ? 'Source missing' : ''" style="font-size: 14px" /></td>
            </tr>
            <tr v-if="open[run.id + r.union]">
              <td colspan="3" style="padding: 4px 8px 12px 60px">
                <ul class="songs">
                  <li v-for="(t, i) in songs(r)" :key="i">
                    <span :class="t.change === 'Added' ? 'plus' : 'minus'">{{ t.change === 'Added' ? '+' : '−' }}</span>
                    <span style="color: var(--text)">{{ t.name || 'Unknown song' }}</span><span v-if="t.artists"> · {{ t.artists }}</span>
                  </li>
                </ul>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
    <span v-if="run.shown.length && run.quiet" class="help" style="padding: 0 8px">{{ plural(run.quiet, 'union') }} with no changes</span>
  </section>
</template>

<style scoped>
.songs { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; font-size: 13px; }
.plus { color: var(--accent); font-weight: 700; margin-right: 8px; }
.minus { color: var(--muted); font-weight: 700; margin-right: 8px; }
</style>
