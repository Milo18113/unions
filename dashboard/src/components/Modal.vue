<script setup>
import { nextTick, onMounted, ref } from 'vue'
defineProps({ title: { type: String, required: true } })
const emit = defineEmits(['close'])
const dialog = ref(null)
onMounted(() => nextTick(() => dialog.value?.querySelector('button, a, input')?.focus()))
</script>

<template>
  <div class="overlay" @click.self="emit('close')">
    <div ref="dialog" class="dialog" role="dialog" aria-modal="true" :aria-label="title" @keydown.esc="emit('close')">
      <h2 class="title">{{ title }}</h2>
      <slot />
    </div>
  </div>
</template>

<style scoped>
.overlay { position: fixed; inset: 0; background: rgba(0,0,0,.7); display: grid; place-items: center; padding: 16px; z-index: 40; }
.dialog { width: 100%; max-width: 520px; background: #282828; border-radius: var(--radius); padding: 32px; display: flex; flex-direction: column; gap: 12px; box-shadow: 0 16px 48px rgba(0,0,0,.6); }
.title { font-size: 24px; font-weight: 700; letter-spacing: -0.01em; }
</style>
