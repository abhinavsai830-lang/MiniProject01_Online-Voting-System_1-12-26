import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig, loadEnv } from 'vite'

const frontendDirectory = dirname(fileURLToPath(import.meta.url))
const workspaceRoot = resolve(frontendDirectory, '..')

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, workspaceRoot, 'VITE_')
  const apiBaseUrl = env.VITE_API_BASE_URL?.trim()

  if (mode === 'production' && env.VITE_DEPLOYMENT_TARGET !== 'local-compose') {
    let parsedApiUrl: URL
    try {
      parsedApiUrl = new URL(apiBaseUrl ?? '')
    } catch {
      throw new Error('Production builds require an absolute HTTPS VITE_API_BASE_URL.')
    }

    if (
      parsedApiUrl.protocol !== 'https:' ||
      !parsedApiUrl.hostname ||
      parsedApiUrl.username ||
      parsedApiUrl.password ||
      ['localhost', '127.0.0.1', '[::1]'].includes(parsedApiUrl.hostname) ||
      parsedApiUrl.hostname.endsWith('.localhost')
    ) {
      throw new Error('Production builds require a public HTTPS VITE_API_BASE_URL.')
    }
  }

  return {
    envDir: '..',
    plugins: [react(), tailwindcss()],
    build: {
      rolldownOptions: {
        output: {
          codeSplitting: {
            groups: [
              {
                name: 'supabase',
                test: /node_modules[\\/]@supabase[\\/]/,
                priority: 2,
              },
              {
                name: 'vendor',
                test: /node_modules[\\/]/,
                minSize: 20 * 1024,
              },
            ],
          },
        },
      },
    },
  }
})
