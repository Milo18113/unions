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
  // A dashboard sign-in is stored before the app renders (views check for it on mount);
  // during setup it chains straight into the second sign-in, for the hourly job.
  if (result?.purpose === 'session' && !result.error) {
    if ((await handleLoginResult(result)) === 'redirecting') return
    result = null
  }
  createApp(App).use(router).mount('#app')
  if (isConfigured()) {
    loadAll()
    startAutoRefresh()
  }
  if (result) handleLoginResult(result)
}

boot()
