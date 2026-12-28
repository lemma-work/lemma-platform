import type { AuthManager } from "./auth.js";
import { RETRYABLE_STATUS, serverRetryAfterMs } from "./run-utils.js";

const FULL = 10;
/** What an answer gives back, against the one a failure takes. */
const REFILL = 0.5;

/**
 * Whether a failed request is worth repeating, judged on how the others went.
 *
 * Repeating one request past a blip costs nothing. Repeating every request
 * while nothing is answered multiplies the load on a server by the number of
 * tries, at the moment it is least able to take it, and an app that retries as
 * well multiplies it again. So failures spend from one allowance, answers put
 * back into it, and below half of it a failure is simply reported.
 */
export class RetryBudget {
  private left = FULL;

  /** A response came; `status` says whether it counts for or against. */
  saw(status: number): void {
    this.left = RETRYABLE_STATUS.has(status)
      ? Math.max(0, this.left - 1)
      : Math.min(FULL, this.left + REFILL);
  }

  /** A rate limit that named its wait is taken at its word: the server chose
   *  when to be asked again. */
  allows(status: number, retryAfter: string | null | undefined): boolean {
    if (status === 429 && serverRetryAfterMs(retryAfter) !== null) return true;
    return this.left > FULL / 2;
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
