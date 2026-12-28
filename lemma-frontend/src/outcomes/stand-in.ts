import { useRef } from "react";
import { isMissing } from "@/session/auth-state";

/** How often a Lemma's own chats are read. */
export const ACTIVITY_EVERY_MS = 60_000;

const STAND_IN_EVERY_MS = 5 * 60_000;

/** How often a Lemma is read on its own while the organization's overview is
 *  not to be had. A server that has no such read is asked for each Lemma as
 *  often as before it existed. One that has it and failed is likely
 *  struggling, and a read a minute for every Lemma is more than the overview
 *  asked of it: only the one in view keeps its pace. */
export function standInEvery(problem: unknown, inView: boolean): number {
    return inView || isMissing(problem) ? ACTIVITY_EVERY_MS : STAND_IN_EVERY_MS;
}

/** Whether the overview is not to be had, and what it last failed with.
 *
 *  A query that has never had an answer forgets its error while it asks again.
 *  Taken at its word, the overview would be up for a moment every time it is
 *  tried, and each Lemma put away and read afresh as it fails. */
export function useOverviewFailure(
    overview: { data: unknown; error: unknown; errorUpdateCount: number },
    sampled: boolean,
): { down: boolean; problem: unknown } {
    const problem = useRef<unknown>(null);
    if (overview.error) problem.current = overview.error;
    const down = !sampled && overview.data === undefined && overview.errorUpdateCount > 0;
    return { down, problem: down ? problem.current : null };
}
