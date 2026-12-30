import type { FunctionRunStatus, WorkflowRunStatus } from "./openapi_client/index.js";
import { reconnectDelay } from "./reachability.js";

export type AnyRunStatus = FunctionRunStatus | WorkflowRunStatus | (string & {});

interface BackoffOptions {
  baseMs?: number;
  maxMs?: number;
  factor?: number;
}

const FUNCTION_TERMINAL = new Set<string>(["COMPLETED", "FAILED", "CANCELLED"]);
const WORKFLOW_TERMINAL = new Set<string>(["COMPLETED", "FAILED", "CANCELLED"]);

export function normalizeRunStatus(status: unknown): string | undefined {
  if (typeof status !== "string") {
    return undefined;
  }

  const normalized = status.trim().toUpperCase();
  return normalized.length > 0 ? normalized : undefined;
}

export function isTerminalFunctionStatus(status: unknown): boolean {
  const normalized = normalizeRunStatus(status);
  return !!normalized && FUNCTION_TERMINAL.has(normalized);
}

export function isTerminalWorkflowStatus(status: unknown, options: { treatWaitingAsTerminal?: boolean } = {}): boolean {
  const normalized = normalizeRunStatus(status);
  if (!normalized) return false;

  if (normalized === "WAITING") {
    return options.treatWaitingAsTerminal === true;
  }

  return WORKFLOW_TERMINAL.has(normalized);
}

export async function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  if (!Number.isFinite(ms) || ms <= 0) {
    return;
  }

  await new Promise<void>((resolve, reject) => {
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);

    const onAbort = () => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
      reject(new DOMException("Operation aborted", "AbortError"));
    };

    if (signal?.aborted) {
      clearTimeout(timer);
      reject(new DOMException("Operation aborted", "AbortError"));
      return;
    }

    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

export function nextBackoffDelay(attempt: number, options: BackoffOptions = {}): number {
  const baseMs = options.baseMs ?? 500;
  const maxMs = options.maxMs ?? 6000;
  const factor = options.factor ?? 2;

  const safeAttempt = Math.max(0, Math.floor(attempt));
  const delay = Math.round(baseMs * Math.pow(factor, safeAttempt));

  return Math.min(Math.max(baseMs, delay), maxMs);
}

/** First look at a function run that is still going. Short, because a small
 *  JOB finishes in about a second and a fixed two-second wait made every one of
 *  them look two seconds slow. */
export const FUNCTION_RUN_FIRST_POLL_MS = 250;

/**
 * How long to wait before the `attempt`-th look (0-based) at an unfinished
 * function run: from {@link FUNCTION_RUN_FIRST_POLL_MS}, doubling, never past
 * `maxMs` -- so a quick run is seen almost as soon as it ends and a long one is
 * still asked about only every `maxMs`.
 */
export function functionRunPollDelay(attempt: number, maxMs: number): number {
  const cap = Number.isFinite(maxMs) && maxMs > 0 ? maxMs : FUNCTION_RUN_FIRST_POLL_MS;
  return nextBackoffDelay(attempt, {
    baseMs: Math.min(FUNCTION_RUN_FIRST_POLL_MS, cap),
    maxMs: cap,
  });
}

/**
 * Statuses worth retrying with backoff. Deliberately conservative: 429 is an
 * explicit "back off", and 502/503/504 are gateway errors where the request may
 * never have reached the handler. 500 is excluded (it may indicate a partial
 * side effect).
 */
export const RETRYABLE_STATUS: ReadonlySet<number> = new Set([429, 502, 503, 504]);

/**
 * Statuses safe to retry whatever the request was. The rate limiter refuses a
 * 429 before the handler runs, so a replay cannot repeat a side effect. A
 * gateway error carries no such promise — a 504 usually means the handler is
 * still running — so those are retried only for a method that can be replayed.
 */
export const ALWAYS_RETRYABLE_STATUS: ReadonlySet<number> = new Set([429]);

/**
 * Methods a gateway error may be replayed for. GET/HEAD/OPTIONS only: PUT and
 * DELETE are idempotent by HTTP semantics, but replaying one that in fact
 * succeeded turns a success into a 404 or a lost update, which reads as a worse
 * failure than the gateway error it replaced.
 */
export const REPLAYABLE_METHODS: ReadonlySet<string> = new Set([
  "GET",
  "HEAD",
  "OPTIONS",
]);

/**
 * Whether a failed request may be sent again.
 *
 * Retrying a write the server is still processing is how one `records.create`
 * becomes two rows and one `conversations.send` becomes two agent runs, so a
 * gateway error is replayed only for a method that carries no side effect. An
 * unknown method is assumed to write.
 */
export function isRetryableRequest(
  status: number,
  method: string | undefined,
): boolean {
  if (!RETRYABLE_STATUS.has(status)) {
    return false;
  }
  if (ALWAYS_RETRYABLE_STATUS.has(status)) {
    return true;
  }
  return method !== undefined && REPLAYABLE_METHODS.has(method.toUpperCase());
}

/** Parse a server `Retry-After` header (delta-seconds or HTTP-date) into ms,
 *  capped at 30s. Returns null when the header is absent or unparseable. */
export function serverRetryAfterMs(retryAfter: string | null | undefined): number | null {
  if (!retryAfter) {
    return null;
  }
  const seconds = Number(retryAfter);
  if (Number.isFinite(seconds) && seconds >= 0) {
    return Math.min(seconds * 1000, 30_000);
  }
  const dateMs = Date.parse(retryAfter);
  if (!Number.isNaN(dateMs)) {
    return Math.max(0, Math.min(dateMs - Date.now(), 30_000));
  }
  return null;
}

/** Resolve a backoff delay, honoring a server `Retry-After` header when present. */
export function retryAfterMs(retryAfter: string | null | undefined, attempt: number): number {
  return serverRetryAfterMs(retryAfter) ?? nextBackoffDelay(attempt);
}

/** Equal jitter: keep half the delay fixed and randomize the other half, so the
 *  result lands in `[delay/2, delay]`. Spreads correlated retries (thundering
 *  herd) without ever waiting longer than the computed backoff. */
export function applyJitter(delayMs: number, random: () => number = Math.random): number {
  if (!Number.isFinite(delayMs) || delayMs <= 0) {
    return 0;
  }
  const half = delayMs / 2;
  return Math.round(half + random() * half);
}

/** How long to leave something the server could not be asked about, the
 *  `failures`-th time running (0-based): longer each time, and never less than
 *  the server asked for. */
export function unansweredWait(error: unknown, failures: number): number {
  const asked = (error as { retryAfterMs?: unknown } | null | undefined)?.retryAfterMs;
  return Math.max(applyJitter(reconnectDelay(failures)), typeof asked === "number" ? asked : 0);
}

/**
 * Single source of truth for the retry decision shared by the hand-written
 * `HttpClient` and the generated-client adapter. Returns the number of ms to
 * wait before retrying, or `null` when the request must not be replayed or
 * retries are exhausted. A server-advised `Retry-After` is honored verbatim (no
 * jitter); the computed exponential backoff gets equal jitter.
 */
export function retryDelayForStatus(
  status: number,
  method: string | undefined,
  attempt: number,
  maxRetries: number,
  retryAfterHeader: string | null | undefined,
  random: () => number = Math.random,
): number | null {
  if (!isRetryableRequest(status, method) || attempt >= maxRetries) {
    return null;
  }
  const serverMs = serverRetryAfterMs(retryAfterHeader);
  if (serverMs !== null) {
    return serverMs;
  }
  return applyJitter(nextBackoffDelay(attempt), random);
}
