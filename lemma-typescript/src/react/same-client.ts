import { useEffect, useMemo, useRef } from "react";
import type { LemmaClient } from "../client.js";

/** The client a hook was last given, behind something that stays the same
 *  while the clients it is given mean the same. */
export interface ClientRef {
  readonly current: LemmaClient;
}

/** Whether two clients mean the same: one session, looking at one pod. */
function sameMeaning(one: LemmaClient, other: LemmaClient): boolean {
  if (one === other) return true;
  return Boolean(one.auth) && one.auth === other.auth && one.podId === other.podId;
}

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
  useEffect(() => {
    ref.current = given;
    kept.current = ref;
  });
  return ref;
}
