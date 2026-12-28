import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { reconnectDelay } from "../reachability.js";
import { applyJitter, sleep } from "../run-utils.js";
import type { ClientRef } from "./same-client.js";
import { stringifyComparable } from "./utils.js";

/** Loads a hook may make back to back, and how long each one after takes to
 *  become available. */
const BURST = 10;
const REFILL_MS = 3_000;
/** What a change of options costs when the hook's own loading did not bring it
 *  about. Somebody typing into a filter changes it many times over, and is not
 *  what this is about. */
const CHANGE_COST = 0.25;

interface Pace {
  left: number;
  at: number;
  told: boolean;
  /** The load in flight, and whether nothing has asked for it since. */
  running: AbortController | null;
  dropped: boolean;
}

/**
 * Runs a hook's automatic loads. `load` takes one, with the signal that says
 * it was superseded, and returns what the effect should return; `waiting` says
 * that one is wanted and has not begun, so what is shown is not yet the answer.
 *
 * A hook loads again when its options change. Options that differ on every
 * render -- a filter holding `new Date()` -- never stop changing, because
 * loading is itself a render. So the loads have a pace, and when it is
 * exceeded the developer is told which hook and why. `isLoading` is the hook's
 * own: options that change in the render where it did changed because of it.
 */
export function useAutoLoad(hook: string, isLoading: boolean): {
  load: (run: (signal: AbortSignal) => void) => () => void;
  waiting: boolean;
} {
  const pace = useRef<Pace>({ left: BURST, at: 0, told: false, running: null, dropped: false });
  const [waiting, setWaiting] = useState(false);
  const drawn = useRef({ isLoading, waiting });
  const ownRender = useRef(false);
  // Before the hook's own effects, which are what call `load`.
  useEffect(() => {
    ownRender.current = drawn.current.isLoading !== isLoading || drawn.current.waiting !== waiting;
    drawn.current = { isLoading, waiting };
  });
  const load = useCallback((run: (signal: AbortSignal) => void) => {
    const now = Date.now();
    const state = pace.current;
    const own = ownRender.current;
    const cost = own ? 1 : CHANGE_COST;
    state.dropped = false;
    state.left = Math.min(BURST, state.left + (now - state.at) / REFILL_MS);
    state.at = now;
    const start = () => {
      state.running?.abort();
      const controller = new AbortController();
      state.running = controller;
      setWaiting(false);
      run(controller.signal);
      return controller;
    };
    if (state.left >= cost) {
      state.left -= cost;
      const controller = start();
      return () => controller.abort();
    }
    if (own && !state.told) {
      state.told = true;
      console.warn(
        `${hook}: its options are different on every render, so it keeps loading again. `
        + "Keep the values they are built from the same between renders, with useMemo or useState.",
      );
    }
    // Options that never settle have no answer to wait for: what was loaded
    // last is what there is to show. Others have been changed for good, and
    // what is on its way is no answer to them.
    if (!own) state.running?.abort();
    setWaiting(!own);
    const timer = setTimeout(() => {
      state.left = 0;
      state.at = Date.now();
      start();
    }, (cost - state.left) * REFILL_MS);
    return () => {
      clearTimeout(timer);
      // Its own render is what superseded it, so it is let finish: called off,
      // no load would ever show. Unless nothing is loading here any more.
      state.dropped = true;
      queueMicrotask(() => {
        if (!state.dropped) return;
        state.running?.abort();
        setWaiting(false);
      });
    };
  }, [hook]);
  return { load, waiting };
}

/** How long typing has to stop before it is searched for. */
const TYPING_MS = 250;

/** A search made for a query as it is typed. */
export interface SearchAsTyped {
  /** Runs `search` for the query, and returns how to call it off, which says
   *  whether that was still to be done. */
  typed: (search: (signal: AbortSignal) => void) => () => boolean;
  /** Something was searched for outright: what was typed before it is not to
   *  be searched for after it, nor its answer shown over the one asked for. */
  supersede: () => void;
}

/**
 * Searches for a query taken from an input: at once for the one the page
 * opened with, and after that once it stops changing, rather than once for
 * every letter.
 */
export function useSearchAsTyped(query: string): SearchAsTyped {
  const searched = useRef<string | null>(null);
  const pending = useRef<AbortController | null>(null);
  const typed = useCallback<SearchAsTyped["typed"]>((search) => {
    const controller = new AbortController();
    const { signal } = controller;
    pending.current = controller;
    const run = () => {
      searched.current = query;
      search(signal);
    };
    if (searched.current === null || searched.current === query) {
      run();
    } else {
      const timer = setTimeout(run, TYPING_MS);
      signal.addEventListener("abort", () => clearTimeout(timer));
    }
    return () => {
      if (signal.aborted) return false;
      controller.abort();
      return true;
    };
  }, [query]);
  const supersede = useCallback(() => pending.current?.abort(), []);
  return useMemo(() => ({ typed, supersede }), [supersede, typed]);
}

/** A list, as far as what its next page is depends on it. */
export interface PagedList {
  clientRef: ClientRef;
  podId?: string;
  enabled: boolean;
}

/**
 * Whether to go on and ask for the next page, which `page` identifies along
 * with the list it belongs to.
 *
 * A page that arrives changes which one is next. One that fails, or comes back
 * empty with more promised, does not, and a list that loads its next page when
 * its end is in view asks for it again the moment it has: the first ask goes
 * straight through, and each repeat waits longer than the last. False as soon
 * as the page is no longer the one wanted: another is, the list is read from
 * somewhere else, or it is turned off or gone.
 */
export function useNextPage({ clientRef, podId, enabled }: PagedList, ...page: unknown[]): () => Promise<boolean> {
  const pod = podId ?? clientRef.current.podId;
  const key = stringifyComparable([pod, ...page]);
  const wanted = useMemo(() => ({ repeats: 0, over: new AbortController() }), [clientRef, enabled, key]);
  useEffect(() => {
    // Shown again after being taken down, as strict mode does to everything.
    if (wanted.over.signal.aborted) wanted.over = new AbortController();
    return () => wanted.over.abort();
  }, [wanted]);
  return useCallback(async () => {
    const { signal } = wanted.over;
    const before = wanted.repeats;
    wanted.repeats += 1;
    if (before > 0 && !signal.aborted) {
      try {
        await sleep(applyJitter(reconnectDelay(before - 1)), signal);
      } catch {
        return false;
      }
    }
    // The client may have been pointed at another pod with nothing drawn since.
    return !signal.aborted && (podId ?? clientRef.current.podId) === pod;
  }, [clientRef, pod, podId, wanted]);
}
