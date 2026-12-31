import { displayAgentName } from "@/data/agent-names";

/** A pod's schedules, read off the wire.
 *
 *  Pure, and tested, for the reason `agents.ts` is: every field here is a wire
 *  field, and reading one that does not exist fails silently rather than
 *  loudly. The failure this module exists to prevent is the quiet one — a
 *  schedule that has errored five times running drawing exactly like a healthy
 *  one, because the profile kept `is_active` and threw the rest away.
 *
 *  Two shapes, because the API has two. `ScheduleDetailResponse` is a standing
 *  arrangement; `ScheduleRunResponse` is one firing of it. They live in
 *  `app/modules/schedule/api/schemas/schedule_schemas.py`, and the enums they
 *  carry in `app/modules/schedule/domain/schedule.py`.
 */

/* ── what an action is called ───────────────────────────────────────
   `allowed_actions` carries permission ids, and these are the three the
   schedule routes check (`Permissions.SCHEDULE_*`). Retry is gated on
   `schedule.update` rather than a retry permission of its own — see
   `retry_schedule_run` in `services/schedule_run_service.py`, which requires
   SCHEDULE_UPDATE. */
export const SCHEDULE_READ = "schedule.read";
export const SCHEDULE_EDIT = "schedule.update";
export const SCHEDULE_REMOVE = "schedule.delete";

/** What fires a schedule. `UNKNOWN` is a deployment shipping a fourth kind,
 *  not a bug — the row still draws, it just cannot say more than the word. */
export type ScheduleKind = "TIME" | "WEBHOOK" | "DATASTORE" | "UNKNOWN";

/** The webhook source a connected MCP server's events arrive as. */
export const MCP_SOURCE = "mcp";

/** The outcome of the last fire attempt. `FILTERED` is not a failure: the AI
 *  filter read the event and said it did not matter. */
export type FireStatus = "TRIGGERED" | "FILTERED" | "ERROR" | "";

/** What a schedule wakes. Exactly one of the two, enforced by the API's own
 *  `require_one_target_name` validator — but a row can still arrive with
 *  neither, because a target can be deleted out from under a schedule. */
export interface Target {
    kind: "agent" | "workflow" | "none";
    /** The wire name, which is what a call is keyed by. */
    name: string;
    /** What to call it on screen. `POD_DEFAULT` is the teammate itself;
     *  `StandingWork` swaps in its name, because only it knows the name. */
    label: string;
}

export interface StandingJob {
    id: string;
    /** The pod-scoped name, normalised by the server. The identifier, not the
     *  heading — see `title`. */
    name: string;
    title: string;
    kind: ScheduleKind;
    /** What fires it, in words: "Every weekday at 09:00", "When Slack sends". */
    trigger: string;
    /** The literal behind those words — a cron string, a source, a table —
     *  shown alongside rather than instead, because a sentence that paraphrases
     *  a cron is a guess and the cron is the fact. */
    triggerLiteral: string;
    target: Target;
    instruction: string;
    /** An AI filter on the incoming event: the schedule fires only when this
     *  says the event mattered. Distinct from `instruction`, which directs the
     *  work once the firing is settled. */
    filter: string;
    active: boolean;
    /** The breaker paused it, rather than a person. Computed by the server
     *  (`paused_by_failures`), because the threshold is a deployment setting
     *  this client cannot see. */
    pausedByFailures: boolean;
    /** Why the platform paused it (`paused_reason`), "" when it runs or a
     *  person paused it. Said in words by `PAUSE_WHY`. */
    pausedReason: string;
    /** Who paused it, when a person did; "" otherwise. */
    pausedBy: string;
    /** Mine, the team's, or each member's own (`kind` on the wire). */
    whose: Whose;
    /** PER_MEMBER: whether it runs for the viewer, and why not. Null when they
     *  never turned it on, and for every other kind. */
    myEnrolment: Enrolment | null;
    /** PER_MEMBER: how many members have it on. */
    enrolledCount: number;
    /** Created by workflow execution for its own waits and timeouts. */
    internal: boolean;
    since: string;
    lastFiredAt: string;
    lastFireStatus: FireStatus;
    /** Why the last event started nothing, as the server's code for it. */
    lastSkippedBecause: string;
    lastError: string;
    /** The number that turns "it ran" into "it has been broken since Tuesday". */
    failures: number;
    actions: string[];
    /** Set when the item was not a schedule shape at all. The row still draws;
     *  it just says so. */
    broken: boolean;
    /** Whose work it is. `space` fires once and others can see it — the
     *  team's, or somebody's own that they shared (`whose` says which). `person` fires once per
     *  person it concerns (a DATASTORE schedule runs as the row's owner).
     *  `mine` is a PERSONAL schedule nobody else sees. */
    scope: Scope;
    /** What is missing before it can fire, in words — empty when nothing is. */
    needsSetup: string;
    /** The pod connector a WEBHOOK schedule listens through, by slug. Whose
     *  account that means is the connector's decision, re-read as the
     *  schedule's owner on every fire. Empty for every other schedule. */
    podConnector: string;
    /** For a schedule on a connected server's event: whether it is still
     *  hearing from the server. Null for every other schedule. */
    listening: Listening | null;
    /** Who made it, and so who it runs as (`user_id`). */
    ownerId: string;
    /** PERSONAL | POD | RESTRICTED | PUBLIC, upper-cased; "" when absent. */
    visibility: string;
    /** The row as it arrived, for making a copy of it. */
    raw: Record<string, unknown>;
}

export type Scope = "space" | "person" | "mine";

/** PERSONAL: yours, runs as you. TEAM: the pod's, runs as whoever last changed
 *  what it does. PER_MEMBER: each member turns it on for themselves, and every
 *  fire runs once for each of them, as them. */
export type Whose = "PERSONAL" | "TEAM" | "PER_MEMBER";

export interface Enrolment {
    active: boolean;
    pausedReason: string;
    failures: number;
}

function whoseOf(raw: unknown): Whose {
    const value = text(raw).toUpperCase();
    return value === "TEAM" || value === "PER_MEMBER" ? value : "PERSONAL";
}

function enrolmentOf(raw: unknown): Enrolment | null {
    if (raw === null || raw === undefined) return null;
    const row = record(raw);
    return {
        active: row["is_active"] === true,
        pausedReason: text(row["paused_reason"]),
        failures: count(row["consecutive_failures"]),
    };
}

/** Why the platform turned a schedule off, in words a person can act on.
 *  Keyed by `paused_reason`; an unknown reason falls back to the server's
 *  own `last_error`, then to a generic line. */
export const PAUSE_WHY: Record<string, string> = {
    consecutive_failures: "Stopped by itself after failing several times in a row. Resuming clears the count.",
    fire_cap: "Stopped because it fired more times in a day than it is allowed to.",
    fire_failed: "Stopped because a scheduled run could not be started.",
    SCHEDULE_VALIDATION_ERROR: "Stopped because its timing never fires again.",
    SCHEDULE_ONE_TIME_MISSED: "Stopped because its one-time run was missed.",
    SCHEDULE_OWNER_LEFT_POD: "Turned off because the person it runs as left the space.",
    SCHEDULE_OWNER_INACTIVE: "Turned off because the account it runs as is no longer active.",
    STEWARD_LEFT: "Paused because the person it ran as left the space. Change what it does to take it over; it then runs as you.",
    NEEDS_YOUR_SETUP: "Changed in a way that needs your say. Look it over, then turn it back on.",
    MCP_AUTHOR_LEFT_POD: "Turned off because the person whose connection it listened through left the space.",
    MCP_SUBSCRIPTION_LAPSED: "Turned off because its server stopped sending events.",
    MCP_CONNECTOR_UNRESOLVED: "Turned off because the connector it listened through is gone.",
    SOURCE_GONE: "Turned off because the app or installation it listened to was removed.",
    ORG_STOOD_DOWN: "Turned off because your organization gave up the connection it listened through.",
};

/** The same, short enough for a row. */
export function pauseShortOf(reason: string): string {
    if (reason === "consecutive_failures") return "Stopped after failures";
    if (reason === "fire_cap") return "Stopped: fired too often";
    if (reason === "SCHEDULE_OWNER_LEFT_POD" || reason === "STEWARD_LEFT" || reason === "MCP_AUTHOR_LEFT_POD") {
        return "Paused: its runner left";
    }
    if (reason === "SCHEDULE_OWNER_INACTIVE") return "Off: its runner's account is closed";
    if (reason === "NEEDS_YOUR_SETUP") return "Needs your say";
    return "Turned off by Lemma";
}

export const WHOSE_LABEL: Record<Whose, string> = { PERSONAL: "Personal", TEAM: "Team", PER_MEMBER: "Each member" };
export const WHOSE_NOTE: Record<Whose, string> = {
    PERSONAL: "Runs as its owner; only they change what it does",
    TEAM: "The space's; runs as whoever last changed what it does",
    PER_MEMBER: "Each member turns it on for themselves; it runs as each of them",
};

export interface Listening {
    state: "listening" | "retrying" | "lapsed" | "pending";
    lastError: string;
    server: string;
}

function listeningOf(raw: unknown): Listening | null {
    const row = record(raw);
    const state = text(row["state"]);
    if (state !== "listening" && state !== "retrying" && state !== "lapsed" && state !== "pending") return null;
    return { state, lastError: text(row["last_error"]), server: text(row["server"]) };
}

export const SCOPE_LABEL: Record<Scope, string> = { space: "Shared", person: "Each person", mine: "Only you" };
export const SCOPE_NOTE: Record<Scope, string> = {
    space: "Runs once for the whole space",
    person: "Runs separately for each person, as them",
    mine: "Yours alone; nobody else sees it",
};

/** The tag a schedule wears, and what it means. A personal one says who it
 *  reaches; one its owner shared is still theirs, so it never reads as the
 *  team's. */
export function tagOf(job: Pick<StandingJob, "whose" | "scope">): { label: string; note: string } {
    return job.whose === "PERSONAL" && job.scope !== "space"
        ? { label: SCOPE_LABEL[job.scope], note: SCOPE_NOTE[job.scope] }
        : { label: WHOSE_LABEL[job.whose], note: WHOSE_NOTE[job.whose] };
}

/** Whose it is, in a word or two, for a row that carries no tags. `owner` is
 *  their name, where the reader's list of members has it. */
export function whoseLine(job: Pick<StandingJob, "whose" | "ownerId">, me: string | null | undefined, owner: string | null): string {
    if (job.whose !== "PERSONAL") return WHOSE_LABEL[job.whose];
    return !job.ownerId || job.ownerId === me ? "Yours" : "by " + (owner ?? "someone else");
}

export function scopeOf(kind: ScheduleKind, visibility: string): Scope {
    if (kind === "DATASTORE") return "person";
    if (visibility.toUpperCase() === "PERSONAL") return "mine";
    return "space";
}

/** A WEBHOOK schedule on a connector trigger or an MCP server's event listens
 *  through a pod connector; without one it is a schedule that can never fire,
 *  and nothing else on the row says so. A webhook routed on a source of the
 *  deployment's own needs no connector at all. */
export function setupOf(kind: ScheduleKind, podConnector: string, connectorTriggerId: string, source = ""): string {
    if (kind !== "WEBHOOK") return "";
    const throughConnector = source === MCP_SOURCE || Boolean(connectorTriggerId) || !source;
    if (!podConnector) return throughConnector ? "Needs a connector to listen through before it can listen." : "";
    /* A connected MCP server's event is subscribed when the row is made; it
       names no catalog trigger. */
    if (source === MCP_SOURCE) return "";
    if (!connectorTriggerId) return "Needs its trigger installed on the connector.";
    return "";
}

function record(value: unknown): Record<string, unknown> {
    return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

function text(value: unknown): string {
    if (value === null || value === undefined) return "";
    if (typeof value === "string") return value.trim();
    if (typeof value === "number" || typeof value === "boolean") return String(value);
    return "";
}

function count(value: unknown): number {
    return typeof value === "number" && Number.isFinite(value) && value > 0 ? Math.floor(value) : 0;
}

/** `daily-competitor-refresh` is a filename; "Daily competitor refresh" is a
 *  title. The server normalises every schedule name to that first form. */
export function humanizeName(raw: string): string {
    const words = raw.replace(/[-_]+/g, " ").trim();
    return words ? words[0].toUpperCase() + words.slice(1) : raw;
}

const KINDS: ScheduleKind[] = ["TIME", "WEBHOOK", "DATASTORE"];

function kindOf(value: unknown): ScheduleKind {
    const said = text(value).toUpperCase() as ScheduleKind;
    return KINDS.includes(said) ? said : "UNKNOWN";
}

const FIRE_STATUSES: FireStatus[] = ["TRIGGERED", "FILTERED", "ERROR"];

function fireStatusOf(value: unknown): FireStatus {
    const said = text(value).toUpperCase() as FireStatus;
    return FIRE_STATUSES.includes(said) ? said : "";
}

const DAY_WORDS: Record<string, string> = {
    "1-5": "every weekday",
    "*": "every day",
    "?": "every day",
    "0,6": "at weekends",
    "6,0": "at weekends",
};

const WEEKDAYS = ["on Sundays", "on Mondays", "on Tuesdays", "on Wednesdays", "on Thursdays", "on Fridays", "on Saturdays"];

export function describeCron(cron: string): string {
    const parts = cron.trim().split(/\s+/);
    if (parts.length !== 5) return cron.trim();
    const [minute, hour, day, month, weekday] = parts;
    if (day !== "*" || month !== "*") return cron.trim();
    if (minute.startsWith("*/") && hour === "*") {
        const every = Number(minute.slice(2));
        return Number.isFinite(every) && every > 0 ? "Every " + every + " minutes" : cron.trim();
    }
    if (hour === "*" && weekday === "*" && /^\d+$/.test(minute)) {
        return Number(minute) === 0 ? "Every hour" : "Every hour at " + String(minute).padStart(2, "0") + " past";
    }
    if (!/^\d+$/.test(minute) || !/^\d+$/.test(hour)) return cron.trim();
    const time = String(hour).padStart(2, "0") + ":" + String(minute).padStart(2, "0");
    const days = DAY_WORDS[weekday] ?? (/^\d$/.test(weekday) ? WEEKDAYS[Number(weekday) % 7] : "");
    return days ? days[0].toUpperCase() + days.slice(1) + " at " + time : "Every day at " + time;
}

/** What fires this, said in words, and the literal it was read off.
 *
 *  Nothing here is invented. A TIME schedule's config is a cron or a
 *  `scheduled_at`; a WEBHOOK's is a `source` the deployment's registry
 *  recognises (plus, for a connector trigger, an id nothing else can decode);
 *  a DATASTORE's is a table and a set of operations, both of which the API
 *  normalises before storing (`normalize_datastore_schedule_config`).
 */
export function triggerOf(kind: ScheduleKind, config: Record<string, unknown>, connectorTriggerId: string): {
    trigger: string;
    literal: string;
} {
    if (kind === "TIME") {
        const cron = text(config["cron"]);
        const zone = text(config["timezone"]);
        if (cron) {
            /* The zone is part of the sentence, not a footnote: "every weekday
               at 09:00" means a different instant in Berlin than in UTC, and a
               config with the key absent means UTC — `zone_name_of` in
               `time_schedule_policy.py` says so. */
            const said = describeCron(cron);
            /* An expression with no sentence for it returns itself, and
               printing that beside its own literal drew `0 3 1 1,4,7,10 * UTC
               0 3 1 1,4,7,10 *` on the row. Say there is a cron, and let the
               literal beside it be the cron. */
            if (said === cron.trim()) return { trigger: "On a cron, read in " + (zone || "UTC"), literal: cron.trim() };
            return { trigger: said + " " + (zone || "UTC"), literal: cron.trim() };
        }
        const once = text(config["scheduled_at"]);
        if (once) return { trigger: "Once", literal: once };
        return { trigger: "On a schedule", literal: "" };
    }
    if (kind === "WEBHOOK" && text(config["source"]) === MCP_SOURCE) {
        /* A connected server's own event, narrowed by its arguments. */
        const event = text(config["event"]);
        const narrowed = Object.entries(record(config["arguments"]))
            .map(([key, value]) => key + " = " + text(value))
            .join(", ");
        return { trigger: "When " + (event || "an event") + " happens", literal: narrowed };
    }
    if (kind === "WEBHOOK") {
        const source = text(config["source"]);
        const said = source ? "When " + humanizeName(source).toLowerCase() + " sends something" : "When something arrives";
        return { trigger: said, literal: connectorTriggerId || source };
    }
    if (kind === "DATASTORE") {
        const table = text(config["table_name"]);
        const operations = Array.isArray(config["operations"])
            ? (config["operations"] as unknown[]).map((one) => text(one).toLowerCase()).filter(Boolean)
            : [];
        const when = Object.keys(record(config["when"]));
        /* The API stores the SQL verbs; a person says what happened to the row. */
        const happened: Record<string, string> = { insert: "is added", update: "changes", delete: "is deleted" };
        const verbs = operations.length ? operations.map((one) => happened[one] ?? one).join(" or ") : "changes";
        const said = table ? "When a row in " + table + " " + verbs : "When a row " + verbs;
        return { trigger: said, literal: when.length ? "only when " + when.join(", ") + " matches" : "" };
    }
    return { trigger: "Fires on something this app does not know", literal: "" };
}

function targetOf(row: Record<string, unknown>): Target {
    const workflow = text(row["workflow_name"]);
    if (workflow) return { kind: "workflow", name: workflow, label: humanizeName(workflow) };
    const agent = text(row["agent_name"]);
    if (agent) return { kind: "agent", name: agent, label: displayAgentName(agent) };
    /* Neither name, but an id: the target exists and this caller may not read
       its name. Different from a schedule wired to nothing, which is the case
       below and is a real fault — `has_target` on the entity is the same test. */
    if (text(row["workflow_id"])) return { kind: "workflow", name: "", label: "a workflow" };
    if (text(row["agent_id"])) return { kind: "agent", name: "", label: "an agent" };
    return { kind: "none", name: "", label: "" };
}

export function readSchedule(raw: unknown): StandingJob {
    const row = record(raw);
    const id = text(row["id"]);
    const name = text(row["name"]);
    const kind = kindOf(row["schedule_type"]);
    const config = record(row["config"]);
    const { trigger, literal } = triggerOf(kind, config, text(row["connector_trigger_id"]));
    return {
        id,
        name,
        title: humanizeName(name || text(row["workflow_name"]) || text(row["agent_name"]) || "Standing work"),
        kind,
        trigger,
        triggerLiteral: literal,
        target: targetOf(row),
        instruction: text(row["instruction"]),
        filter: text(row["filter_instruction"]),
        /* Absent reads as active, matching the model default. A row that omits
           the field is not a paused row. */
        active: row["is_active"] !== false,
        pausedByFailures: row["paused_by_failures"] === true,
        pausedReason: text(row["paused_reason"]),
        pausedBy: text(row["paused_by_user_id"]),
        whose: whoseOf(row["kind"]),
        myEnrolment: enrolmentOf(row["my_enrolment"]),
        enrolledCount: count(row["enrolled_count"]),
        internal: row["is_internal"] === true,
        since: text(row["created_at"]),
        lastFiredAt: text(row["last_fired_at"]),
        lastFireStatus: fireStatusOf(row["last_fire_status"]),
        lastSkippedBecause: text(row["last_skipped_because"]),
        lastError: text(row["last_error"]),
        failures: count(row["consecutive_failures"]),
        actions: Array.isArray(row["allowed_actions"]) ? (row["allowed_actions"] as unknown[]).map(text).filter(Boolean) : [],
        broken: !id,
        scope: whoseOf(row["kind"]) === "PER_MEMBER" ? "person" : scopeOf(kind, text(row["visibility"])),
        ownerId: text(row["user_id"]),
        visibility: text(row["visibility"]).toUpperCase(),
        raw: row,
        needsSetup: setupOf(kind, text(row["pod_connector"]), text(row["connector_trigger_id"]), text(config["source"])),
        podConnector: text(row["pod_connector"]),
        listening: listeningOf(row["listening"]),
    };
}

/** The list, with the rows workflow execution made for itself left out.
 *
 *  `GET /pods/{id}/schedules` already excludes them — `ScheduleRepository.list`
 *  filters `is_internal is False` on both branches — so this is belt and
 *  braces rather than the filter. It is kept because the field is on the
 *  response and a deployment that stops filtering server-side would otherwise
 *  put a workflow's own thirty-minute timeout on a teammate's profile as
 *  though it were a job somebody gave it.
 */
export function readSchedules(raw: unknown): StandingJob[] {
    const items = Array.isArray(raw) ? raw : (record(raw)["items"] as unknown[] | undefined) ?? [];
    return (Array.isArray(items) ? items : []).map(readSchedule).filter((job) => !job.internal);
}

/** Whether an action is on offer. A broken row offers none: there is no id to
 *  aim a call at. */
export function may(job: Pick<StandingJob, "actions" | "broken">, action: string): boolean {
    if (job.broken) return false;
    return job.actions.includes(action);
}

/* ── how it is doing ────────────────────────────────────────────────── */

export type Tone = "ok" | "warn" | "bad" | "off";

/** One line about a schedule's health, and how loudly to say it.
 *
 *  The order is by consequence, not by field. A schedule the breaker paused is
 *  the worst case there is — it is off *and* broken, and the two halves used
 *  to be indistinguishable on the wire, which is what `paused_by_failures`
 *  exists to fix. A deliberate pause is not a fault, so it is `off` and not
 *  `warn`.
 */
export function healthOf(job: StandingJob): { tone: Tone; line: string } {
    if (job.broken) return { tone: "bad", line: "This row did not arrive as a schedule." };
    if (job.pausedByFailures) {
        return {
            tone: "bad",
            line: "Stopped by itself after " + job.failures + " failures in a row. Resuming clears the count.",
        };
    }
    /* Turned off by the platform for a reason it wrote down. That is a fault
       to read, not a pause. */
    if (!job.active && job.pausedReason) {
        return { tone: "bad", line: PAUSE_WHY[job.pausedReason] ?? (job.lastError || "Turned off by Lemma.") };
    }
    if (!job.active && job.lastError.startsWith("Turned off:")) return { tone: "bad", line: job.lastError };
    if (!job.active) return { tone: "off", line: "A person turned it off. It will not fire until somebody resumes it." };
    /* Per member: the definition runs, but maybe not for the viewer. */
    if (job.whose === "PER_MEMBER" && job.myEnrolment && !job.myEnrolment.active && job.myEnrolment.pausedReason) {
        return { tone: "bad", line: "Paused for you. " + (PAUSE_WHY[job.myEnrolment.pausedReason] ?? "") };
    }
    if (job.target.kind === "none") return { tone: "bad", line: "No agent or workflow is assigned to this schedule." };
    if (job.needsSetup) return { tone: "warn", line: job.needsSetup };
    if (job.listening?.state === "lapsed") {
        return {
            tone: "bad",
            line: (job.listening.server || "The server") + " has stopped telling it about events" +
                (job.listening.lastError ? ": " + job.listening.lastError : "") + ".",
        };
    }
    if (job.listening?.state === "retrying") {
        return {
            tone: "warn",
            line: "Could not renew its subscription to " + (job.listening.server || "the server") + "; trying again" +
                (job.listening.lastError ? " (" + job.listening.lastError + ")" : "") + ".",
        };
    }
    if (job.listening?.state === "pending") return { tone: "warn", line: "Waiting for the server to confirm it will send events." };
    if (job.failures > 0) {
        const times = job.failures === 1 ? "once" : job.failures + " times in a row";
        return { tone: "bad", line: "Failed " + times + "." };
    }
    if (job.lastFireStatus === "ERROR") return { tone: "bad", line: "The last trigger failed." };
    if (job.lastFireStatus === "FILTERED") return { tone: "warn", line: skipLine(job.lastSkippedBecause) };
    if (!job.lastFiredAt) return { tone: "warn", line: "Not triggered yet." };
    return { tone: "ok", line: "" };
}

/** Why an event started nothing, by the code the server keeps: on the run
 *  (`metadata.skipped_because`), or on the skip (`reason`) for changes a
 *  trigger let pass with no run. The schedule carries the newest of them. */
const SKIPS: Record<string, string> = {
    filter: "The filter turned the event down.",
    condition_not_met: "The change did not meet its condition.",
    max_concurrent_runs: "It already had as many runs going as it allows.",
    fire_cap: "It reached its limit of runs for the day.",
    inactive: "It was paused before the run could start.",
    bulk_write: "The change was part of a bulk write, which it leaves out.",
    import_write: "The change was part of an import, which it leaves out.",
    lag_exceeded: "It had fallen too far behind the table.",
    outside_row: "The row came from outside, which it leaves out.",
    owner_not_a_member: "The person it runs as is no longer in this Lemma.",
    owner_account_inactive: "The account it runs as is closed.",
    run_person_not_a_member: "The person it was for is no longer in this Lemma.",
    run_person_account_inactive: "The person it was for has a closed account.",
    run_person_cannot_run_target: "The person it was for may not run what this starts.",
    enrolment_off: "The person it was for turned theirs off, or it was paused, before the run could start.",
};

/** The reason in a person's words, or empty for a code this build does not
 *  know: a guess sends somebody to fix the wrong thing. */
export function skipReason(because: string): string {
    return SKIPS[because] ?? "";
}

function skipLine(because: string): string {
    const why = skipReason(because);
    return why ? "Skipped. " + why : "The last event was skipped, so nothing ran.";
}

/* ── one firing ─────────────────────────────────────────────────────── */

export type RunStatus =
    | "RECEIVED" | "PROCESSING" | "DISPATCHED" | "COMPLETED"
    | "TARGET_FAILED" | "CANCELLED" | "FILTERED" | "FAILED" | "DEAD_LETTERED" | "";

const RUN_STATUSES: RunStatus[] = [
    "RECEIVED", "PROCESSING", "DISPATCHED", "COMPLETED",
    "TARGET_FAILED", "CANCELLED", "FILTERED", "FAILED", "DEAD_LETTERED",
];

/** The three the redrive accepts. `create_redrive` in
 *  `repositories/schedule_run_repository.py` tests exactly this set and
 *  answers nothing at all for the rest, which reaches the client as a 4xx
 *  about a run that was never retryable — so the button is not drawn. */
export const RETRYABLE: RunStatus[] = ["FAILED", "DEAD_LETTERED", "TARGET_FAILED"];

export interface ScheduleRun {
    id: string;
    status: RunStatus;
    /** In a person's words. */
    outcome: string;
    tone: Tone;
    attempts: number;
    targetKind: string;
    /** The run the target itself made — an agent run or a workflow run. */
    targetRunId: string;
    /** The row a DATASTORE firing was about (`payload.id`), for matching a
     *  firing back to the record that caused it. */
    subjectId: string;
    /** Set when this run is itself a retry of an earlier one. */
    retryOf: string;
    /** Why this event started nothing when that was not the filter's doing, as
     *  the server's code for it: the schedule was full, an account was closed. */
    skippedBecause: string;
    /** Why it was skipped, in a person's words: that reason, or what the
     *  filter concluded — "The filter said no (82% sure)" — or empty when
     *  neither was kept. */
    judgement: string;
    error: string;
    at: string;
    startedAt: string;
    finishedAt: string;
    broken: boolean;
}

const OUTCOMES: Record<string, { word: string; tone: Tone }> = {
    RECEIVED: { word: "Queued", tone: "warn" },
    PROCESSING: { word: "Running", tone: "warn" },
    DISPATCHED: { word: "Handed over", tone: "warn" },
    COMPLETED: { word: "Done", tone: "ok" },
    TARGET_FAILED: { word: "The target failed", tone: "bad" },
    CANCELLED: { word: "Cancelled", tone: "off" },
    FILTERED: { word: "Filtered out", tone: "off" },
    FAILED: { word: "Failed", tone: "bad" },
    DEAD_LETTERED: { word: "Retries exhausted", tone: "bad" },
};

/** Why a filtered fire ended where it did, said for a person rather than as the
 *  class name the ledger keeps. */
const FILTER_FAILURES: Record<string, string> = {
    ScheduleFilterUnavailable: "The filter could not be asked; no decision provider answered",
    ScheduleFilterNotConfigured: "The filter could not be asked; this server has no decision provider",
    ScheduleFilterQuotaExhausted: "The filter could not be asked; the usage limit was reached",
    ScheduleFilterEventTooLarge: "The event was too large for the filter to read",
    ScheduleFilterInvalid: "The filter's questions could not be asked",
};

/** The filter's verdict, from the answers the run carries. A run that fired
 *  through a filter carries them too, but only a skip needs explaining. */
export function judgementOf(output: Record<string, unknown>): string {
    if (!("should_proceed" in output)) return "";
    const decision = record(output["_decision"]);
    const sure = record(decision["confidence"])["should_proceed"];
    const percent = typeof sure === "number" ? ` (${Math.round(sure * 100)}% sure)` : "";
    const unsure = output["should_proceed"] !== true && decision["unsure"] === true;
    if (unsure) return "The filter could not tell from this event, so it was skipped.";
    return output["should_proceed"] === true ? `The filter let it through${percent}.` : `The filter said no${percent}.`;
}

export function readRun(raw: unknown): ScheduleRun {
    const row = record(raw);
    const id = text(row["id"]);
    const said = text(row["status"]).toUpperCase() as RunStatus;
    const status = RUN_STATUSES.includes(said) ? said : "";
    const known = OUTCOMES[status];
    /* `error_type` is the class of fault and `error_code` the specific one.
       Both are often null on a target failure — the detail lives on the
       target's own run — so the outcome word has to stand on its own. */
    const errorType = text(row["error_type"]);
    const skippedBecause = status === "FILTERED" ? text(record(row["metadata"])["skipped_because"]) : "";
    const error = [FILTER_FAILURES[errorType] ?? errorType, text(row["error_code"])].filter(Boolean).join(" · ");
    return {
        id,
        status,
        /* "Filtered out" is the filter's word; nothing filtered these. */
        outcome: skippedBecause ? "Skipped" : known?.word ?? (status || "Unreadable"),
        tone: known?.tone ?? "warn",
        attempts: count(row["attempts"]),
        targetKind: text(row["target_kind"]).toLowerCase(),
        targetRunId: text(row["target_run_id"]),
        subjectId: text(record(row["payload"])["id"]) || text(record(row["metadata"])["record_id"]),
        retryOf: text(row["redrive_of_run_id"]),
        skippedBecause,
        judgement: skippedBecause ? skipReason(skippedBecause) : judgementOf(record(row["llm_output"])),
        error,
        /* When the event happened, falling back to when the row was written.
           A TIME schedule has no source event, so `source_occurred_at` is the
           scheduled instant there and null on some webhook deliveries. */
        at: text(row["source_occurred_at"]) || text(row["created_at"]),
        startedAt: text(row["started_at"]),
        finishedAt: text(row["completed_at"]),
        broken: !id,
    };
}

export function readRuns(raw: unknown): ScheduleRun[] {
    const items = Array.isArray(raw) ? raw : (record(raw)["items"] as unknown[] | undefined) ?? [];
    return (Array.isArray(items) ? items : []).map(readRun);
}

/** Whether this run can be redriven.
 *
 *  `status` on the response is already the *effective* status: `to_entity` in
 *  `infrastructure/models/run.py` reads `target_outcome or status`, so a run
 *  that dispatched cleanly and whose workflow then failed arrives as
 *  TARGET_FAILED rather than DISPATCHED. That is the whole reason this test
 *  can be a one-liner on the client.
 */
export function canRetry(run: Pick<ScheduleRun, "status" | "broken">): boolean {
    return !run.broken && RETRYABLE.includes(run.status);
}

/* ── how long ago ───────────────────────────────────────────────────── */

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** "3h ago", "5d ago". Pure so it can be tested, with `now` passed in rather
 *  than read, because a clock in a test is a flaky test. */
export function agoOf(iso: string, now: number = Date.now()): string {
    if (!iso) return "";
    const at = new Date(iso).getTime();
    if (Number.isNaN(at)) return "";
    const gap = now - at;
    if (gap < 0) return "in a moment";
    if (gap < MINUTE) return "just now";
    if (gap < HOUR) return Math.floor(gap / MINUTE) + "m ago";
    if (gap < DAY) return Math.floor(gap / HOUR) + "h ago";
    if (gap < 7 * DAY) return Math.floor(gap / DAY) + "d ago";
    return Math.floor(gap / (7 * DAY)) + "w ago";
}

/* ── making one ─────────────────────────────────────────────────────── */

/** What starts a new schedule: a time, a row added to a table, or an event on
 *  an MCP server behind one of the pod's connectors (`server`, with
 *  `serverEvent` set). A catalog
 *  connector trigger needs an id nothing here can offer honestly, so it is not
 *  in the form. */
export type DraftWhen = "time" | "record.created" | "server";

/** An event on an MCP server, as the pod's catalog offers it: one entry per
 *  pod connector the caller may use that reaches the server. */
export interface ServerEvent {
    /** The picker's value; unique across servers and connectors. */
    key: string;
    /** The pod connector a schedule on it listens through, by slug. */
    podConnector: string;
    server: string;
    event: string;
    description: string;
    /** The arguments the server takes, each a field on the form: the
     *  required ones first. */
    asks: EventArgument[];
}

/** One argument an event takes, as much of its JSON Schema as a form needs. */
export interface EventArgument {
    name: string;
    description: string;
    type: "string" | "integer" | "number" | "boolean";
    /** Its `enum`, as text, when it has one: a choice, not a text box. */
    options: string[];
    required: boolean;
}

function argumentOf(name: string, schema: Record<string, unknown>, required: boolean): EventArgument {
    const declared = Array.isArray(schema["type"]) ? (schema["type"] as unknown[]).map(text) : [text(schema["type"])];
    const type = (["integer", "number", "boolean"] as const).find((kind) => declared.includes(kind)) ?? "string";
    const options = Array.isArray(schema["enum"]) ? (schema["enum"] as unknown[]).map(text).filter(Boolean) : [];
    return { name, description: text(schema["description"]), type, options, required };
}

/** The connected-server events in `GET /pods/{id}/events`; the platform's own
 *  hook points there are offered by `WHENS` instead. */
export function readServerEvents(raw: unknown): ServerEvent[] {
    const items = Array.isArray(record(raw)["items"]) ? (record(raw)["items"] as unknown[]) : [];
    return items.flatMap((item) => {
        const row = record(item);
        const podConnector = text(row["pod_connector"]);
        const event = text(row["event"]);
        if (!podConnector || !event) return [];
        const schema = record(row["input_schema"]);
        const properties = record(schema["properties"]);
        const required = new Set(Array.isArray(schema["required"]) ? (schema["required"] as unknown[]).map(text).filter(Boolean) : []);
        const names = [...new Set([...required, ...Object.keys(properties)])];
        return [{
            key: MCP_SOURCE + ":" + podConnector + ":" + event,
            podConnector,
            server: text(row["server"]),
            event,
            description: text(row["description"]),
            asks: names
                .map((name) => argumentOf(name, record(properties[name]), required.has(name)))
                .sort((a, b) => Number(b.required) - Number(a.required)),
        }];
    });
}

/** The picker's groups: one per server, and per connector when more than one
 *  of the pod's connectors reaches the same server — the events are the same,
 *  the connector is the difference. */
export function serverGroups(events: ServerEvent[]): { label: string; events: ServerEvent[] }[] {
    const connectorsOn = new Map<string, Set<string>>();
    for (const one of events) (connectorsOn.get(one.server) ?? connectorsOn.set(one.server, new Set()).get(one.server)!).add(one.podConnector);
    const groups = new Map<string, { label: string; events: ServerEvent[] }>();
    for (const one of events) {
        const several = (connectorsOn.get(one.server)?.size ?? 0) > 1;
        const key = one.server + (several ? "\u0000" + one.podConnector : "");
        const label = "From " + one.server + (several ? " (through " + one.podConnector + ")" : "");
        (groups.get(key) ?? groups.set(key, { label, events: [] }).get(key)!).events.push(one);
    }
    return [...groups.values()];
}

/** What a typed argument is sent as, or why it cannot be. Text in a form is
 *  always a string; the server is owed the type its schema declares. */
export function argumentValue(ask: EventArgument, typed: string): { value?: unknown; problem?: string } {
    const raw = typed.trim();
    if (!raw) return {};
    if (ask.options.length && !ask.options.includes(raw)) return { problem: ask.name + " is one of " + ask.options.join(", ") + "." };
    if (ask.type === "boolean") {
        if (raw !== "true" && raw !== "false") return { problem: ask.name + " is true or false." };
        return { value: raw === "true" };
    }
    if (ask.type === "integer") {
        const value = Number(raw);
        /* Past 2^53 a JavaScript number is not the integer that was typed. */
        if (!/^-?\d+$/.test(raw) || !Number.isSafeInteger(value)) return { problem: ask.name + " is a whole number." };
        return { value };
    }
    if (ask.type === "number") {
        const value = Number(raw);
        if (!Number.isFinite(value)) return { problem: ask.name + " is a number." };
        return { value };
    }
    return { value: raw };
}

export const WHENS: { value: DraftWhen; label: string }[] = [
    { value: "time", label: "On a schedule" },
    { value: "record.created", label: "When a row is added to a table" },
];

export interface ScheduleDraft {
    name: string;
    when: DraftWhen;
    /** For `record.created`: which table. */
    table: string;
    cron: string;
    timezone: string;
    target: "agent" | "workflow";
    agentName: string;
    workflowName: string;
    instruction: string;
    /** For `server`: which event, and what was typed for its arguments. */
    serverEvent: ServerEvent | null;
    eventArguments: Record<string, string>;
}

/** Something a new schedule could be pointed at. The name is what the request
 *  carries; the label is what a person picks. */
export interface TargetChoice {
    kind: "agent" | "workflow";
    name: string;
    label: string;
}

export function blankDraft(): ScheduleDraft {
    return {
        name: "", when: "time", table: "", cron: "0 9 * * 1-5", timezone: "", target: "agent", agentName: "", workflowName: "", instruction: "",
        serverEvent: null, eventArguments: {},
    };
}

/** The floor the platform enforces, from `schedule_minimum_interval_minutes`
 *  in `app/modules/schedule/config.py`. It is a deployment setting, so this is
 *  the default rather than the truth — the server is still the one that
 *  refuses, and its refusal is shown verbatim when it comes. */
export const MINIMUM_MINUTES = 15;

/** Everything wrong with a draft, keyed by field. Empty means send it.
 *
 *  This is the client half of rules the API also enforces; it exists so a
 *  person is told before the round trip, not instead of it. The one rule that
 *  is *only* enforceable server-side — "an agent with no standing instruction
 *  of its own must be told what to do" — depends on the resolved agent and is
 *  deliberately not guessed at here. It arrives as a 400.
 */
export function draftProblems(draft: ScheduleDraft): Record<string, string> {
    const wrong: Record<string, string> = {};
    if (!draft.name.trim()) wrong.name = "Give it a name. It is what this row will be called.";
    if (draft.when === "record.created" && !draft.table.trim()) wrong.table = "Pick the table to watch.";
    if (draft.when === "server") {
        const asks = draft.serverEvent?.asks ?? [];
        const missing = asks.filter((ask) => ask.required && !(draft.eventArguments[ask.name] ?? "").trim());
        const unfit = asks.map((ask) => argumentValue(ask, draft.eventArguments[ask.name] ?? "").problem).filter(Boolean);
        if (!draft.serverEvent) wrong.event = "Pick the event to listen for.";
        else if (missing.length) wrong.event = "Fill in " + missing.map((ask) => ask.name).join(", ") + ".";
        else if (unfit.length) wrong.event = unfit.join(" ");
        /* The server's event wakes an agent; a workflow listens to the app
           event its own start names, and refuses to be told another. */
        if (draft.target === "workflow") wrong.target = "An event from a connected server wakes an agent, not a workflow.";
    }
    const fields = draft.cron.trim().split(/\s+/).filter(Boolean);
    if (draft.when !== "time") {
        /* No cron to check: an event says when it fires. */
    } else if (!draft.cron.trim()) {
        wrong.cron = "A cron expression says when it fires.";
    } else if (fields.length !== 5) {
        wrong.cron = "Five fields: minute, hour, day of month, month, day of week. This has " + fields.length + ".";
    } else if (/^\*(\/1)?$/.test(fields[0])) {
        wrong.cron = "Every minute is refused — the platform's floor is one fire every " + MINIMUM_MINUTES + " minutes.";
    } else {
        const step = /^\*\/(\d+)$/.exec(fields[0]);
        if (step && Number(step[1]) < MINIMUM_MINUTES) {
            wrong.cron = "The platform's floor is one fire every " + MINIMUM_MINUTES + " minutes.";
        }
    }
    if (draft.target === "agent" && !draft.agentName.trim()) wrong.target = "Pick the agent this wakes.";
    if (draft.target === "workflow" && !draft.workflowName.trim()) wrong.target = "Pick the workflow this runs.";
    return wrong;
}

/** The POST body, in the shape `CreateScheduleRequest` takes.
 *
 *  Exactly one of `agent_name` / `workflow_name` — its `require_one_target_name`
 *  validator rejects both and neither — so the unused one is left off rather
 *  than sent as null, which would count as present.
 */
export function createRequest(draft: ScheduleDraft): Record<string, unknown> {
    const body: Record<string, unknown> = { name: draft.name.trim(), ...startOf(draft) };
    if (draft.when === "server" && draft.serverEvent) body.pod_connector = draft.serverEvent.podConnector;
    if (draft.target === "workflow") body.workflow_name = draft.workflowName.trim();
    else body.agent_name = draft.agentName.trim();
    if (draft.instruction.trim()) body.instruction = draft.instruction.trim();
    return body;
}

/** The schedule type and config a draft's "when" becomes. */
function startOf(draft: ScheduleDraft): { schedule_type: string; config: Record<string, unknown> } {
    if (draft.when === "server" && draft.serverEvent) {
        const args = Object.fromEntries(
            draft.serverEvent.asks.flatMap((ask) => {
                const { value } = argumentValue(ask, draft.eventArguments[ask.name] ?? "");
                return value === undefined ? [] : [[ask.name, value]];
            }),
        );
        return { schedule_type: "WEBHOOK", config: { source: MCP_SOURCE, event: draft.serverEvent.event, arguments: args } };
    }
    if (draft.when === "record.created") {
        return { schedule_type: "DATASTORE", config: { table_name: draft.table.trim(), operations: ["INSERT"] } };
    }
    const config: Record<string, unknown> = { cron: draft.cron.trim() };
    /* An absent `timezone` means UTC and stays absent: `resolve_zone` reads
       None as UTC, and writing "UTC" into the config would give every schedule
       a diff to no effect. */
    if (draft.timezone.trim()) config.timezone = draft.timezone.trim();
    return { schedule_type: "TIME", config };
}

/** A few cadences worth offering, each with the cron it actually produces.
 *
 *  Every label here is `describeCron` of its own expression, and a test holds
 *  that. It means the words in the picker are the same words the row will show
 *  afterwards — a picker whose "weekly" becomes "0 8 * * 1" in the list is the
 *  kind that teaches somebody not to trust the list. The cron field below the
 *  picker stays visible for the same reason, and every entry clears the
 *  platform's frequency floor.
 */
export const CADENCES: { label: string; cron: string }[] = [
    "0 9 * * 1-5",
    "0 7 * * *",
    "0 9 * * 1",
    "0 * * * *",
    "*/30 * * * *",
].map((cron) => ({ label: describeCron(cron), cron }));

/* ── one person's copy of somebody else's schedule ─────────────────── */

/** What a copy of this schedule would need from the person making it.
 *
 *  A schedule runs as whoever made it, so "get this for me" is a new schedule
 *  of your own with the same trigger and target. A table change needs no
 *  copy — it already runs as each row's owner. A webhook's copy names the same
 *  pod connector, and the connector decides whose account that is: yours for
 *  a per-member one, which the server asks you to connect if you have not. A
 *  webhook still missing its connector has nothing a copy could listen
 *  through. */
export type CopyNeed = "none" | "not-needed" | "impossible";

export function copyNeedOf(job: StandingJob): CopyNeed {
    if (job.broken || job.target.kind === "none" || !job.target.name) return "impossible";
    if (job.kind === "DATASTORE") return "not-needed";
    if (job.kind === "WEBHOOK") return job.needsSetup ? "impossible" : "none";
    if (job.kind === "TIME") return "none";
    return "impossible";
}

/** A name for a schedule nobody was asked to name. A schedule's name is its
 *  address and unique in the space, private ones included, so two people
 *  turning the same thing on each get their own. */
export function freshName(base: string): string {
    const slug = base.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "schedule";
    const tail = Array.from({ length: 6 }, () => Math.floor(Math.random() * 36).toString(36)).join("");
    return slug.slice(0, 200) + "_" + tail;
}

/** Whether its visibility may be flipped. One that runs for each member is for
 *  the pod for good, so it is never made private. */
export function canFlipSharing(job: StandingJob): boolean {
    return job.whose !== "PER_MEMBER" || job.visibility !== "POD";
}

/** The create request for your own copy — personal, so it is yours alone. */
export function copyRequest(job: StandingJob): Record<string, unknown> | null {
    if (copyNeedOf(job) !== "none") return null;
    const row = job.raw;
    const body: Record<string, unknown> = {
        name: freshName((text(row["name"]) || job.target.name) + "_copy"),
        schedule_type: job.kind,
        config: record(row["config"]),
        visibility: "PERSONAL",
    };
    if (job.target.kind === "workflow") body.workflow_name = job.target.name;
    else body.agent_name = job.target.name;
    if (job.instruction) body.instruction = job.instruction;
    /* A time schedule fires on the clock: there is no event for a filter to
       judge, and the server refuses one on a new time schedule. Older ones may
       still carry a filter that was never asked; it is not copied. */
    if (job.kind !== "TIME") {
        if (job.filter) body.filter_instruction = job.filter;
        const schema = row["filter_output_schema"];
        if (schema && typeof schema === "object") body.filter_output_schema = schema;
    }
    if (job.kind === "WEBHOOK" && job.podConnector) body.pod_connector = job.podConnector;
    if (job.kind === "WEBHOOK" && text(record(row["config"])["source"]) === MCP_SOURCE) {
        /* Subscribed afresh as you; the original's subscription id is not
           carried over. */
        body.config = Object.fromEntries(
            Object.entries(record(row["config"])).filter(([key]) => key !== "provider_trigger_id"),
        );
    } else if (job.kind === "WEBHOOK" && job.podConnector) {
        /* An agent's webhook names its trigger; a workflow's derives it and
           refuses to be told (`schedule_target_policy.py`). */
        if (job.target.kind === "agent") body.connector_trigger_id = text(row["connector_trigger_id"]);
        if (job.target.kind === "workflow") body.config = {};
    }
    return body;
}
