export interface WorkspaceStatus {
    state: "ready" | "downloading" | "starting" | "asleep" | "unavailable";
    detail?: string | null;
    done_mb?: number | null;
    total_mb?: number | null;
}

export function startupProgress(status: WorkspaceStatus | undefined) {
    if (status?.state !== "downloading" && status?.state !== "starting") return null;
    const done = status.done_mb;
    const total = status.total_mb;
    const measured = status.state === "downloading" && typeof done === "number" && Number.isFinite(done)
        && done >= 0 && typeof total === "number" && Number.isFinite(total) && total > 0;
    return {
        title: status.state === "downloading" ? "Downloading your workspace" : "Starting your workspace",
        detail: status.detail ?? null,
        fraction: measured ? Math.min(1, done / total) : null,
        downloaded: measured ? `${done} of ${total} MB` : null,
    };
}

/** Why there is no computer to show, or null when there is one (or one is
 *  on its way).
 *
 *  `unavailable` from the startup probe and `unsupported` from the browser are
 *  endings, not a step on the way to ready: on a Mac whose Linux sandbox is
 *  off there is no machine for the probe to ask, and asking again changes
 *  nothing. Said once, with the server's own sentence when it gave one, rather
 *  than retried for as long as the pane is open. A browser that is only
 *  `unavailable` right now is not this: the files still answer, and the
 *  screen says it has nothing to show. */
export function computerUnavailable(
    status: WorkspaceStatus | undefined,
    browser: { state: string; detail?: string | null } | undefined,
): { detail: string } | null {
    if (status?.state === "unavailable") {
        return { detail: status.detail?.trim() || "This computer can’t be reached from here, so there’s no screen or files to show." };
    }
    if (browser?.state === "unsupported") {
        return { detail: browser.detail?.trim() || "This computer has no browser to show." };
    }
    return null;
}
