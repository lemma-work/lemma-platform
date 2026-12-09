import type { TokenSource } from "./config.js";

/**
 * Where an app's Vite dev server answers with a fresh CLI token
 * (`lemmaDevAuth` from `lemma-sdk/vite`). Served only by `vite dev`.
 */
export const DEV_TOKEN_PATH = "/__lemma/dev-token";

const STORAGE_KEY = "lemma_token";

declare global {
  interface Window {
    /**
     * Set by `lemmaDevAuth` in the page it serves under `vite dev`: the path
     * that renews the CLI token. Never set by a build or by the Lemma host, so
     * a deployed app never asks for one.
     */
    __LEMMA_DEV_TOKEN_PATH__?: string;
  }
}

export interface DevTokenSourceOptions {
  /** The token to start from. Defaults to the one the dev server seeded. */
  initialToken?: string;
}

/**
 * A token source that renews from an app's dev server.
 *
 * The token the dev server seeded expires like any other. When the API refuses
 * it -- a request, or the live changes socket closing with 4401 -- the client
 * asks `path` for a fresh one rather than failing until the page is reloaded.
 * `LemmaClient` picks this up on its own under `vite dev` with `lemmaDevAuth`;
 * pass it as `tokenSource` only to point at a different path.
 */
export function devTokenSource(path: string = DEV_TOKEN_PATH, options: DevTokenSourceOptions = {}): TokenSource {
  let token = options.initialToken ?? readStoredToken();
  return {
    async current() {
      return token;
    },
    async renew() {
      const response = await fetch(path, { cache: "no-store", credentials: "same-origin" });
      if (!response.ok) {
        throw new Error(
          `The dev server could not get a token (${response.status}); run \`lemma auth login\`.`,
        );
      }
      token = (await response.text()).trim();
      try {
        localStorage.setItem(STORAGE_KEY, token);
      } catch {
        // Kept in memory for this page either way.
      }
      return token;
    },
  };
}

/**
 * The dev server's token source, when this page was served by `lemmaDevAuth`;
 * null anywhere else -- a build, the Lemma host, Node.
 */
export function detectDevTokenSource(initialToken: string): TokenSource | null {
  if (typeof window === "undefined") return null;
  const path = window.__LEMMA_DEV_TOKEN_PATH__;
  // Same-origin paths only: "//host" is another origin.
  if (typeof path !== "string" || !path.startsWith("/") || path.startsWith("//")) return null;
  return devTokenSource(path, { initialToken });
}

function readStoredToken(): string {
  try {
    return localStorage.getItem(STORAGE_KEY) ?? "";
  } catch {
    // Storage blocked: renew() still works, it just starts from nothing.
    return "";
  }
}
