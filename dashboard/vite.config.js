import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// VITE_BASE is set by the Pages workflow to "/<repo-name>/".
export default defineConfig({
  base: process.env.VITE_BASE || '/',
  plugins: [vue()],
  server: { port: 5173, strictPort: true },
})
