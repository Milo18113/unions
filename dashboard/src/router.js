import { createRouter, createWebHashHistory } from 'vue-router'
import Home from './views/Home.vue'
import UnionDetail from './views/UnionDetail.vue'
import EditUnion from './views/EditUnion.vue'
import Activity from './views/Activity.vue'
import Settings from './views/Settings.vue'
import Setup from './views/Setup.vue'
import { isConfigured } from './lib/store.js'

// Hash history: GitHub Pages has no SPA fallback, and Spotify's redirect URI stays the bare page URL.
export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', name: 'home', component: Home },
    { path: '/union/:id', name: 'union', component: UnionDetail, meta: { flush: true } },
    { path: '/union/:id/edit', name: 'edit', component: EditUnion },
    { path: '/new', name: 'new', component: EditUnion },
    { path: '/activity', name: 'activity', component: Activity },
    { path: '/settings', name: 'settings', component: Settings },
    { path: '/setup', name: 'setup', component: Setup, meta: { bare: true } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach((to) => {
  if (!isConfigured() && to.name !== 'setup') return { name: 'setup' }
  if (isConfigured() && to.name === 'setup') return { name: 'home' }
  return true
})

const TITLES = { home: 'Home', activity: 'Activity', settings: 'Settings', setup: 'Setup', new: 'New union', edit: 'Edit union', union: 'Union' }
router.afterEach((to) => { document.title = `${TITLES[to.name] || 'Unions'} · Unions for Spotify` })
