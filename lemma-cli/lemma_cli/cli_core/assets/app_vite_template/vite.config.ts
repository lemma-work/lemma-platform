import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import { lemmaDevAuth } from 'lemma-sdk/vite'

// Dev-only auth (`lemma-sdk/vite`): resolves the current Lemma access token from
// the CLI and seeds it into the page *before* the app bundle runs, so `npm run
// dev` is logged in in ANY browser (your own Chrome or the agent's browser) as
// whoever the CLI is logged in as. When a token expires under an open tab, the
// LemmaClient renews it from the dev server at `GET /__lemma/dev-token` on its
// own. The token is never written to a file, and the plugin only applies during
// `serve`, so it never runs in `vite build` and never ships in a deployed
// bundle. Override the resolver with VITE_LEMMA_DEV_TOKEN_CMD; set it empty to
// disable.

// Apps are served by the host at the root of their subdomain, so the base
// path is '/' in dev and resolved from VITE_LEMMA_APP_BASE_PATH in prod.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')

  // Optional same-origin dev proxy (opt in with `lemma apps init --proxy`). When
  // LEMMA_DEV_PROXY_TARGET is set, the SDK talks to a same-origin '/api' path and
  // Vite forwards it to the backend, so there is no cross-origin CORS in dev.
  // `ws` forwards WebSocket upgrades too: without it the datastore change stream
  // (`useLiveRecords`, `watchChanges`) never connects in dev.
  const proxyTarget = env.LEMMA_DEV_PROXY_TARGET
  const server = proxyTarget
    ? {
        proxy: {
          '/api': {
            target: proxyTarget,
            changeOrigin: true,
            secure: false,
            ws: true,
            rewrite: (path: string) => path.replace(/^\/api/, ''),
          },
        },
      }
    : undefined

  return {
    base: mode === 'production' ? env.VITE_LEMMA_APP_BASE_PATH || '/' : '/',
    plugins: [react(), lemmaDevAuth({ command: env.VITE_LEMMA_DEV_TOKEN_CMD })],
    server,
    resolve: {
      // Force a single copy of React (and friends). When the SDK is linked from a
      // local checkout (`lemma apps init --sdk-path` / a `file:` dependency), that
      // checkout ships its own node_modules/react; without dedupe, Vite bundles two
      // React instances and the SDK's hooks hit a null dispatcher ("Cannot read
      // properties of null (reading 'useState')") at runtime.
      dedupe: ['react', 'react-dom', '@tanstack/react-query'],
    },
  }
})
