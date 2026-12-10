<script setup>
import { computed } from 'vue'
const props = defineProps({
  color: { type: String, default: '#2a2a2a' },
  count: { type: Number, default: 2 },
  size: { type: [Number, String], default: 48 },
  radius: { type: Number, default: 4 },
  glyph: { type: String, default: '58%' },
})
const style = computed(() => ({
  width: typeof props.size === 'number' ? `${props.size}px` : props.size,
  height: typeof props.size === 'number' ? `${props.size}px` : undefined,
  aspectRatio: '1 / 1',
  borderRadius: `${props.radius}px`,
  background: props.color,
  flex: typeof props.size === 'number' ? `0 0 ${props.size}px` : undefined,
}))
</script>

<template>
  <span class="cover" :style="style">
    <svg :width="glyph" viewBox="0 0 48 48" fill="none" stroke="#fff" stroke-width="3" aria-hidden="true">
      <template v-if="count >= 3">
        <circle cx="18" cy="19" r="10" /><circle cx="30" cy="19" r="10" /><circle cx="24" cy="30" r="10" />
      </template>
      <template v-else>
        <circle cx="18" cy="24" r="11" /><circle cx="30" cy="24" r="11" />
      </template>
    </svg>
  </span>
</template>

<style scoped>
.cover { display: grid; place-items: center; }
</style>
