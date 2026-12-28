import { useCallback, useEffect, useRef } from "react";
import { reconnectDelay } from "../reachability.js";
import { applyJitter, sleep } from "../run-utils.js";
import { stringifyComparable } from "./utils.js";

/** Loads a hook may make back to back, and how long each one after takes to
 *  become available. Somebody changing filters never meets the second. */
const BURST = 10;
const REFILL_MS = 3_000;

interface Pace {
  left: number;
  at: number;
  told: boolean;
  /** The load in flight, and whether nothing has asked for it since. */
  running: AbortController | null;
  dropped: boolean;
}

/**
 * Runs a hook's automatic loads, each with the signal that says it was
 * superseded; returns what the effect should return.
 *
 * A hook loads again when its options change. Options that differ on every
 * render -- a filter holding `new Date()` -- never stop changing, because
 * loading is itself a render. So the loads have a pace, and when it is
 * exceeded the developer is told which hook and why.
 */
export function useAutoLoad(hook: string): (load: (signal: AbortSignal) => void) => () => void {
  const pace = useRef<Pace>({ left: BURST, at: 0, told: false, running: null, dropped: false });
  return useCallback((load) => {
    const now = Date.now();
    const state = pace.current;
    state.dropped = false;
    state.left = Math.min(BURST, state.left + (now - state.at) / REFILL_MS);
    state.at = now;
    const start = () => {
      state.running?.abort();
      const controller = new AbortController();
      state.running = controller;
      load(controller.signal);
      return controller;
    };
    if (state.left >= 1) {
      state.left -= 1;
      const controller = start();
      return () => controller.abort();
    }
    if (!state.told) {
      state.told = true;
      console.warn(
        `${hook}: its options are different on every render, so it keeps loading again. `
        + "Keep the values they are built from the same between renders, with useMemo or useState.",
      );
    }
    const timer = setTimeout(() => {
      state.left = 0;
      state.at = Date.now();
      start();
    }, (1 - state.left) * REFILL_MS);
    return () => {
      clearTimeout(timer);
      // Its own render is what superseded it, so it is let finish: called off,
      // no load would ever show. Unless nothing is loading here any more.
      state.dropped = true;
      queueMicrotask(() => {
        if (state.dropped) state.running?.abort();
      });
    };
  }, [hook]);
}

/** How long typing has to stop before it is searched for. */
const TYPING_MS = 250;

/**
 * Runs `search` for a query taken from an input: at once for the one the page
 * opened with, and after that once it stops changing, rather than once for
 * every letter.
 */
export function useSearchAsTyped(query: string): (search: (signal: AbortSignal) => void) => () => void {
  const searched = useRef<string | null>(null);
  return useCallback((search) => {
    const controller = new AbortController();
    const run = () => {
      searched.current = query;
      search(controller.signal);
    };
    if (searched.current === null || searched.current === query) {
      run();
      return () => controller.abort();
    }
    const timer = setTimeout(run, TYPING_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query]);
}

/**
 * Whether to go on and ask for the next page, which `page` identifies along
 * with the list it belongs to.
 *
 * A page that arrives changes which one is next. One that fails, or comes back
 * empty with more promised, does not, and a list that loads its next page when
 * its end is in view asks for it again the moment it has: the first ask goes
 * straight through, and each repeat waits longer than the last. False when the
 * page is no longer wanted by the end of the wait.
 */
export function useNextPage(...page: unknown[]): () => Promise<boolean> {
  const wanted = useRef<string | null>(null);
  const asked = useRef({ page: "", times: 0 });
  const key = stringifyComparable(page);
  wanted.current = key;
  useEffect(() => () => { wanted.current = null; }, []);
  return useCallback(async () => {
    const wants = wanted.current;
    if (wants === null) return false;
    if (asked.current.page !== wants) asked.current = { page: wants, times: 0 };
    const repeats = asked.current.times;
    asked.current.times += 1;
    if (repeats > 0) await sleep(applyJitter(reconnectDelay(repeats - 1)));
    return wanted.current === wants;
  }, []);
}
