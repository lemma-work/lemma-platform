"use client";

import "@/styles/desktop.css";
import { CheckCircleIcon, CloseIcon, WarningIcon } from "@/ui/icons";
import { LoadingIndicator } from "@/ui/loading";
import { useQuery } from "@tanstack/react-query";
import { source } from "@/data";
import { useAutoConnectThisComputer } from "./auto-connect";
import { desktopBridgeAvailable } from "./bridge";
import { useSandboxImageNotice } from "./sandbox-images";
import { NoModelNotice } from "./no-model-notice";

/** Everything the desktop app does behind the workspace, mounted once in the
 *  authenticated shell and silent in a browser.
 *
 *  No checklist: which AI does the work is asked in the way in (the
 *  sign-up's "ai" step), and everything else where it is used. Two things
 *  run behind the workspace. This computer connects itself to the workspace on
 *  screen (`auto-connect.ts`), which reports on the Models page rather than
 *  here — nobody asked for it, so it must not interrupt. And the sandbox image
 *  download, which somebody did ask for, gets one quiet notice in the corner:
 *  a progress line while it runs, and a dismissable ending. */
export function DesktopNotices({ orgId = null }: { orgId?: string | null }) {
    useAutoConnectThisComputer();
    const { notice, dismiss } = useSandboxImageNotice();
    return <>
        {/* One corner card at a time: a download somebody asked for first. */}
        {notice.kind === "none"
            ? <NoModelNotice orgId={orgId} />
            : <SandboxNotice notice={notice} dismiss={dismiss} />}
    </>;
}

/** While the way in is on screen, which renders before `DesktopNotices`:
 *  connect this computer and start looking for its coding agents from the
 *  first question, so they are listed by the time the "ai" step asks which
 *  AI does the work. Pairing and the agent scan take the better part of a
 *  minute; started at that step, they made it wait out its whole look. The
 *  list is the same query the step reads, so this warms its cache. */
export function ConnectThisComputer() {
    useAutoConnectThisComputer();
    const local = desktopBridgeAvailable();
    useQuery({
        queryKey: ["computers"],
        queryFn: () => source.listComputers(),
        enabled: local,
        refetchInterval: (query) => ((query.state.data ?? []).some((one) => one.agents.length > 0) ? false : 4_000),
    });
    return null;
}

function SandboxNotice({ notice, dismiss }: ReturnType<typeof useSandboxImageNotice>) {
    if (notice.kind === "none") return null;
    return (
        <div className="desk-notice" role="status" aria-live="polite" data-kind={notice.kind}>
            <span className="desk-notice__mark" aria-hidden="true">
                {notice.kind === "downloading" ? <LoadingIndicator inline label="Downloading" />
                    : notice.kind === "ready" ? <CheckCircleIcon size={17} />
                    : <WarningIcon size={17} />}
            </span>
            <span className="desk-notice__body">
                <b>{notice.title}</b>
                <span>{notice.description}</span>
            </span>
            <button className="desk-notice__close icon-button" aria-label="Dismiss" title="Dismiss" onClick={dismiss}>
                <CloseIcon size={14} />
            </button>
        </div>
    );
}
