import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import type { LemmaClient } from "../client.js";

/** The client a hook was last given, behind something that stays the same
 *  while the clients it is given mean the same. */
export interface ClientRef {
  readonly current: LemmaClient;
}

/** Whether two clients mean the same: one session, looking at one pod. A hook
 *  that is turned off may be given none. */
function sameMeaning(one: LemmaClient | null, other: LemmaClient | null): boolean {
  if (one === other) return true;
  return Boolean(one?.auth) && one?.auth === other?.auth && one?.podId === other?.podId;
}

/** Before the caller's own layout effects, which may already ask for something.
 *  React warns about a layout effect where nothing is laid out. */
export const useBeforeLayout = typeof window === "undefined" ? useEffect : useLayoutEffect;

/**
 * What a hook lists in its dependencies in place of the client it was given,
 * and reads the client from when it asks for something.
 *
 * `client.withPod(id)` is a new client each time. Written inline in a component
 * that makes a new one on every render, and a hook that reads again for a new
 * client would read again for ever. But each is its holder's to point at
 * another pod, so one that has been replaced is never asked again: whoever has
 * it may since have pointed it somewhere the page does not know about.
 */
export function useSameClient(given: LemmaClient): ClientRef {
  const own = useMemo(() => ({ current: given }), [given]);
  const kept = useRef(own);
  const ref = sameMeaning(kept.current.current, given) ? kept.current : own;
  useBeforeLayout(() => {
    ref.current = given;
    kept.current = ref;
  });
  return ref;
}
