import { JOBS, type JobId } from "@/arrival/work";
import { desktopBridgeAvailable, invoke } from "./bridge";

/** What Lemma Desktop's download page asked while a new local install
 *  downloaded: the person's name and what they do.
 *
 *  The shell keeps the answers (`desktop/src/first_run.rs`) until the way in
 *  takes them, once, here; the way in then skips the name step and starts the
 *  apps step with those jobs picked. Read once per page load and remembered,
 *  because taking them removes them: a second read would find nothing. */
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
