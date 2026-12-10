<script setup>
const model = defineModel({ type: Boolean })
defineProps({ label: { type: String, required: true }, disabled: Boolean })
</script>

<template>
  <button type="button" role="switch" :aria-checked="model" :aria-label="label" :disabled="disabled"
          class="switch" :class="{ on: model }" @click="model = !model">
    <span class="knob" />
  </button>
</template>

<style scoped>
.switch { flex: 0 0 44px; width: 44px; height: 24px; border: 0; border-radius: 9999px; padding: 3px; background: #535353; display: flex; align-items: center; transition: background .15s; }
.switch.on { background: var(--accent); }
.knob { width: 18px; height: 18px; border-radius: 9999px; background: #fff; transition: transform .15s; }
.switch.on .knob { transform: translateX(20px); }
</style>
