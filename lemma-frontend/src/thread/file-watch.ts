/** How a page on screen notices that its file was written somewhere else: it
 *  looks at the file's fingerprint, and looks again. */

/** Between looks while the file is being written, and for a while after. */
export const LOOK_MS = 4_000;
/** Between looks once nothing has happened to it for some time. */
export const QUIET_LOOK_MS = 12_000;
/** The most between looks at a file the server does not give. */
export const FAILED_LOOK_MAX_MS = 60_000;
/** Looks that found nothing new before they are spread out: two minutes. */
const QUIET_LOOKS = 30;

/** What a look found; `skipped` is one that asked nothing. */
export type Look = "changed" | "same" | "skipped";

/** The wait before the next look, after so many in a row that found nothing
 *  new, or that the server did not answer or refused. */
export function lookAgainIn(quiet: number, failures: number): number {
    if (failures > 0) return Math.min(FAILED_LOOK_MAX_MS, LOOK_MS * 2 ** Math.min(failures, 10));
    return quiet >= QUIET_LOOKS ? QUIET_LOOK_MS : LOOK_MS;
}

/** Looks now, and then again and again, each time only after the last look
 *  was answered. Returns what ends it. */
export function keepLooking(look: () => Promise<Look>): () => void {
    let quiet = 0;
    let failures = 0;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const run = async () => {
        try {
            const found = await look();
            if (found !== "skipped") failures = 0;
            if (found === "changed") quiet = 0;
            else if (found === "same") quiet += 1;
        } catch {
            failures += 1;
        }
        if (!stopped) timer = setTimeout(() => void run(), lookAgainIn(quiet, failures));
    };
    void run();
    return () => { stopped = true; clearTimeout(timer); };
}
