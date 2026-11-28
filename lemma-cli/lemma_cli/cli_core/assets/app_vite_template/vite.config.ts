import { defineConfig, loadEnv, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import { execSync } from 'node:child_process'
import type { IncomingMessage } from 'node:http'

// Dev-only auth: resolve the current Lemma access token from the CLI and seed it
// into localStorage *before* the app bundle runs, so `npm run dev` is logged in
// in ANY browser (your own Chrome or the agent's browser) as whoever the CLI is
// logged in as. The token is resolved live on every page load, and again at
// `GET /__lemma/dev-token` when the app's client finds it refused (see
// src/lemma-client.ts), so a tab left open past the token's lifetime renews
// instead of failing. It is never written to a file, and -- because the plugin
// only applies during `serve` -- never runs in `vite build`, so it never ships
// in a deployed bundle. Override the resolver with VITE_LEMMA_DEV_TOKEN_CMD; set
// it empty to disable.
const DEV_TOKEN_PATH = '/__lemma/dev-token'
const LOOPBACK = new Set(['localhost', '127.0.0.1', '[::1]', '::1'])

function resolveDevToken(command: string): string {
  try {
    return execSync(command, {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'ignore'],
    }).trim()
  } catch {
    // Not logged in / CLI unavailable: no token.
    return ''
  }
}

// Only this dev server's own page may read the token. The Host must be a
// loopback name on the port this server listens on -- which refuses a DNS
// rebinding page, whose Host is its own domain -- and an Origin or
// Sec-Fetch-Site, when the browser sends one, must say same origin.
function isOwnRequest(req: IncomingMessage, port: number | undefined): boolean {
  const host = req.headers.host ?? ''
  const match = /^(\[[^\]]+\]|[^:]+)(?::(\d+))?$/.exec(host)
  if (!match || !LOOPBACK.has(match[1].toLowerCase())) return false
  if (port !== undefined && Number(match[2]) !== port) return false
  const origin = req.headers.origin
  if (origin && origin !== `http://${host}` && origin !== `https://${host}`) return false
  const site = req.headers['sec-fetch-site']
  if (site && site !== 'same-origin') return false
  return true
}

function lemmaDevAuth(env: Record<string, string>): Plugin {
  const command = env.VITE_LEMMA_DEV_TOKEN_CMD ?? 'lemma auth print-token'
  return {
    name: 'lemma-dev-auth',
    apply: 'serve',
    configureServer(server) {
      if (!command.trim()) return
      server.middlewares.use(DEV_TOKEN_PATH, (req, res) => {
        const address = server.httpServer?.address()
        const port = typeof address === 'object' && address ? address.port : undefined
        if (req.method !== 'GET' || !isOwnRequest(req, port)) {
          res.statusCode = 403
          res.end()
          return
        }
        const token = resolveDevToken(command)
        res.setHeader('Cache-Control', 'no-store')
        if (!token) {
          res.statusCode = 503
          res.end()
          return
        }
        res.setHeader('Content-Type', 'text/plain; charset=utf-8')
        res.end(token)
      })
    },
    transformIndexHtml() {
      if (!command.trim()) return
      const token = resolveDevToken(command)
      // No token: leave the page unauthenticated so the app's normal auth
      // redirect still applies.
      if (!token) return
      return [
        {
          tag: 'script',
          injectTo: 'head-prepend',
          children: `try{localStorage.setItem("lemma_token",${JSON.stringify(
            token,
          )})}catch(e){}`,
        },
      ]
    },
  }
}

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
    plugins: [react(), lemmaDevAuth(env)],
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
