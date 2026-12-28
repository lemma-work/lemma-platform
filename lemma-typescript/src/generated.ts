import type { AuthManager } from "./auth.js";
import { NetworkError, apiErrorFromStatus, isSessionRejection } from "./http.js";
import { ApiError as GeneratedApiError } from "./openapi_client/core/ApiError.js";
import { CancelablePromise } from "./openapi_client/core/CancelablePromise.js";
import { OpenAPI } from "./openapi_client/core/OpenAPI.js";
import { request as sendAgain } from "./openapi_client/core/request.js";
import { retryBudgetFor, type RetryBudget } from "./retry-budget.js";
import { retryDelayForStatus, serverRetryAfterMs, sleep } from "./run-utils.js";
import {
  CLIENT_HEADER_NAME,
  clientHeaderValue,
  type KnownClient,
  shouldSendClientHeader,
} from "./version.js";

const DEFAULT_MAX_RETRIES = 2;
const DEFAULT_TIMEOUT_MS = 30_000;

function extractMessage(body: unknown, fallback: string): string {
  if (body && typeof body === "object" && typeof (body as Record<string, unknown>).message === "string") {
    return (body as Record<string, string>).message;
  }
  return fallback;
}

function extractCode(body: unknown): string | undefined {
  if (body && typeof body === "object" && typeof (body as Record<string, unknown>).code === "string") {
    return (body as Record<string, string>).code;
  }
  return undefined;
}

function extractDetails(body: unknown): unknown {
  if (body && typeof body === "object" && "details" in (body as Record<string, unknown>)) {
    return (body as Record<string, unknown>).details;
  }
  return undefined;
}

export class GeneratedClientAdapter {
  private readonly maxRetries: number;
  private readonly timeoutMs: number;
  private readonly clientHeader: string;
  private readonly budget: RetryBudget;

  constructor(
    private readonly apiUrl: string,
    private readonly auth: AuthManager,
    options: { maxRetries?: number; timeoutMs?: number; client?: KnownClient } = {},
  ) {
    this.maxRetries = options.maxRetries ?? DEFAULT_MAX_RETRIES;
    this.timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
    this.clientHeader = clientHeaderValue(options.client);
    this.budget = retryBudgetFor(auth);
  }

  private configure(): void {
    OpenAPI.BASE = this.apiUrl;
    OpenAPI.WITH_CREDENTIALS = true;
    OpenAPI.CREDENTIALS = this.auth.isTokenMode ? "omit" : "include";
    OpenAPI.TOKEN = this.auth.getBearerToken() ?? undefined;
    OpenAPI.HEADERS = async (options): Promise<Record<string, string>> => {
      if (shouldSendClientHeader(this.apiUrl, options.method)) {
        return { [CLIENT_HEADER_NAME]: this.clientHeader };
      }
      return {};
    };
  }

  async request<T>(operation: () => PromiseLike<T>): Promise<T> {
    await this.auth.ready();
    const { person } = this.auth;
    let renewed = false;
    let send = operation;
    const repeats = this.budget.forRequest();

    for (let attempt = 0; ; attempt++) {
      // Every client shares the generated client's settings, and another may
      // have written its own there while this request waited to be repeated.
      this.configure();
      const sent = send();
      try {
        const answer = await this.withTimeout(sent);
        repeats.saw(200);
        return answer;
      } catch (error) {
        if (error instanceof GeneratedApiError) {
          repeats.saw(error.status);
          // A repeat is of the request that was refused. Asking the operation
          // for it anew would send it to the pod the client looks at by then.
          // With settings of its own: part of them is read a moment later.
          if (sent instanceof CancelablePromise) send = () => sendAgain<T>({ ...OpenAPI }, error.request);
          if (isSessionRejection(error.status, extractCode(error.body))) {
            // As in `HttpClient.request`: a framed app asks its view once for
            // a fresh token, and the generated client reads it again.
            if (!renewed && (await this.auth.renewEmbeddedToken())) {
              renewed = true;
              continue;
            }
            this.auth.markUnauthenticated();
          }

          // Retry transient gateway/rate-limit statuses, and only for a method
          // that can be replayed — the error carries the request it came from.
          const retryAfter = error.headers?.get("retry-after");
          const retryDelay = retryDelayForStatus(
            error.status,
            error.request?.method,
            attempt,
            this.maxRetries,
            retryAfter,
          );
          if (retryDelay !== null && repeats.take(error.status, retryAfter)) {
            await sleep(retryDelay);
            // Not in the name of whoever is signed in after them.
            if (this.auth.person === person) continue;
          }

          const refused = apiErrorFromStatus(
            error.status,
            extractMessage(error.body, error.message),
            extractCode(error.body),
            extractDetails(error.body),
            error.body,
            serverRetryAfterMs(retryAfter) ?? undefined,
          );
          refused.requestId = error.headers?.get("x-request-id") ?? undefined;
          throw refused;
        }

        // Not an HTTP error (timeout/cancellation, programming error, raw
        // transport failure) — preserve it untouched.
        throw error;
      }
    }
  }

  /**
   * Enforce a per-attempt timeout on the generated client (which exposes no
   * timeout of its own). The generated operation returns a CancelablePromise;
   * on timeout we cancel it (aborting the underlying fetch) and surface a
   * NetworkError, matching HttpClient.fetchWithTimeout. Non-cancelable or
   * disabled-timeout cases fall through untouched.
   */
  private async withTimeout<T>(op: PromiseLike<T>): Promise<T> {
    if (this.timeoutMs <= 0 || !(op instanceof CancelablePromise)) {
      return op as Promise<T>;
    }
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      return await Promise.race([
        op as Promise<T>,
        new Promise<never>((_, reject) => {
          timer = setTimeout(() => {
            op.cancel();
            reject(new NetworkError(`Request timed out after ${this.timeoutMs}ms`));
          }, this.timeoutMs);
        }),
      ]);
    } finally {
      if (timer) {
        clearTimeout(timer);
      }
    }
  }
}
