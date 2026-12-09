import { LemmaClient } from 'lemma-sdk'

// Shared Lemma client for this app. Config (podId / apiUrl / authUrl) is injected
// by the Lemma host as `window.__LEMMA_CONFIG__` when the app is served, so the
// SAME build runs on any pod/server — nothing pod-specific is baked in. During
// `vite dev` the host isn't in the loop, so the SDK falls back to the
// VITE_LEMMA_* values in .env.local (written by `lemma apps init`).
//
// In dev, the token comes from the CLI through the dev server (`lemmaDevAuth`
// in vite.config.ts). It expires like any other, so when the server refuses it
// -- a request, or the live changes socket closing with 4401 -- the client asks
// the dev server for a fresh one rather than failing until the page is
// reloaded. Never in a build: a deployed app is signed in by the Lemma host.
export const lemmaClient = new LemmaClient()
