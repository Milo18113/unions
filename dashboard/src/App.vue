<script setup>
import { useRoute } from 'vue-router'
import Sidebar from './components/Sidebar.vue'
import Icon from './components/Icon.vue'
import { loadAll, store } from './lib/store.js'

const route = useRoute()
</script>

<template>
  <router-view v-if="route.meta.bare" />
  <div v-else class="shell">
    <Sidebar />
    <main class="panel main" :class="{ flush: route.meta.flush && store.loaded }">
      <router-view v-if="store.loaded" :key="route.fullPath" />
      <div v-else-if="store.error" class="banner">
        <Icon name="error" class="err" />
        <div class="text"><strong>Couldn’t load your unions</strong><span>{{ store.error }}</span></div>
        <button class="pill sm" :disabled="store.loading" @click="loadAll">Try again</button>
        <router-link to="/settings" class="pill sm quiet">Settings</router-link>
      </div>
      <div v-else class="skeleton" style="min-height: 320px" aria-label="Loading" />
    </main>
  </div>
  <div v-if="store.toast" :key="store.toast.id" class="toast" :class="store.toast.kind" role="status">{{ store.toast.message }}</div>
</template>
