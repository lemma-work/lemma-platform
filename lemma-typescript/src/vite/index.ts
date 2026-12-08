/**
 * `lemma-sdk/vite`: sign a Lemma app's `vite dev` page in as whoever the CLI
 * is logged in as.
 *
 * ```ts
 * // vite.config.ts
 * import { lemmaDevAuth } from 'lemma-sdk/vite'
 * export default defineConfig({ plugins: [react(), lemmaDevAuth()] })
 * ```
 *
 * The plugin resolves the CLI's access token and seeds it into the page
 * *before* the app bundle runs, so `npm run dev` is logged in in any browser
 * -- your own or an agent's. It also answers `GET /__lemma/dev-token` with a
 * fresh one, and marks the page so `LemmaClient` renews from it when the API
 * refuses a token: a tab left open past the token's lifetime keeps working.
 *
 * The token is never written to a file, and the plugin applies only to
 * `serve`, so nothing of it reaches `vite build` or a deployed bundle.
 *
 * Typed structurally rather than against `vite`'s own types, so this entry
 * needs no `vite` to compile and accepts any Vite whose plugin API has these
 * hooks (5 and later).
 */
import { execFile } from "node:child_process";
import type { IncomingMessage, ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";

import { DEV_TOKEN_PATH } from "../dev-token.js";

export { DEV_TOKEN_PATH };

/** The command that prints the CLI's current access token. */
export const DEFAULT_DEV_TOKEN_COMMAND = "lemma auth print-token";

const LOOPBACK = new Set(["localhost", "127.0.0.1", "[::1]", "::1"]);

// How long one CLI answer serves later requests. A page load and the client's
// renewal after a refused request arrive together; so do the refusals of every
// request in flight when a token expires. Short, so a renewal after expiry
// still reaches the CLI.
const DEV_TOKEN_REUSE_MS = 2_000;
const DEV_TOKEN_COMMAND_TIMEOUT_MS = 15_000;

export interface LemmaDevAuthOptions {
  /**
   * The command that prints a token. Defaults to `lemma auth print-token`; an
   * empty string turns the plugin off. It runs without a shell: words split on
   * whitespace, and "double" or 'single' quotes group one word; pipes,
   * redirects and `$VARS` are passed through as plain text.
   * A template passes `env.VITE_LEMMA_DEV_TOKEN_CMD` so a `.env` file can
   * override it.
   */
  command?: string;
  /** @internal Runs `command`; replaced in tests. */
  run?: (command: string) => Promise<string>;
}

type Middleware = (req: IncomingMessage, res: ServerResponse, next: () => void) => void | Promise<void>;

/** The part of Vite's dev server this plugin uses. */
export interface DevServerLike {
  middlewares: { use(path: string, handler: Middleware): unknown };
  httpServer?: { address(): AddressInfo | string | null } | null;
}

export interface HtmlTag {
  tag: "script";
  injectTo: "head-prepend";
  children: string;
}

/** A Vite plugin, as far as this one uses Vite's plugin API. */
export interface LemmaDevAuthPlugin {
  name: "lemma-dev-auth";
  apply: "serve";
  configureServer(server: DevServerLike): void;
  transformIndexHtml(): Promise<HtmlTag[] | undefined>;
}

export function lemmaDevAuth(options: LemmaDevAuthOptions = {}): LemmaDevAuthPlugin {
  const command = options.command ?? DEFAULT_DEV_TOKEN_COMMAND;
  const enabled = command.trim() !== "";
  const resolveDevToken = singleFlight(command, options.run ?? runCommand);
  return {
    name: "lemma-dev-auth",
    apply: "serve",
    configureServer(server) {
      if (!enabled) return;
      server.middlewares.use(DEV_TOKEN_PATH, async (req, res) => {
        const address = server.httpServer?.address();
        const port = typeof address === "object" && address ? address.port : undefined;
        if (req.method !== "GET" || !isOwnRequest(req, port)) {
          res.statusCode = 403;
          res.end();
          return;
        }
        const token = await resolveDevToken();
        res.setHeader("Cache-Control", "no-store");
        if (!token) {
          res.statusCode = 503;
          res.end();
          return;
        }
        res.setHeader("Content-Type", "text/plain; charset=utf-8");
        res.end(token);
      });
    },
    async transformIndexHtml() {
      if (!enabled) return undefined;
      const token = await resolveDevToken();
      // No token: leave the page unauthenticated so the app's normal auth
      // redirect still applies.
      if (!token) return undefined;
      return [
        {
          tag: "script",
          injectTo: "head-prepend",
          children:
            `window.__LEMMA_DEV_TOKEN_PATH__=${JSON.stringify(DEV_TOKEN_PATH)};` +
            `try{localStorage.setItem("lemma_token",${JSON.stringify(token)})}catch(e){}`,
        },
      ];
    },
  };
}

// The token, from at most one CLI call at a time: concurrent requests share the
// call in flight, and an answer is reused for DEV_TOKEN_REUSE_MS. Async, so the
// dev server keeps serving while the CLI runs.
function singleFlight(command: string, run: (command: string) => Promise<string>): () => Promise<string> {
  let pending: Promise<string> | null = null;
  let token = "";
  let resolvedAt = 0;
  return () => {
    if (pending) return pending;
    if (token && Date.now() - resolvedAt < DEV_TOKEN_REUSE_MS) {
      return Promise.resolve(token);
    }
    pending = run(command)
      .then(
        (out) => out.trim(),
        // Not logged in / CLI unavailable: no token.
        () => "",
      )
      .then((next) => {
        token = next;
        resolvedAt = Date.now();
        pending = null;
        return next;
      });
    return pending;
  };
}

// The command's words: whitespace splits them, and a quoted stretch is part of
// one word with its quotes removed. Nothing else is interpreted.
export function commandWords(command: string): string[] {
  const words: string[] = [];
  for (const match of command.matchAll(/"([^"]*)"|'([^']*)'|(\S+)/g)) {
    words.push(match[1] ?? match[2] ?? match[3]);
  }
  return words;
}

// Without a shell, so nothing in the configured command is ever expanded.
function runCommand(command: string): Promise<string> {
  const [file, ...args] = commandWords(command);
  return new Promise((resolve, reject) => {
    execFile(file, args, { encoding: "utf8", timeout: DEV_TOKEN_COMMAND_TIMEOUT_MS }, (error, stdout) =>
      error ? reject(error) : resolve(stdout),
    );
  });
}

// Only this dev server's own page may read the token. The Host must be a
// loopback name on the port this server listens on -- which refuses a DNS
// rebinding page, whose Host is its own domain -- and an Origin or
// Sec-Fetch-Site, when the browser sends one, must say same origin.
function isOwnRequest(req: IncomingMessage, port: number | undefined): boolean {
  const host = req.headers.host ?? "";
  const match = /^(\[[^\]]+\]|[^:]+)(?::(\d+))?$/.exec(host);
  if (!match || !LOOPBACK.has(match[1].toLowerCase())) return false;
  if (port !== undefined && Number(match[2]) !== port) return false;
  const origin = req.headers.origin;
  if (origin && origin !== `http://${host}` && origin !== `https://${host}`) return false;
  const site = req.headers["sec-fetch-site"];
  if (site && site !== "same-origin") return false;
  return true;
}
