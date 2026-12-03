import { JOBS, type JobId } from "@/arrival/work";
import { desktopBridgeAvailable, invoke } from "./bridge";

/** What Lemma Desktop's download page asked while a new local install
 *  downloaded: the person's name and what they do.
 *
 *  The shell keeps the answers (`desktop/src/first_run.rs`) until the way in
 *  has used them; the way in then skips the name step and starts the apps
 *  step with those jobs picked. Reading leaves them where they are, so a
 *  reload before they were used finds them again; `forgetFirstRunAnswers`
 *  removes them once they have been. Read once per page load and remembered,
 *  so the way in's steps all see the same answers. */
export interface FirstRunAnswers {
    firstName: string;
    jobs: JobId[];
}

/** The shell's loose JSON as answers, or null when it holds none. */
export function readFirstRunAnswers(value: unknown): FirstRunAnswers | null {
    if (!value || typeof value !== "object") return null;
    const record = value as { first_name?: unknown; jobs?: unknown };
    const firstName = typeof record.first_name === "string" ? record.first_name.trim().slice(0, 100) : "";
    const known = new Set<string>(JOBS.map((job) => job.id));
    const jobs = Array.isArray(record.jobs)
        ? record.jobs.filter((job): job is JobId => typeof job === "string" && known.has(job))
        : [];
    if (!firstName && jobs.length === 0) return null;
    return { firstName, jobs: [...new Set(jobs)] };
}

let taken: Promise<FirstRunAnswers | null> | null = null;

export function takeFirstRunAnswers(): Promise<FirstRunAnswers | null> {
    if (!desktopBridgeAvailable()) return Promise.resolve(null);
    taken ??= invoke<unknown>("first_run_answers").then(readFirstRunAnswers).catch(() => null);
    return taken;
}

let forgotten: Promise<void> | null = null;

/** The answers have been used: the name saved, the way in done. Called once
 *  they are, so a later load of the way in does not offer them again.
 *
 *  Never throws. A forget that fails leaves the answers for the next load to
 *  find and forget, which costs an answer already given being offered again
 *  -- the same as before this existed -- and so is not worth an error. It is
 *  not remembered, so a later call tries again. */
export function forgetFirstRunAnswers(): Promise<void> {
    if (!desktopBridgeAvailable()) return Promise.resolve();
    forgotten ??= invoke<unknown>("first_run_answers", { forget: true }).then(
        () => undefined,
        () => {
            forgotten = null;
        },
    );
    return forgotten;
}
