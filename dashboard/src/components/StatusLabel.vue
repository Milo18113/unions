<script setup>
import Icon from './Icon.vue'
defineProps({ state: { type: String, required: true }, text: { type: String, default: '' } })
const DEFAULT = { synced: 'Synced', warning: 'Needs attention', error: 'Error', paused: 'Paused', pending: 'Waiting for first sync', syncing: 'Syncing…' }
</script>

<template>
  <span class="status" :class="{ warn: state === 'warning', err: state === 'error' }">
    <Icon v-if="state === 'warning'" name="alert" :size="14" />
    <Icon v-else-if="state === 'error'" name="error" :size="14" />
    <Icon v-else-if="state === 'paused'" name="pause" :size="14" />
    <Icon v-else-if="state === 'syncing'" name="sync" :size="14" class="spin" />
    <span v-else class="dot" :style="state === 'pending' ? { background: '#727272' } : null" />
    {{ text || DEFAULT[state] || state }}
  </span>
</template>
