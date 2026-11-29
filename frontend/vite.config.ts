import { fileURLToPath, URL } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'FIN_DISTRESS_')
  const target = env.FIN_DISTRESS_API_TARGET || 'http://127.0.0.1:8000'
  const proxy = Object.fromEntries(['/api', '/health', '/ready'].map(path => [path, { target, changeOrigin: true }]))

  return {
    plugins: [react(), tailwindcss()],
    resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
    server: { host: '127.0.0.1', port: 5173, proxy },
    preview: { host: '127.0.0.1', proxy },
  }
})
