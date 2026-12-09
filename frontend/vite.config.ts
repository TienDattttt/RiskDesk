import { fileURLToPath, URL } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'
import { pwaBuild } from './src/pwa/build.ts'
import { previewClientApi } from './src/pwa/preview-api.ts'

function vendorChunk(id: string): string | undefined {
  if (!id.includes('node_modules')) return undefined
  if (id.includes('/react-dom/') || id.includes('/react/') || id.includes('/scheduler/')) return 'vendor-react'
  if (id.includes('/recharts/') || id.includes('/d3-') || id.includes('/victory-vendor/')) return 'vendor-charts'
  if (id.includes('/@refinitiv-ui/') || id.includes('/lit/') || id.includes('/@lit/')) return 'vendor-refinitiv'
  if (id.includes('/@phosphor-icons/') || id.includes('/@base-ui/')) return 'vendor-ui'
  return undefined
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'FIN_DISTRESS_')
  const publicEnv = loadEnv(mode, process.cwd(), 'VITE_')
  const isolatedApi = previewClientApi(process.env.VERCEL_ENV,
    process.env.VITE_PWA_PREVIEW_API_URL || publicEnv.VITE_PWA_PREVIEW_API_URL,
    process.env.VITE_API_URL || publicEnv.VITE_API_URL, process.env.VITE_PREVIEW_API_PROXY)
  const target = env.FIN_DISTRESS_API_TARGET || 'http://127.0.0.1:8000'
  const proxy = Object.fromEntries(['/api', '/health', '/ready'].map(path => [path, { target, changeOrigin: true }]))

  return {
    plugins: [react(), tailwindcss(), pwaBuild()],
    define: isolatedApi !== undefined ? { 'import.meta.env.VITE_API_URL': JSON.stringify(isolatedApi) } : undefined,
    resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
    server: { host: '127.0.0.1', port: 5173, proxy },
    preview: { host: '127.0.0.1', proxy },
    build: {
      target: 'es2022',
      sourcemap: false,
      rollupOptions: {
        output: {
          manualChunks: vendorChunk,
        },
      },
    },
  }
})
