import { LemmaClient, type TokenSource } from 'lemma-sdk'

// Shared Lemma client for this app. Config (podId / apiUrl / authUrl) is injected
// by the Lemma host as `window.__LEMMA_CONFIG__` when the app is served, so the
// SAME build runs on any pod/server — nothing pod-specific is baked in. During
// `vite dev` the host isn't in the loop, so the SDK falls back to the
// VITE_LEMMA_* values in .env.local (written by `lemma apps init`).
//
// In dev, the token comes from the CLI through the dev server (vite.config.ts).
// It expires like any other, so when the server refuses it -- a request, or the
// live changes socket closing with 4401 -- the client asks the dev server for a
// fresh one rather than failing until the page is reloaded. Never in a build:
// a deployed app is signed in by the Lemma host, not by this.
function devTokenSource(): TokenSource | undefined {
  if (!import.meta.env.DEV) return undefined
  let token = ''
  try {
    token = localStorage.getItem('lemma_token') ?? ''
  } catch {
    // Storage blocked: renew() still works, it just starts from nothing.
  }
  return {
    async current() {
      return token
    },
    async renew() {
      const response = await fetch('/__lemma/dev-token', { cache: 'no-store' })
      if (!response.ok) {
        throw new Error(
          `The dev server could not get a token (${response.status}); run \`lemma auth login\`.`,
        )
      }
      token = (await response.text()).trim()
      try {
        localStorage.setItem('lemma_token', token)
      } catch {
        // Kept in memory for this page either way.
      }
      return token
    },
  }
}

export const lemmaClient = new LemmaClient({ tokenSource: devTokenSource() })
