import type { LemmaClient } from "../client.js";

export function normalizeError(error: unknown, fallback: string): Error {
  if (error instanceof Error) return error;
  if (typeof error === "string" && error.trim()) return new Error(error.trim());
  return new Error(fallback);
}

export function resolvePodClient(client: LemmaClient, podId?: string): LemmaClient {
  if (!podId || podId === client.podId) return client;
  return client.withPod(podId);
}

/** As `resolvePodClient`, for more than one request: a client of its own, which
 *  stays in that pod when the one given is pointed at another between them. */
export function pinPodClient(client: LemmaClient, podId?: string): LemmaClient {
  const pod = podId ?? client.podId;
  return pod ? client.withPod(pod) : client;
}

export function resolvePodId(client: LemmaClient, podId?: string): string {
  const resolved = podId ?? client.podId;
  if (!resolved) {
    throw new Error("podId is required. Pass podId or set it on LemmaClient.");
  }
  return resolved;
}

export function stringifyComparable(value: unknown): string {
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

/** TanStack-Query options the generated query hooks accept and spread into `useQuery`. */
export type GeneratedQueryOptions = {
  enabled?: boolean;
  staleTime?: number;
  gcTime?: number;
  refetchOnWindowFocus?: boolean;
  refetchInterval?: number | false;
  retry?: boolean | number;
};
