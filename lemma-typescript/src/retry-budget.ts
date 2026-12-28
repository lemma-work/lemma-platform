import type { AuthManager } from "./auth.js";
import { RETRYABLE_STATUS, serverRetryAfterMs } from "./run-utils.js";

/** Twice as many repeats as may be on their way at once: enough for a page's
 *  worth of requests to get past the same blip. */
const FULL = 40;
/** What an answer gives back, against the one a repeat takes. */
const REFILL = 0.5;

/**
 * Whether a failed request is worth repeating, judged on how repeating goes.
 *
 * Repeating a request past a blip costs nothing. Repeating every request while
 * nothing is answered multiplies the load on a server by the number of tries,
 * at the moment it is least able to take it, and an app that retries as well
 * multiplies it again. So a repeat is paid for from one allowance, and given
 * back if it works; answers add to it, and below half of it a failure is
 * simply reported.
 */
export class RetryBudget {
  private left = FULL;

  /** An answer came, to a request already sent `repeats` times before. */
  saw(status: number, repeats: number): void {
    if (RETRYABLE_STATUS.has(status)) return;
    this.left = Math.min(FULL, this.left + (repeats > 0 ? 1 : REFILL));
  }

  /** Pays for a repeat; false when it is not to be sent. A rate limit that
   *  named its wait is taken at its word: the server chose when to be asked
   *  again. */
  take(status: number, retryAfter: string | null | undefined): boolean {
    const asked = status === 429 && serverRetryAfterMs(retryAfter) !== null;
    if (!asked && this.left <= FULL / 2) return false;
    this.left = Math.max(0, this.left - 1);
    return true;
  }
}

const budgets = new WeakMap<AuthManager, RetryBudget>();

/** The allowance of a session, which every client scoped from another shares. */
export function retryBudgetFor(auth: AuthManager): RetryBudget {
  let budget = budgets.get(auth);
  if (!budget) {
    budget = new RetryBudget();
    budgets.set(auth, budget);
  }
  return budget;
}
