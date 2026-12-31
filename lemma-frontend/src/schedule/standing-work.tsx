"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { source, type Member } from "@/data";
import { ProblemLine } from "@/connect/connection-problem";
import { lemma } from "@/session/client";
import { useMe } from "@/session/use-me";
import { isForbidden } from "@/session/auth-state";
import { isPodDefaultAgent } from "@/data/agent-names";
import { ChevronDownIcon, ChevronRightIcon, PlusIcon, RefreshIcon } from "@/ui/icons";
import {
    useCreateSchedule, useMyEnrolment, useRetryRun, useRunNow, useScheduleActive, useScheduleRuns, useScheduleTargets, useSchedules, useServerEvents,
} from "./queries";
import {
    CADENCES, SCHEDULE_EDIT, SCOPE_LABEL, SCOPE_NOTE, WHENS, WHOSE_LABEL, WHOSE_NOTE, agoOf, copyNeedOf, copyRequest, blankDraft, canFlipSharing, canRetry, draftProblems, healthOf, may, serverGroups,
    type DraftWhen, type ScheduleDraft, type StandingJob,
} from "./schedules";

/** What a teammate does without being asked, and whether it is still working.
 *
 *  Six words and a dot is not enough. A title, a cadence and a green light
 *  drop everything the API sends about how the thing is actually going, so a
 *  schedule that has errored five times running and been switched off by the
 *  platform's own breaker draws identically to one that fired this morning.
 *  The profile is the only place these appear, which makes "why did my
 *  competitor watch stop" a question nothing on screen can answer.
 *
 *  So: what fires it, what it runs — an agent or a workflow, named, which was
 *  nowhere on screen before — when it last fired, whether that worked, and the
 *  failure streak. Then the two controls that make the reading actionable:
 *  pause/resume, and a retry on a firing that failed.
 *
 *  Flat rows on a divider, like the agents list and the connector catalogue. A
 *  standing job is a line in a CV, not a card.
 */
/** Where a firing's own work lives: a workflow run opens as a page, an agent
 *  firing opens the conversation the agent ran in. */
export interface OpenTarget {
    onOpenRun?: (runId: string, label: string) => void;
    onOpenConversation?: (id: string) => void;
}

export function StandingWork({ podId, teammate, members = [], onOpenRun, onOpenConversation }: {
    podId: string;
    teammate: string;
    /** For naming who a schedule belongs to. */
    members?: Member[];
} & OpenTarget) {
    const schedules = useSchedules(podId);
    const me = useMe();
    const [opened, setOpened] = useState<string | null>(null);
    const [writing, setWriting] = useState(false);

    /* A schedule aimed at the space's own agent is aimed at the teammate, and
       says so by name: the shared label is the old "Lem", which this page is
       the one place still able to correct. */
    const jobs = (schedules.data ?? []).map((job) => isPodDefaultAgent(job.target.name) ? { ...job, target: { ...job.target, label: teammate } } : job);

    return (
        <div className="sched">
            {schedules.isPending && <p className="empty-row" role="status">Reading the schedules…</p>}

            {schedules.isError && (
                <p className="empty-row" role="alert">
                    {isForbidden(schedules.error)
                        ? "You may not read these schedules."
                        : "Couldn’t load schedules."}{" "}
                    <button className="linkish" onClick={() => void schedules.refetch()}>Try again</button>
                </p>
            )}

            {schedules.isSuccess && jobs.length === 0 && !writing && (
                <p className="empty-row">
                    No schedules yet. Set up recurring work when {teammate} is ready.
                </p>
            )}

            {/* Yours first: what you can pause, share, and are answerable
                for. Then what others have shared — each runs as them, so the
                way to get one for yourself is a copy of your own. */}
            {/* Not grouped until we know who "you" are: before that, every
                owned row would read as someone else's and offer a copy of
                your own schedule. */}
            {me === null && jobs.length > 0 && <p className="empty-row" role="status">Loading…</p>}
            {me !== null && [
                { key: "mine", title: "Yours", rows: jobs.filter((job) => !job.ownerId || job.ownerId === me) },
                { key: "space", title: "Shared with everyone here", rows: jobs.filter((job) => job.ownerId && job.ownerId !== me) },
            ].filter((group) => group.rows.length > 0).map((group) => (
                <section key={group.key} className="sched-group">
                    {jobs.some((job) => job.ownerId && job.ownerId !== me) && <h3 className="sched-group__title">{group.title}</h3>}
                    <div className="sched-list">
                        {/* Keyed by position as well as id: a payload can carry
                            more than one row with no id, and two of them would
                            otherwise share a key. */}
                        {group.rows.map((job, at) => (
                            <Row
                                key={job.id || "unreadable-" + at}
                                podId={podId}
                                job={job}
                                mine={!job.ownerId || job.ownerId === me}
                                owner={members.find((member) => member.userId && member.userId === job.ownerId)?.name ?? null}
                                open={opened === job.id && Boolean(job.id)}
                                onOpen={() => setOpened(opened === job.id ? null : job.id)}
                                onOpenRun={onOpenRun}
                                onOpenConversation={onOpenConversation}
                            />
                        ))}
                    </div>
                </section>
            ))}
            {schedules.isSuccess && (
                <p className="sched-privacy">
                    Personal schedules are private to whoever made them. Share one with everyone here and they can set up their own copy — it still runs as you.
                </p>
            )}

            {writing ? (
                <NewSchedule podId={podId} onDone={() => setWriting(false)} />
            ) : (
                schedules.isSuccess && (
                    <button className="sched-add" onClick={() => setWriting(true)}>
                        <PlusIcon size={14} aria-hidden="true" /> Create schedule
                    </button>
                )
            )}
        </div>
    );
}

/* ── one standing job ───────────────────────────────────────────────── */

/** How long Run now says "Started" before it can be pressed again. */
const STARTED_SHOWN_MS = 4000;

function Row({ podId, job, mine, owner, open, onOpen, onOpenRun, onOpenConversation }: {
    podId: string;
    job: StandingJob;
    mine: boolean;
    owner: string | null;
    open: boolean;
    onOpen: () => void;
} & OpenTarget) {
    const health = healthOf(job);
    /* One mutation per row rather than one for the list, so a slow pause on
       one schedule does not put every other row's button into its pending
       state. */
    const active = useScheduleActive(podId);
    const runNow = useRunNow(podId, job.id);
    /* Only a time schedule can be run by hand: a webhook's or a table's run
       carries the event that fired it, and there is none to give it here. */
    const runnable = mine && job.kind === "TIME" && job.active;
    /* "Started" is said once, then the button is Run now again: the run is
       the row's "fired just now", and it may have finished long before the
       page is left. */
    const { isSuccess: started, reset: resetRunNow } = runNow;
    useEffect(() => {
        if (!started) return;
        const timer = window.setTimeout(resetRunNow, STARTED_SHOWN_MS);
        return () => window.clearTimeout(timer);
    }, [started, resetRunNow]);

    if (job.broken) {
        return (
            <div className="sched-row" data-tone="bad">
                <p className="sched-row__unreadable">
                    One row did not arrive as a schedule, so nothing can be said about it —
                    not what fires it, and not whether it is still running.
                </p>
            </div>
        );
    }

    return (
        <div className="sched-row" data-tone={health.tone} data-open={open || undefined}>
            <button className="sched-row__open" onClick={onOpen} aria-expanded={open}>
                <span className="sched-row__dot" aria-hidden="true" />
                <span className="sched-row__body">
                    <span className="sched-row__title">
                        <strong>{job.title}</strong>
                        {job.whose === "PERSONAL"
                            ? <em className="sched-tag sched-tag--scope" data-scope={job.scope} title={SCOPE_NOTE[job.scope]}>{SCOPE_LABEL[job.scope]}</em>
                            : <em className="sched-tag sched-tag--scope" data-scope={job.scope} title={WHOSE_NOTE[job.whose]}>{WHOSE_LABEL[job.whose]}</em>}
                        {job.whose === "PER_MEMBER" && (
                            <em className="sched-tag" title="How many members have it on">{job.enrolledCount} on</em>
                        )}
                        {job.needsSetup && <em className="sched-tag sched-tag--setup">needs setup</em>}
                        {!mine && <em className="sched-tag sched-tag--owner">by {owner ?? "someone else"}</em>}
                        {mine && job.visibility === "POD" && job.kind !== "DATASTORE" && <em className="sched-tag sched-tag--owner">shared</em>}
                        {job.filter && job.kind !== "TIME" && <em className="sched-tag" title={job.filter}>filtered</em>}
                        {!job.active && <em className="sched-tag">paused</em>}
                    </span>

                    {/* What fires it, then what it runs. Two facts, one line
                        each, in the order somebody asks them. */}
                    <span className="sched-row__when">
                        {job.trigger}
                        {job.triggerLiteral && <code>{job.triggerLiteral}</code>}
                        {/* Which of the pod's connectors it hears through. Its
                            account is the connector's to decide, so the slug is
                            the whole of what this row can say. */}
                        {job.podConnector && <> through <code>{job.podConnector}</code></>}
                    </span>
                    {/* Which of the two it is, said in the sentence rather than
                        as a badge after it. A schedule runs an agent or a
                        workflow and those behave nothing alike, so naming
                        neither is the one thing not worth doing. */}
                    <span className="sched-row__target">
                        {job.target.kind === "none" && "Runs nothing"}
                        {/* A target whose name this caller may not read has a
                            label of its own — "an agent" — so it is not put
                            through the "the <kind> <name>" sentence. */}
                        {job.target.kind !== "none" && (!job.target.name ? "Runs " + job.target.label
                            /* The space's own agent is the teammate, not "the agent"
                               anything: the job is its own. */
                            : isPodDefaultAgent(job.target.name) ? job.target.label + " does this itself"
                            : "Runs the " + job.target.kind + " " + job.target.label)}
                    </span>

                    {job.instruction && <small className="sched-row__detail">{job.instruction}</small>}

                    {health.line && <span className="sched-row__health">{health.line}</span>}
                    {job.lastError && health.tone === "bad" && job.lastError !== health.line && (
                        <span className="sched-row__error" title={job.lastError}>{job.lastError}</span>
                    )}
                </span>

                <span className="sched-row__last">
                    {job.lastFiredAt ? "fired " + agoOf(job.lastFiredAt) : "not triggered yet"}
                </span>
                {open ? <ChevronDownIcon size={15} /> : <ChevronRightIcon size={15} />}
            </button>

            <div className="sched-row__acts">
                {/* Off for you stays possible while the whole schedule is
                    paused: it would otherwise run for you again on resume. */}
                {job.whose === "PER_MEMBER" && (job.active || job.myEnrolment?.active) && <ForMe podId={podId} job={job} />}
                {mine ? (
                    <>
                        {job.kind !== "DATASTORE" && canFlipSharing(job) && <ShareToggle podId={podId} job={job} />}
                        {runnable && (
                            <button
                                className="btn"
                                disabled={!may(job, SCHEDULE_EDIT) || runNow.isPending || started}
                                title={may(job, SCHEDULE_EDIT) ? "Run it once now, outside its timing" : "You may read this schedule, not change it."}
                                onClick={() => runNow.mutate()}
                            >
                                {runNow.isPending ? "Starting…" : started ? "Started" : "Run now"}
                            </button>
                        )}
                        <button
                            className="btn"
                            disabled={!may(job, SCHEDULE_EDIT) || active.isPending}
                            title={may(job, SCHEDULE_EDIT) ? undefined : "You may read this schedule, not change it."}
                            onClick={() => active.mutate({ id: job.id, active: !job.active })}
                        >
                            {active.isPending ? "…" : job.active ? "Pause" : "Resume"}
                        </button>
                    </>
                ) : (
                    <CopyForMe podId={podId} job={job} />
                )}
            </div>

            {runNow.isError && (
                <p className="sched-row__problem" role="alert">
                    {runNow.error instanceof Error ? runNow.error.message : "Couldn’t start a run."}
                </p>
            )}
            {active.isError && (
                <p className="sched-row__problem" role="alert">
                    {active.error instanceof Error ? active.error.message : "Couldn’t update this schedule."}
                </p>
            )}

            {open && <Runs podId={podId} job={job} onOpenRun={onOpenRun} onOpenConversation={onOpenConversation} />}
        </div>
    );
}

/* ── each member's own ─────────────────────────────────────────────── */

/** On or off for the viewer alone. It runs as them, with their accounts, so
 *  only they ever turn theirs on. */
function ForMe({ podId, job }: { podId: string; job: StandingJob }) {
    const enrol = useMyEnrolment(podId);
    const on = job.myEnrolment?.active === true;
    return (
        <>
            <button
                className="btn"
                disabled={enrol.isPending}
                title={on ? "Stop running it for you; everyone else's stays on" : "Run it for you too, as you, at every time it fires"}
                onClick={() => enrol.mutate({ id: job.id, on: !on })}
            >
                {enrol.isPending ? "…" : on ? "Turn off for me" : "Turn on for me"}
            </button>
            {enrol.isError && (
                <p className="sched-row__problem" role="alert">
                    {enrol.error instanceof Error ? enrol.error.message : "Couldn’t change it for you."}
                </p>
            )}
        </>
    );
}

/* ── sharing, and a copy of your own ───────────────────────────────── */

function ShareToggle({ podId, job }: { podId: string; job: StandingJob }) {
    const cache = useQueryClient();
    const shared = job.visibility === "POD";
    const flip = useMutation({
        mutationFn: () => lemma(podId).schedules.update(job.id, { visibility: shared ? "PERSONAL" : "POD" }),
        onSuccess: () => void cache.invalidateQueries({ queryKey: ["schedules", podId] }),
    });
    const sample = source.label === "sample";
    return (
        <button
            className="btn btn--quiet"
            disabled={sample || !may(job, SCHEDULE_EDIT) || flip.isPending}
            title={shared
                ? "Only you will see it. It keeps running as you."
                : "Everyone here can see it and set up their own copy. It still runs as you."}
            onClick={() => flip.mutate()}
        >
            {flip.isPending ? "…" : shared ? "Make private" : "Share with everyone"}
        </button>
    );
}

function CopyForMe({ podId, job }: { podId: string; job: StandingJob }) {
    const cache = useQueryClient();
    const sample = source.label === "sample";
    const need = copyNeedOf(job);
    /* A webhook's copy names the same pod connector, and the connector decides
       whose account it listens through. A per-member one with no account of
       yours answers CONNECTION_REQUIRED with the link to connect one, which is
       shown beside the button rather than asked for ahead of it. */
    const copy = useMutation({
        mutationFn: () => lemma(podId).request("POST", "/pods/" + podId + "/schedules", { body: copyRequest(job) }),
        onSuccess: () => void cache.invalidateQueries({ queryKey: ["schedules", podId] }),
    });
    if (need === "not-needed") return <span className="sched-row__aside" title="A table change runs as whoever owns the row, so everyone already has it.">Runs for everyone’s rows</span>;
    if (need === "impossible") return null;
    return (
        <span className="sched-copy">
            <button
                className="btn"
                disabled={sample || copy.isPending}
                title={sample ? "Sign in to set up your own." : "A personal copy that runs as you" + (job.podConnector ? ", through " + job.podConnector + "." : ".")}
                onClick={() => copy.mutate()}
            >
                {copy.isPending ? "…" : copy.isSuccess ? "Set up ✓" : "Set up my own"}
            </button>
            {copy.isError && <ProblemLine as="small" className="sched-copy__error" error={copy.error} fallback="Couldn’t set it up." />}
        </span>
    );
}

/* ── its firings ────────────────────────────────────────────────────── */

function Runs({ podId, job, onOpenRun, onOpenConversation }: { podId: string; job: StandingJob } & OpenTarget) {
    /* A filter that skips most of a busy webhook's events would otherwise fill
       the screenful with skips and hide every real firing, so the history is
       the firings, and the skips are one click away when the question is "why
       didn't it run?". Not only behind a filter: any schedule skips when it is
       full, or when the account a run would act as is closed. */
    const [skipped, setSkipped] = useState(false);
    const runs = useScheduleRuns(podId, job.id, skipped);
    const retry = useRetryRun(podId, job.id);
    const mayRetry = may(job, SCHEDULE_EDIT);

    return (
        <div className="sched-runs">
            {runs.isPending && <p className="sched-runs__note" role="status">Loading trigger history…</p>}
            {runs.isError && (
                <p className="sched-runs__note" role="alert">
                    {isForbidden(runs.error)
                        ? "You don’t have permission to view this schedule’s trigger history."
                        : "Couldn’t load trigger history."}{" "}
                    <button className="linkish" onClick={() => void runs.refetch()}>Try again</button>
                </p>
            )}
            <p className="sched-runs__note">
                {skipped ? "Skipped runs." : "Firings."}{" "}
                <button className="linkish" aria-pressed={skipped} onClick={() => setSkipped(!skipped)}>
                    {skipped ? "Show firings" : "Show skipped runs"}
                </button>
            </p>
            {runs.isSuccess && runs.data.length === 0 && (
                <p className="sched-runs__note">{skipped ? "No skipped runs." : "No triggers recorded yet."}</p>
            )}

            {(runs.data ?? []).map((run, at) => (
                <div className="sched-run" key={run.id || "unreadable-" + at} data-tone={run.tone}>
                    <span className="sched-run__dot" aria-hidden="true" />
                    <span className="sched-run__what">
                        {run.outcome}
                        {run.retryOf && <em className="sched-tag">a retry</em>}
                        {run.attempts > 1 && <em className="sched-tag">{run.attempts} attempts</em>}
                    </span>
                    {run.status === "FILTERED" && !run.error
                        ? <span className="sched-run__error sched-run__error--why">{run.judgement}</span>
                        : <span className="sched-run__error">{run.error}</span>}
                    <span className="sched-run__at">{agoOf(run.at)}</span>
                    {run.targetRunId && run.targetKind === "workflow" && onOpenRun && (
                        <button className="btn btn--small" onClick={() => onOpenRun(run.targetRunId, job.target.label || job.title)}>
                            Open run
                        </button>
                    )}
                    {run.targetRunId && run.targetKind === "agent" && onOpenConversation && (
                        <button className="btn btn--small" onClick={() => onOpenConversation(run.targetRunId)}>
                            Conversation
                        </button>
                    )}
                    {canRetry(run) && (
                        <button
                            className="btn btn--small"
                            disabled={!mayRetry || (retry.isPending && retry.variables === run.id)}
                            title={mayRetry ? "Run it again with the same event" : "You may read this schedule, not change it."}
                            onClick={() => retry.mutate(run.id)}
                        >
                            <RefreshIcon size={13} aria-hidden="true" />
                            {retry.isPending && retry.variables === run.id ? "Sending…" : "Retry"}
                        </button>
                    )}
                </div>
            ))}

            {retry.isError && (
                <p className="sched-runs__note" role="alert">
                    {retry.error instanceof Error ? retry.error.message : "Couldn’t retry this trigger."}
                </p>
            )}
            {/* Said once, under the ledger, rather than as a tooltip nobody
                opens: the retry makes a new row rather than changing the one
                that failed, which is why the failed row stays failed. */}
            {retry.isSuccess && (
                <p className="sched-runs__note">Retry queued. A new entry will appear in the trigger history.</p>
            )}
        </div>
    );
}

/* ── putting something new on a clock ───────────────────────────────── */

/** "When…" over what the API can actually be told without knowing its ids.
 *
 *  A time; a row added to a table you pick; or an event on an MCP server you
 *  connected, with a field for each argument it requires. A catalog connector trigger needs a trigger id and a DATASTORE
 *  schedule on other operations needs the set the target is built for —
 *  neither is offered here, and the ones that already exist are still read
 *  and paused like any other.
 */
function NewSchedule({ podId, onDone }: { podId: string; onDone: () => void }) {
    const [draft, setDraft] = useState<ScheduleDraft>(blankDraft);
    const [tried, setTried] = useState(false);
    const targets = useScheduleTargets(podId, true);
    const serverEvents = useServerEvents(podId, true);
    const create = useCreateSchedule(podId);
    const tables = useQuery({
        queryKey: ["library", podId, "tables", "schedule-form"],
        queryFn: () => source.listLibrary(podId, "tables", "/"),
        enabled: draft.when === "record.created",
        staleTime: 60_000,
    });

    const wrong = draftProblems(draft);
    const change = (patch: Partial<ScheduleDraft>) => setDraft((was) => ({ ...was, ...patch }));
    const picked = draft.target === "workflow" ? "workflow:" + draft.workflowName : "agent:" + draft.agentName;

    function submit() {
        setTried(true);
        if (Object.keys(wrong).length > 0) return;
        create.mutate(draft, { onSuccess: onDone });
    }

    return (
        <div className="sched-new">
            <label className="sched-field">
                <span>Name</span>
                <input
                    value={draft.name}
                    placeholder="daily tracker refresh"
                    onChange={(event) => change({ name: event.target.value })}
                />
            </label>
            {tried && wrong.name && <p className="sched-field__problem">{wrong.name}</p>}

            <label className="sched-field">
                <span>When</span>
                <select
                    value={draft.when === "server" ? draft.serverEvent?.key ?? "" : draft.when}
                    onChange={(event) => {
                        const heard = (serverEvents.data ?? []).find((one) => one.key === event.target.value);
                        change(heard
                            ? { when: "server", serverEvent: heard, eventArguments: {} }
                            : { when: event.target.value as DraftWhen, serverEvent: null, eventArguments: {} });
                    }}
                >
                    {WHENS.map((one) => <option key={one.value} value={one.value}>{one.label}</option>)}
                    {/* Grouped by server: each is listened to through one of
                        the pod's connectors, so only connectors you may use
                        appear. */}
                    {serverGroups(serverEvents.data ?? []).map((group) => (
                        <optgroup key={group.label} label={group.label}>
                            {group.events.map((one) => <option key={one.key} value={one.key}>{one.event}</option>)}
                        </optgroup>
                    ))}
                </select>
            </label>
            {serverEvents.isPending && <p className="sched-new__note" role="status">Asking this space’s connected servers what they can tell you about…</p>}
            {serverEvents.isError && (
                <p className="sched-new__note" role="alert">
                    Events from this space’s connected servers could not be loaded, so only these are offered.{" "}
                    <button className="linkish" onClick={() => void serverEvents.refetch()}>Try again</button>
                </p>
            )}

            {draft.when === "server" && draft.serverEvent && <>
                {/* Closed, the select says only the event's name; two servers
                    can both have an `issue.created`. */}
                <p className="sched-new__note">
                    {"From " + draft.serverEvent.server + ", through " + draft.serverEvent.podConnector + "." + (draft.serverEvent.description ? " " + draft.serverEvent.description : "")}
                </p>
                {draft.serverEvent.asks.map((ask) => {
                    const value = draft.eventArguments[ask.name] ?? "";
                    const set = (next: string) => change({ eventArguments: { ...draft.eventArguments, [ask.name]: next } });
                    const choices = ask.options.length ? ask.options : ask.type === "boolean" ? ["true", "false"] : [];
                    return (
                        <label key={ask.name} className="sched-field">
                            <span>{ask.name}{ask.required ? "" : " (optional)"}</span>
                            {choices.length ? (
                                <select value={value} onChange={(event) => set(event.target.value)}>
                                    <option value="">{ask.required ? "Pick one…" : "Any"}</option>
                                    {choices.map((choice) => <option key={choice} value={choice}>{choice}</option>)}
                                </select>
                            ) : (
                                <input
                                    value={value}
                                    inputMode={ask.type === "string" ? undefined : "decimal"}
                                    placeholder={ask.description || undefined}
                                    spellCheck={false}
                                    onChange={(event) => set(event.target.value)}
                                />
                            )}
                        </label>
                    );
                })}
            </>}
            {tried && wrong.event && <p className="sched-field__problem">{wrong.event}</p>}

            {draft.when === "record.created" && (
                <label className="sched-field">
                    <span>Table</span>
                    <select value={draft.table} onChange={(event) => change({ table: event.target.value })}>
                        <option value="">Pick one…</option>
                        {tables.isPending && <option value="" disabled>Reading the tables…</option>}
                        {(tables.data?.items ?? []).map((one) => <option key={one.name} value={one.name}>{one.name}</option>)}
                    </select>
                </label>
            )}
            {draft.when === "record.created" && tables.isError && (
                <p className="sched-new__note" role="alert">
                    The tables could not be read.{" "}
                    <button className="linkish" onClick={() => void tables.refetch()}>Try again</button>
                </p>
            )}
            {tried && wrong.table && <p className="sched-field__problem">{wrong.table}</p>}

            {draft.when === "time" && <>
            <label className="sched-field">
                <span>Frequency</span>
                <select
                    value={CADENCES.some((one) => one.cron === draft.cron) ? draft.cron : "custom"}
                    onChange={(event) => event.target.value !== "custom" && change({ cron: event.target.value })}
                >
                    {CADENCES.map((one) => <option key={one.cron} value={one.cron}>{one.label}</option>)}
                    <option value="custom">Something else</option>
                </select>
            </label>

            {/* The cron is a field, not a caption. A picker that says "every
                weekday" and writes something else is worse than no picker, so
                what will actually be stored is editable and on screen at all
                times — the presets above are a shortcut into this box. */}
            <label className="sched-field">
                <span>Cron</span>
                <input
                    className="sched-field__mono"
                    value={draft.cron}
                    spellCheck={false}
                    onChange={(event) => change({ cron: event.target.value })}
                />
            </label>
            {tried && wrong.cron && <p className="sched-field__problem">{wrong.cron}</p>}

            <label className="sched-field">
                <span>Time zone</span>
                <input
                    className="sched-field__mono"
                    value={draft.timezone}
                    placeholder="UTC"
                    spellCheck={false}
                    onChange={(event) => change({ timezone: event.target.value })}
                />
            </label>
            </>}

            <label className="sched-field">
                <span>Run</span>
                <select
                    value={picked}
                    onChange={(event) => {
                        const [kind, ...rest] = event.target.value.split(":");
                        const name = rest.join(":");
                        change(kind === "workflow"
                            ? { target: "workflow", workflowName: name }
                            : { target: "agent", agentName: name });
                    }}
                >
                    <option value="agent:">Pick one…</option>
                    {(targets.data ?? []).filter((one) => one.kind === "agent").map((one) => (
                        <option key={"agent:" + one.name} value={"agent:" + one.name}>{one.label}</option>
                    ))}
                    {(targets.data ?? []).filter((one) => one.kind === "workflow").map((one) => (
                        <option key={"workflow:" + one.name} value={"workflow:" + one.name}>
                            {one.label} (workflow)
                        </option>
                    ))}
                </select>
            </label>
            {tried && wrong.target && <p className="sched-field__problem">{wrong.target}</p>}

            <label className="sched-field sched-field--tall">
                <span>Instructions</span>
                <textarea
                    rows={3}
                    value={draft.instruction}
                    placeholder="What to do each time the schedule runs."
                    onChange={(event) => change({ instruction: event.target.value })}
                />
            </label>
            {/* Not a client rule, because it depends on the resolved agent —
                an agent with a standing instruction of its own needs none here
                and one without is refused. Said rather than guessed at. */}
            <p className="sched-new__note">
                Add instructions for an agent that does not have its own. Workflows use their configured steps.
            </p>

            {create.isError && <ProblemLine className="sched-field__problem" error={create.error} fallback="Couldn’t create the schedule." />}

            <div className="sched-new__acts">
                <button className="btn btn--primary" disabled={create.isPending} onClick={submit}>
                    {create.isPending ? "Setting it up…" : "Create schedule"}
                </button>
                <button className="btn" disabled={create.isPending} onClick={onDone}>Cancel</button>
            </div>
        </div>
    );
}
