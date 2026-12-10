import { createApp } from 'vue'
import App from './App.vue'
import { router } from './router.js'
import './styles.css'
import { completeLogin } from './lib/spotify.js'
import { handleLoginResult, isConfigured, loadAll, startAutoRefresh } from './lib/store.js'

async function boot() {
  let result = null
  try {
    result = await completeLogin()
  } catch (e) {
    result = { error: e?.message || String(e) }
  }
  // The first Spotify sign-in immediately chains into the second one (for the hourly job).
  if (result?.purpose === 'session' && result.next === 'automation' && !result.error) {
    await handleLoginResult(result)
    return
  }
  createApp(App).use(router).mount('#app')
  if (isConfigured()) {
    loadAll()
    startAutoRefresh()
  }
  if (result) handleLoginResult(result)
}

boot()
