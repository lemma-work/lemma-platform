import type { AuthManager } from "./auth.js";
import { reconnectDelay } from "./reachability.js";
import { applyJitter } from "./run-utils.js";

/** What the recheck needs of a session. */
type Session = Pick<AuthManager, "getState" | "subscribe" | "isReachable" | "checkAuth">;

/**
 * Asks about a session again after the API did not answer, for as long as
 * somebody is watching it.
 *
 * Unreachable is not signed out: wait for the API to answer, then ask about the
 * session. The liveness probe gates the question so an outage does not spend
 * the refresh breaker's budget and trip it into a sign-out.
 *
 * One of these serves a session however many components ask, and it keeps its
 * own count. Asking takes the state through `loading`, which takes down the
 * screen that was waiting; a count held there starts again each time, and a
 * server whose probe answers while its session check fails -- what losing the
 * database looks like -- was then asked every second by every page open.
 */
class SessionRecheck {
  private watchers = 0;
  private looks = 0;
  private looking = false;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private unsubscribe: (() => void) | undefined;

  constructor(private readonly session: Session) {}

  watch(): () => void {
    this.watchers += 1;
    if (this.watchers === 1) {
      this.unsubscribe = this.session.subscribe((state) => this.follow(state.status));
      this.follow(this.session.getState().status);
    }
    let watching = true;
    return () => {
      if (!watching) return;
      watching = false;
      this.watchers -= 1;
      // The wait goes on: a component mounted in this one's place takes it
      // over, and with nobody watching at the end of it nothing is asked.
      if (this.watchers === 0) this.unsubscribe?.();
    };
  }

  private follow(status: string): void {
    if (status === "unreachable") {
      this.schedule();
    } else if (status !== "loading") {
      this.looks = 0;
      clearTimeout(this.timer);
      this.timer = undefined;
    }
  }

  private schedule(): void {
    if (this.timer !== undefined || this.looking) return;
    const wait = applyJitter(reconnectDelay(this.looks));
    this.looks += 1;
    this.timer = setTimeout(() => {
      this.timer = undefined;
      void this.look();
    }, wait);
  }

  private async look(): Promise<void> {
    if (!this.wanted()) return;
    this.looking = true;
    try {
      if (await this.session.isReachable()) {
        if (this.wanted()) await this.session.checkAuth();
      }
    } catch {
      // Counts as no answer; the state says whether to go on.
    } finally {
      this.looking = false;
    }
    if (this.wanted()) this.schedule();
  }

  private wanted(): boolean {
    return this.watchers > 0 && this.session.getState().status === "unreachable";
  }
}

const rechecks = new WeakMap<Session, SessionRecheck>();

/** Keep asking about `session` while it is unreachable; returns how to stop. */
export function recheckWhileUnreachable(session: Session): () => void {
  let recheck = rechecks.get(session);
  if (!recheck) {
    recheck = new SessionRecheck(session);
    rechecks.set(session, recheck);
  }
  return recheck.watch();
}
