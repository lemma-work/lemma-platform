import { useEffect, useRef } from "react";
import type { LemmaClient } from "../client.js";

/** Whether two clients are one: the same session, looking at the same pod. */
function sameClient(one: LemmaClient, other: LemmaClient): boolean {
  if (one === other) return true;
  return Boolean(one.auth) && one.auth === other.auth && one.podId === other.podId;
}

/**
 * The client a hook was given, the same one for as long as it means the same.
 *
 * `client.withPod(id)` is a new client each time, since each may be pointed at
 * another pod by whoever holds it. Written inline in a component that makes a
 * new one on every render, and a hook that reads again for a new client would
 * read again for ever.
 */
export function useSameClient(given: LemmaClient): LemmaClient {
  const kept = useRef(given);
  const client = sameClient(kept.current, given) ? kept.current : given;
  useEffect(() => { kept.current = client; });
  return client;
}
