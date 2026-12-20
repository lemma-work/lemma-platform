import type { AgentSurfaceResponse, SurfaceSetupResponse, AvailableSurfaceChannelsResponse, SurfaceUpdateRequest, ContactExportResponse } from "lemma-sdk";
import type { Contact, ContactReach, ContactsCap, NewWebWidget, OutreachSent, WebWidget, WidgetAnswer, WidgetDraft } from "./contacts";
import type { Audience, TableOpening } from "./public-rows";
import type { Connectable } from "./connectable";
import type { Connector, ConnectorAccount } from "./accounts";
import type { AskOutcome, Coverage, PodConnector, PodConnectorDraft, PodConnectorPatch } from "./pod-connectors";
import type { PodConnections } from "./pod-connections";
import type { AccountUsage, Grantee, InstallationImpact, PodAccount, PodAccountPatch, PodAccountVisibility } from "./pod-accounts";
import type { Install } from "@/connect/install";
import type { AgentDetail, AgentDraft, AgentGrant, AgentRow } from "./agents";
import type { Choice, Computer, Runtime, RuntimeTest } from "./runtimes";
import type { JoinPolicy, JoinRequest, OrgJoin } from "./joining";
import type { ScheduleDraft, ScheduleRun, ServerEvent, StandingJob, TargetChoice } from "@/schedule/schedules";

/** The shapes the app renders. Both sources produce exactly these, so which
 *  one is in front of you is a configuration detail rather than a rewrite. */

/** A Google provider: the Gemini API with an API key, or Vertex AI as a
 *  service account (its downloaded key file). Image models draw for the
 *  agents' generate_image tool and are never a chat model. */
export interface GoogleProviderKey {
    backend: "GEMINI_API" | "VERTEX_AI";
    serviceAccountJson?: string;
    /** Empty uses the key file's own project. */
    vertexProject?: string;
    vertexLocation?: string;
    /** Absent offers Google's current image model; empty offers none. */
    imageModels?: string[];
}

export type MemberKind = "person" | "teammate";

export interface Member {
    id: string;
    name: string;
    /** Their address, when the source knows it. Not the name: a person with a
     *  profile is called by it, and "is this me" has to be asked of something
     *  that does not change when they fill one in. */
    email?: string;
    initials: string;
    kind: MemberKind;
    role: string;
    /** What this member is allowed to do, in a person's words. */
    can: string;
    /** The role behind `can`, as the wire spells it (`POD_ADMIN`), for a
     *  picker that changes it. Absent where the source cannot say. */
    podRole?: string | null;
    iconUrl?: string | null;
    /** The account behind the membership — what a run or a schedule names as
     *  its owner (`user_id`), which is not the membership id above. */
    userId?: string;
}

/** Who answers in a pod. Its own name and face, not the product's. */
export interface Persona {
    name: string;
    initials: string;
    iconUrl: string | null;
}

/** Chosen in the panel before a conversation exists: the pane goes empty and
 *  the first message is what actually creates it. */
export const NEW_CONVERSATION = "new";

export interface Org {
    id: string;
    name: string;
    /** Its handle: one word, never renamed and never shared with another
     *  organization, which a link spelled in names starts with. Absent where
     *  the organization was only just made and not read back yet. */
    handle?: string;
}

/** An invitation addressed to the person signed in.
 *
 *  Sending one is `invitations.invite`, in `org/people.tsx`. Reading the ones
 *  addressed to *you* is this, and it is the half that decides what arrival
 *  looks like: without it, somebody who has already been invited signs in and
 *  is told to go and ask to be invited.
 *
 *  It can name a teammate as well as an organization, which is the part that
 *  matters on arrival: an invitation carrying `podName` says who you were
 *  brought in to work with, so a colleague lands on that teammate rather than
 *  on whichever one happens to sort first in somebody else's rail. */
export interface Invitation {
    id: string;
    orgId: string;
    orgName: string;
    /** The Lemma it names, when it names one. */
    podId: string | null;
    podName: string | null;
    podAbout: string | null;
    /** Who invited them to be, in the organization. */
    role: string;
}

/** A workspace about to be made.
 *
 *  `emailDomain` and the open join policy travel together and are set only for
 *  a company workspace on a domain the person plausibly owns — see
 *  `org/arrival.ts`, which refuses to pair them with a shared mailbox provider.
 *  Absent, the organization is invite-only.
 *
 *  `derived` is the backend's `resolve_name_conflicts`, whose own description
 *  names this exact use: a name the person did not type, where a 409 would be
 *  a dead end for somebody who never chose anything. */
export interface NewOrg {
    name: string;
    emailDomain?: string;
    derived?: boolean;
    /** A workspace of one: its first Lemma is its person's own, not one
     *  everyone who joins later is put in. */
    personal?: boolean;
}

/** What the way in asks of the server's first-workspace rule. */
export interface FirstWorkspaceWanted {
    /** Start their own organization even though their company's is open to
     *  them. It is then theirs alone, named after them. */
    ownOrganization?: boolean;
    /** False makes it theirs alone whatever their address says: on a local
     *  install nobody else can reach the server yet. */
    team?: boolean;
}

/** Where somebody's first organization left them. */
export interface FirstWorkspace {
    orgId: string;
    orgName: string;
    /** How they came in: invited, let in by their email domain, a new
     *  organization, or one they were already in. */
    entry: "existing" | "surface_join" | "invitation" | "domain_join" | "new_org";
    orgCreated: boolean;
    /** The Lemma to land in: the one they were invited to, else the one
     *  everyone in the organization shares. */
    podId: string | null;
    podName: string | null;
    /** The Lemma everyone in the organization shares, when it has one. */
    orgPodId: string | null;
    /** The email domain whose people may join the organization themselves. */
    openToDomain: string | null;
}

/** A channel this pod answers on. `mine` is whether the pod's own
 *  responder is the one behind it — a pod can carry surfaces bound to other
 *  agents, and saying "Lem is on Slack" when it is not would be a lie. */
export interface Surface {
    id: string;
    platform: string;
    name: string;
    mine: boolean;
    agentName: string;
    agentKey?: string;
    /** Where you actually reach it — a Telegram username, a WhatsApp number,
     *  an email address. The API calls this `reach.handle` and it is the same
     *  shape for every platform. */
    handle: string;
    email?: string;
    active: boolean;
    status?: string;
}

/** Public is one mark with two readers — "anyone with a Lemma account" on the
 *  Share sheet, and strangers in a group — so a group source's settings list
 *  it. */
export interface PublicReach {
    /** `path` is null for a file in somebody's personal files. */
    files: { name: string; path: string | null }[];
    tables: string[];
    /** More is Public than is listed. */
    more: boolean;
}

/** A guided setup in flight: Lemma's manager bot makes you a bot of your own.
 *
 *  It is a three-legged thing — start it here, finish it in Telegram, and come
 *  back — so it has to survive as state rather than as a promise. `launchUrl`
 *  is where the person goes; `setupId` is what we ask about afterwards. */
export interface GuidedSetup {
    setupId: string;
    /** Deep link that opens Telegram on Lemma's manager bot. */
    launchUrl: string;
    managerBot: string;
    status: string;
    /** Set once the bot exists. */
    botUsername?: string;
    /** Deep link to the finished bot — the "say hi" at the end. */
    botLaunchUrl?: string;
    expiresAt: string;
    error?: string;
}

/** An account authorisation in flight.
 *
 *  Same three legs as the guided bot setup: start here, authorise on the
 *  provider's own consent page, come back. `authorizeUrl` is empty when the
 *  deployment cannot start one, which is the only case that still has to send
 *  somebody to the settings app. */
export interface AccountConnect {
    authorizeUrl: string;
    /** Account ids that existed before this started — how a new one is
     *  recognised when it lands. */
    before: string[];
    authConfigId?: string;
}

/** A pod file, resolved far enough to put on screen. */
export interface FileContent {
    name: string;
    path: string;
    mime: string;
    size: number;
    /** How this app should draw it. */
    kind: "markdown" | "html" | "image" | "video" | "audio" | "pdf" | "text" | "binary";
    /** Set for markdown, text and inlined html. */
    text?: string;
    /** Why this is not drawn, when it is not. Only set on a file this app gave
     *  up on. It carries the actual reason because one fixed line — "Preview
     *  unavailable for this format" — answers every failure the same way: a
     *  readable format that was merely too big to inline then reads as a
     *  format nobody implemented, and sends people to the wrong code. */
    note?: string;

    /** Permanent authenticated deep link that opens this file in the Lemma
     *  frontend. Every file offers it, not only the ones drawn as a card —
     *  reading something inline is not the same as being able to leave with
     *  it. */
    appUrl?: string;
    /** Short-lived direct URL to the bytes. Expires. */
    rawUrl?: string;
}

export interface PodDetail {
    members: Member[];
    teammate: Persona;
    subtitle: string;
}

export interface Pod {
    id: string;
    orgId: string;
    name: string;
    /** The name as the server keeps it, which its address in names is
     *  spelled from; `name` is the same made readable ("SalesCRM" shows as
     *  "Sales CRM", and is still `salescrm` in a link). */
    storedName?: string;
    /** A pod may carry its own icon; without one it wears a generated orb. */
    iconUrl: string | null;
    /** What the teammate is for, in one line: the job it was hired with. The
     *  pod's `description`. Absent when nobody has written one. */
    description?: string;
    /** The agent that answers here. */
    teammate: Persona;
    /** "with Priya and you" — who is in here, said the way a person would. */
    subtitle: string;
    members: Member[];
    /** Set when something in here is waiting on a person. */
    waiting: string;
    /** When it was hired: the pod's `created_at`. Absent where the source
     *  does not say. */
    hiredAt?: string;
    /** Who hired it, as the account id (`user_id` on the pod). */
    hiredBy?: string;
    /** Everyone in the organization is in it, and everyone who joins later:
     *  the organization's own Lemma. */
    everyone?: boolean;
    /** The app it opens on, by name, when somebody chose one (`config.home_app`).
     *  Absent: it opens on its first app. */
    homeApp?: string;
}

/** Another teammate this one can ask. Through you: you are in both, so it asks
 *  as you, with your access there. Connected: that teammate let this one ask
 *  it, with nobody present, reading only what it shared. Often both. */
export interface AskablePod {
    id: string;
    name: string;
    iconUrl: string | null;
    description?: string;
    throughYou: boolean;
    connected: boolean;
}

/** What a connection lets the other teammate read, past what is Public. */
export interface LinkShare {
    kind: "table" | "folder";
    name: string;
}

/** Another teammate connected to this one: it can ask this one with nobody
 *  present, and read what was shared with it. */
export interface PodLink {
    podId: string;
    name: string;
    iconUrl: string | null;
    description?: string;
    /** Who connected it, and looks after it. */
    stewardName?: string;
    shared: LinkShare[];
}

/** Conversation is a tab like any other. It is always first, and it is the
 *  only one that carries a composer. */
/** `status` is the datastore's processing status for a file (PENDING,
 *  PROCESSING, COMPLETED, FAILED, …); absent for tables and sample rows. */
export interface LibraryItem {
    id: string; name: string; kind: "file" | "folder" | "table"; path: string; updated: string; detail: string; status?: string;
    /** The line a file was written with, when it was given one. `detail`
     *  falls back to the mime type; this never does. */
    description?: string;
    /** Who can open it: `PERSONAL`, `POD`, `RESTRICTED` or `PUBLIC`, as the
     *  datastore records it. Absent where the source does not say. */
    visibility?: string;
    /** A table with row-level security: everyone opens it, each sees only
     *  their own rows. */
    rls?: boolean;
    owner?: string | null;
}
export interface ResourcePage<T> { items: T[]; next?: string | null }

/** A link that works without a Lemma account.
 *
 *  Bounded on purpose, and the bounds are the product: the platform mints a
 *  short code, streams the bytes *through* the backend rather than redirecting
 *  to object storage, and stops serving once either bound is reached. That is
 *  what makes "share this outside the pod" something you can offer without
 *  handing over unbounded egress. Both are clamped server-side — three hours
 *  and fifty opens by default, a day and a hundred at the ceiling — so what
 *  comes back is the truth rather than what was asked for. */
export interface SharedLink {
    /** `{api}/public/s/{code}` — the bytes. */
    rawUrl: string;
    /** The same document, rendered, for a person rather than a browser. */
    readUrl: string;
    code: string;
    expiresAt: string;
    maxHits: number;
}

/** A view of the space's own contents, filtered by kind — and `about`, the
 *  teammate the space belongs to. */
export type SpaceView = "home" | "chats" | "all" | "pages" | "apps" | "tables" | "files" | "workflows" | "channels" | "contacts" | "about";

export type Tab =
    | { id: string; kind: "space"; label: string; view: SpaceView }
    /** One workflow run: every step, what it waits on, and where it went. */
    | { id: string; kind: "run"; label: string; runId: string }
    /** One channel: its timeline, its threads, and who is in it. */
    | { id: string; kind: "channel"; label: string; channelId: string }
    | { id: string; kind: "workflow"; label: string; name: string }
    /** One bot's page: who it is and your conversation with it. */
    | { id: string; kind: "bot"; label: string; name: string }
    /** A bot waiting on you to sign in to a site, opened beside the thread. */
    | { id: string; kind: "signin"; label: string; conversationId: string; toolCallId: string; host: string }
    | { id: "apps"; kind: "apps"; label: string }
    | { id: "library"; kind: "library"; label: string }
    | { id: string; kind: "table"; label: string; name: string }
    | { id: "conversation"; kind: "conversation"; label: string }
    | { id: string; kind: "app"; label: string; url: string; status: string; visibility?: string; updated?: string }
    | { id: "profile"; kind: "profile"; label: string }
    /** The agents behind this teammate: the one answering you, and the ones it
     *  hands work to. In the strip rather than opened on demand, because
     *  "which agents are in here" is a question about the pod itself — the
     *  same standing as its Library. */
    /** Opened on demand from the history panel, then it stays in the strip
     *  for that teammate the way an opened browser tab does. */
    | { id: "history"; kind: "history"; label: string }
    /** A file the agent showed, opened onto the stage. Same idea: you asked
     *  for it, so it stays until you close it. */
    /** `pane` is the id it was opened under, kept through a rename so the
     *  open editor is not rebuilt when its file moves. */
    | { id: string; kind: "file"; label: string; path: string; pane?: string }
    /** One row, on its own page — reached from its table or from search, and
     *  worth a tab because what it is attached to is worth navigating. */
    | { id: string; kind: "record"; label: string; table: string; recordId: string }
    /** The sandbox every teammate runs its shell in. It is the one view here
     *  that is not about this pod — the machine belongs to the person, not the
     *  teammate — but it opens on the folder the open conversation works in,
     *  which is what makes it worth reaching from beside that conversation. */
    | { id: "computer"; kind: "computer"; label: string };

/* ── conversation ──────────────────────────────────────────────────── */

/** A message as the API gives it. The sample source produces the same shape
 *  so both paths go through one parser. */
export interface Message {
    id?: string;
    role?: string;
    kind?: string;
    text?: string | null;
    tool_name?: string | null;
    tool_args?: unknown;
    /** What a TOOL_RETURN came back with. The decision on an approval lives
     *  here, which is the only way to know a pause has been answered. */
    tool_result?: unknown;
    /** Ties a TOOL_RETURN to its TOOL_CALL — and, for `request_approval`, it
     *  is also the approval id. See `thread/approval.ts`. */
    tool_call_id?: string | null;
    sequence?: number;
    created_at?: string;
    /** Who wrote it on a chat platform (`sender_display_name`), and whether
     *  it was a note to the bot alone (`private_note`). */
    metadata?: Record<string, unknown> | null;
}

/** One entry in a teammate's history. */
export interface ConversationRef {
    id: string;
    title: string;
    at: string;
    /** When it was last active, as the server said it: what a list that
     *  mixes chats with shared chats sorts by. Absent where the source has
     *  only the display time. */
    activityAt?: string | null;
    kind: string;
    /** The resource this conversation is bound to, if it is one a resource
     *  carries. Its front door is that resource, so the recent panel leaves it
     *  out — see `unbound`. */
    boundTo?: string | null;
    /** The bot answering it, by uuid — only on lists that span every bot. */
    agentId?: string | null;
    /** Where it came from — a channel, a schedule, a workflow run, a doc — as
     *  the backend recorded it on the conversation. */
    origin?: import("@/thread/conversation-origin").ConversationOrigin;
    /** The run state as the server last said it (`RUNNING`, `WAITING`, …). */
    status?: string | null;
    /** A question, an approval or a permission request in it is waiting on
     *  you. Not the same as WAITING: a run can wait on a timer, and an agent
     *  asking permission on your computer is still running. */
    waitingOnYou?: boolean;
    /** How many times it ran lately, when this stands for an automation's
     *  newest run and the source counted the rest (the organization's
     *  overview). Absent where each run is listed on its own. */
    runs?: number;
}

/** One page of a teammate's conversations, most recently active first.
 *  `next` is the server's opaque token for the page after, `null` at the end. */
export interface ConversationPage {
    items: ConversationRef[];
    next: string | null;
}

export interface Conversation {
    id: string | null;
    title: string;
    /** Newest run state, so the thread can say what is happening right now. */
    status: string | null;
    messages: Message[];
    /** Where it lives besides here — `surface_platform`, `channel_name`,
     *  `audience` — as the backend recorded it. */
    metadata?: Record<string, unknown> | null;
    /** The bot answering it, by uuid; absent for the space's own. */
    agentId?: string | null;
}

/* ── profile ───────────────────────────────────────────────────────── */

/** A standing arrangement: something this teammate does without being asked
 *  each time. It is the closest thing an agent has to a job, so the profile
 *  lists them where a person would list positions held. */
/** A GitHub repository a new chat can work in: the pod's `github` connector
 *  reaches it as you, and the organization's installation covers it. */
export interface ChatRepository {
    /** "owner/name", the value a new conversation is created with. */
    fullName: string;
    private: boolean;
}

/** The repositories a new chat can open in. `complete` is false when the
 *  installation covers more than are listed. */
export interface ChatRepositories {
    items: ChatRepository[];
    complete: boolean;
}

export interface Commitment {
    id: string;
    title: string;
    detail: string;
    /** "Every weekday at 09:00", "When mail arrives" — said in words. */
    cadence: string;
    since: string;
    active: boolean;
    last: string;
}

/** Something this teammate built and runs. */
export interface Project {
    id: string;
    name: string;
    description: string;
    status: string;
    /** The tab id in this pod, so the card can open it rather than leave. */
    tabId: string;
}

/** A capability, said the way a person would say it rather than the way the
 *  API spells it. `WORKSPACE_CLI` is not a skill; "works a computer" is. */
export interface Skill {
    id: string;
    label: string;
    blurb: string;
}

/** Everything the profile says about a teammate, and all of it comes from
 *  somewhere real — a pod's own description, its default agent's instruction
 *  and toolsets, its schedules, its apps. Nothing here is decoration with
 *  invented numbers behind it. */
export interface Profile {
    podId: string;
    name: string;
    iconUrl: string | null;
    /** The pod's description. Most pods have none, so the page composes a
     *  true sentence from what it does instead of leaving a hole. */
    headline: string;
    /** ISO, from the pod's own `created_at`. */
    joined: string;
    /** The default agent's instruction — the only long prose a pod writes
     *  about itself, so it is the About section. */
    about: string;
    skills: Skill[];
    /** What it is allowed to do without stopping to ask. */
    permits: string[];
    commitments: Commitment[];
    projects: Project[];
    /** Counted, not estimated; a zero is shown as a zero. */
    counts: { tables: number; functions: number; workflows: number };
    /** Failed reads must not be presented as empty resources or zero counts. */
    unavailable?: Array<"tools" | "schedules" | "apps" | "tables" | "functions" | "workflows">;
}

/* ── the seam ──────────────────────────────────────────────────────── */

export interface PodSource {
    /** Shown in the corner so it is never ambiguous what you are looking at. */
    label: string;
    listLibrary(podId: string, kind: "files" | "tables", directory: string, page?: string): Promise<ResourcePage<LibraryItem>>;
    /** Mint a public link to one document. Ask for a lifetime and a number of
     *  opens; the platform decides what it will actually allow. */
    shareFile(podId: string, path: string, options?: { expiresSeconds?: number; maxHits?: number }): Promise<SharedLink>;
    /** The public links to one document that still work, newest first. */
    fileLinks(podId: string, path: string): Promise<SharedLink[]>;
    /** Turn a public link off now. False when it was already dead. */
    revokeFileLink(podId: string, code: string): Promise<boolean>;
    tableColumns(podId: string, name: string): Promise<{ name: string; system?: boolean }[]>;
    /** How many rows the table actually has, or `null` when it will not say.
     *
     *  Rows arrive fifty at a time, so nothing else on screen can tell "twenty-six
     *  tasks" from "the first twenty-six of four thousand" — and those want
     *  opposite screens. Asked once, up front, so the view can settle on a shape
     *  before anybody is reading it rather than rearranging underneath them. */
    tableCount(podId: string, name: string): Promise<number | null>;
    /** One row, by whatever the table calls its key. */
    tableRecord(podId: string, name: string, id: string): Promise<Record<string, unknown> | null>;
    /** A table's shape, including what its columns point at. */
    tableShape(podId: string, name: string): Promise<unknown>;
    /** Every table's shape, because what points *here* is declared over there. */
    tableShapes(podId: string): Promise<unknown[]>;
    /** Rows of `table` whose `column` holds this id. */
    referencing(podId: string, table: string, column: string, id: string, limit: number): Promise<Record<string, unknown>[]>;
    tableRows(podId: string, name: string, page?: string): Promise<ResourcePage<Record<string, unknown>>>;
    /** Run one read-only SELECT inside this pod's datastore.
     *
     *  `truncated` is not decoration. The row cap cuts a result short without
     *  saying so anywhere in the rows themselves, and a capped answer read as
     *  a complete one is a wrong number said out loud. */
    runQuery(podId: string, sql: string): Promise<{ items: Record<string, unknown>[]; truncated: boolean }>;
    listOrgs(): Promise<Org[]>;
    /** Invitations addressed to the person signed in, still open. */
    myInvitations(): Promise<Invitation[]>;
    /** Take one up. The organization appears in `listOrgs` afterwards. */
    acceptInvitation(invitationId: string): Promise<void>;
    /** Turn one down. Nobody is added, and it stops being offered. */
    declineInvitation(invitationId: string): Promise<void>;
    /** Organizations this person's email domain is allowed to let itself into.
     *  Empty is the common answer and not an error. */
    suggestedOrgs(): Promise<Org[]>;
    joinOrg(orgId: string): Promise<void>;
    createOrg(wanted: NewOrg): Promise<Org>;
    listPods(orgId: string): Promise<Pod[]>;
    /** The other teammates this one can ask: through you, or connected. */
    askablePods(podId: string): Promise<AskablePod[]>;
    /** The teammates connected to this one, which can ask it. */
    podLinks(podId: string): Promise<PodLink[]>;
    /** Let another teammate ask this one, reading what is shared. Connecting
     *  again replaces what is shared. */
    connectPod(podId: string, askingPodId: string, shares: LinkShare[]): Promise<void>;
    disconnectPod(podId: string, askingPodId: string): Promise<void>;
    getPod(podId: string): Promise<Pod | null>;
    /** The id of the Lemma a link spelled in names means (`/l/{handle}/{word}`),
     *  or null where it names none the reader may learn of. The server tells
     *  a name only to somebody who could already see that Lemma or walk in. */
    findPodByName(orgHandle: string, word: string): Promise<string | null>;
    listTabs(podId: string): Promise<Tab[]>;
    createPod(orgId: string, name: string, description?: string): Promise<Pod>;
    /** Set (or clear) a teammate's face. An emoji, a URL, or the
     *  `lemma-identity:N` sentinel that picks which generated creature. */
    setPodIcon(podId: string, iconUrl: string | null): Promise<void>;
    /** Change a teammate's name.
     *
     *  The pod's name *is* the name — the rail, the header, the badge, the
     *  masthead and the address a surface answers on all read it — so there
     *  is one of these rather than a display name laid over a real one that
     *  people would then find in an error message. */
    renamePod(podId: string, name: string): Promise<void>;
    /** Change the one line that says what a teammate is for. The pod's
     *  `description`, which hiring fills with the job it was given. */
    describePod(podId: string, description: string): Promise<void>;
    /** Choose the app a Lemma opens on, by its name; `null` hands it back to
     *  its first app. Needs the right to change the Lemma (`pod.update`). */
    setHomeApp(podId: string, app: string | null): Promise<void>;
    /** Delete a teammate. A soft delete on the server: the pod stops being
     *  listed or reachable, its schedules are disarmed, it leaves every channel
     *  it answered on, and its email address and pooled number are released.
     *  Repeating it is safe — a second call reports the same success. */
    deletePod(podId: string): Promise<void>;
    /** Put a picture somewhere the platform will serve it, and hand back the
     *  URL to store in `icon_url`. */
    uploadIcon(file: File): Promise<string>;
    /** Who is in a teammate and who answers there. Fetched only for the one
     *  you are looking at — doing it for the whole list cost 22 requests
     *  before the sidebar could draw. */
    getPodDetail(podId: string, podName: string, podIcon?: string | null): Promise<PodDetail>;
    listSurfaces(podId: string): Promise<Surface[]>;
    /** Every platform this pod could be reached on, and what each would cost
     *  to set up. Read before anything is clicked — see `connectable.ts`. */
    listConnectable(podId: string): Promise<Connectable[]>;
    getSurface(podId: string, name: string): Promise<AgentSurfaceResponse>;
    surfaceSetup(podId: string, name: string): Promise<SurfaceSetupResponse>;
    surfaceChannels(podId: string, name: string): Promise<AvailableSurfaceChannelsResponse>;
    updateSurface(podId: string, name: string, patch: SurfaceUpdateRequest): Promise<void>;
    /** The people the space's bots answer who are not in it, newest first. */
    listContacts(podId: string): Promise<Contact[]>;
    renameContact(podId: string, contactId: string, name: string | null): Promise<Contact>;
    /** Forget a contact: their handles and every conversation with them. */
    forgetContact(podId: string, contactId: string): Promise<void>;
    /** What the space holds about a contact, as the API gives it, to hand over. */
    exportContact(podId: string, contactId: string): Promise<ContactExportResponse>;
    /** Write to a contact first, on one of their handles: email any time,
     *  WhatsApp within a day of their last message there. The line goes in
     *  their channel, at that handle's place, and is sent from there. The
     *  same `clientMessageId` is the same line. */
    followUpContact(podId: string, contactId: string, message: string, handle: { kind: string; value: string }, clientMessageId: string): Promise<OutreachSent>;
    listWidgets(podId: string): Promise<WebWidget[]>;
    createWidget(podId: string, draft: WidgetDraft): Promise<NewWebWidget>;
    updateWidget(podId: string, widgetId: string, change: { answer?: WidgetAnswer; origins?: string[] }): Promise<WebWidget>;
    /** A new signing secret, shown this once. */
    /** A new signing secret for a widget; tokens signed with the old one stop working. */
    reissueWidget(podId: string, widgetId: string): Promise<string>;
    deleteWidget(podId: string, widgetId: string): Promise<void>;
    /** Who outside the space may add rows to a table, and which columns could be open. */
    tableOpening(podId: string, table: string): Promise<TableOpening>;
    /** Let people outside add rows to a table — the rows a form adds. */
    openTable(podId: string, table: string, audience: Audience, columns: string[]): Promise<TableOpening>;
    closeTable(podId: string, table: string): Promise<void>;
    /** The space's tables and functions, with which ones contacts can reach. */
    contactReach(podId: string): Promise<ContactReach>;
    /** Turning it on needs `columns`: what a contact may read of their own rows. */
    setTableContactOwned(podId: string, table: string, on: boolean, columns?: string[]): Promise<void>;
    setFunctionContactsInvoke(podId: string, fn: string, on: boolean): Promise<void>;
    /** What answering contacts may cost the organization a month. */
    contactsCap(orgId: string): Promise<ContactsCap>;
    setContactsCap(orgId: string, limit: number | null): Promise<ContactsCap>;
    createSurfaceAccount(orgId: string, entry: Connectable, credentials: Record<string, unknown>): Promise<string>;
    /** The one-click path: a Lemma-run identity answers, with no account of
     *  yours. Returns the surface, which already carries the address. */
    connectSystem(podId: string, platform: string): Promise<Surface>;
    /** Everything a teammate in this organization could run on: the provider
     *  keys it has bought, and the coding agents added off paired computers.
     *  Archived ones come too — the ledger hides them behind a toggle rather
     *  than pretending they were deleted. */
    listRuntimes(orgId: string): Promise<Runtime[]>;
    /** One runtime with what the list leaves out: for a coding agent, the
     *  options its computer publishes now, per model. `null` when it is gone
     *  or not this person's to read. */
    getRuntime(orgId: string, runtimeId: string): Promise<Runtime | null>;
    /** What this organization would run on if nobody chose — the catalog's
     *  own default, so "inherit" can say what it inherits. */
    defaultRuntime(orgId: string): Promise<Choice | null>;
    /** The model an owner chose for every teammate that names none, or
     *  `null` when nobody has. Only an organization-wide key can be it. */
    organizationDefault(orgId: string): Promise<Choice | null>;
    /** Choose it, or with `null` stop choosing. Owners and editors only. */
    setOrganizationDefault(orgId: string, choice: Choice | null): Promise<void>;
    /** Ask a saved provider for its models and send its default model one
     *  short message. */
    testRuntime(orgId: string, runtimeId: string): Promise<RuntimeTest>;
    /** The computers this person has paired, each with the coding agents it
     *  found on itself. Pairing happens in the Lemma desktop app; this app
     *  reads what that produced. */
    listComputers(): Promise<Computer[]>;
    /** Buy-your-own: a base URL and a key, and the models it serves. */
    addProviderKey(orgId: string, key: {
        protocol: "openai" | "anthropic" | "google";
        name: string;
        baseUrl: string;
        /** The Gemini API's key; empty for Vertex AI, which signs in with
         *  `google.serviceAccountJson` instead. */
        apiKey: string;
        models: string[];
        /** Google only: which host, and for Vertex AI how it signs in. */
        google?: GoogleProviderKey;
        /** The models on an OpenAI-compatible route that read images. Its
         *  `/models` list rarely says, and without this the backend treats
         *  every one as text-only. Ignored for Anthropic, whose models all
         *  do. */
        visionModels?: string[];
    }): Promise<void>;
    /** Make a coding agent on a paired computer pickable. Bound to the live
     *  harness, so the computer has to be awake and the agent ready. */
    addLocalAgent(orgId: string, harnessId: string, agent: {
        name: string;
        /** Empty leaves it unpinned: the agent runs its own default. */
        model: string;
        /** Effort, permission mode and the rest, keyed as the agent
         *  published them. Empty keeps whatever that computer has. */
        selections: Record<string, string>;
        shared: boolean;
    }): Promise<void>;
    /** Change a coding agent's model or options after it was added. Takes
     *  only the fields that changed — see `agentSettingsChanges` — because
     *  either one makes the backend check with that computer. */
    updateLocalAgent(orgId: string, runtimeId: string, changes: {
        default_model_name?: string | null;
        config_selections?: Record<string, string>;
    }): Promise<void>;
    /** Retire one. Not a delete — history stays readable, and it can come
     *  back. */
    archiveRuntime(orgId: string, runtimeId: string): Promise<void>;
    restoreRuntime(orgId: string, runtimeId: string): Promise<void>;
    /** What this teammate runs on when nothing more specific says otherwise.
     *  `null` means it has never been told, and inherits. */
    getPodRuntime(podId: string): Promise<Choice | null>;
    setPodRuntime(podId: string, choice: Choice | null): Promise<void>;
    /** The model one conversation was pinned to, or `null` when it runs on
     *  whatever the teammate and the organization resolve. Stored on the
     *  conversation's own `agent_runtime`, which is the runtime a run copies. */
    getConversationRuntime(podId: string, conversationId: string): Promise<Choice | null>;
    /** The GitHub repositories a new chat in this pod can work in. Refused
     *  when the pod has no `github` connector your sandbox may use. */
    listChatRepositories(podId: string): Promise<ChatRepositories>;
    /** Pin this conversation to one model; `null` hands it back to the
     *  default. Nothing else about the conversation changes. */
    setConversationRuntime(podId: string, conversationId: string, choice: Choice | null): Promise<void>;
    /** Who may add themselves to this teammate without anybody letting them.
     *  A pod that has never been told answers `"invited"`, which is what the
     *  platform does with an unset policy. */
    getPodJoin(podId: string): Promise<JoinPolicy>;
    setPodJoin(podId: string, policy: JoinPolicy): Promise<void>;
    /** Whether the signed-in person has already knocked on this Lemma's
     *  door, so a second visit says "waiting" instead of offering the ask
     *  again — or "declined", when the last ask was turned down. Null when
     *  they have never asked, or took it back. */
    myJoinRequest(podId: string): Promise<JoinRequest | null>;
    /** Take back your own pending ask. */
    withdrawJoinRequest(podId: string): Promise<JoinRequest>;
    /** Knock. What this becomes is the pod's own policy and not this app's
     *  call: a door already open to the asker admits them on the spot and
     *  answers `approved`, a shut one answers `pending` and emails whoever
     *  runs the pod. It is also the only call that can tell a teammate who is
     *  not yours from one that does not exist — the platform answers 404 for
     *  the second and a real request for the first, deliberately, because the
     *  alternative leaves the one route into a pod open only to people already
     *  inside it. */
    askToJoin(podId: string): Promise<JoinRequest>;
    /** Who is waiting at this Lemma's door, for whoever runs it. */
    listJoinRequests(podId: string): Promise<JoinRequest[]>;
    /** Let somebody in, as `role` (a pod role, `POD_USER` when not said).
     *  The asker is emailed either way the answer goes. */
    admitToPod(podId: string, requestId: string, role?: string): Promise<JoinRequest>;
    /** Turn somebody down. */
    declineJoinRequest(podId: string, requestId: string): Promise<JoinRequest>;
    /** And the same question one level up. An organization that has never been
     *  told answers `"invited"` — and so does one set to admit an email domain
     *  without having been given one, because that rule admits nobody. */
    getOrgJoin(orgId: string): Promise<OrgJoin>;
    setOrgJoin(orgId: string, join: OrgJoin): Promise<void>;
    /** Every connector this deployment catalogues. */
    listConnectors(): Promise<Connector[]>;
    /** The organization's connected accounts, across every connector. */
    listAccounts(orgId: string): Promise<ConnectorAccount[]>;
    /** Forget an account. Anything pinned to it stops working, so the UI
     *  confirms first. */
    disconnectAccount(orgId: string, accountId: string): Promise<void>;
    /** Every surface the signed-in person can see, across every pod they
     *  belong to. One call, and the only way this app can learn that another
     *  teammate already answers on a platform — the surfaces list is
     *  per-pod, and the available-surfaces catalog reports the shared-identity
     *  claim but says nothing about a connected account's. */
    listMySurfaces(): Promise<{ platform: string; podId: string; name: string }[]>;
    /** The Slack app manifest for a bot that answers as this teammate alone.
     *  One Slack app is one bot user, so the name is set here or not at all. */
    slackManifest(agentName: string): Promise<Record<string, unknown>>;
    /** Slack workspaces where Lemma may create a teammate's app itself, one
     *  per configuration token the organization saved. Empty until someone
     *  saves one, and always empty for someone who may not manage the
     *  organization's connectors (`canManage` false). */
    slackAppWorkspaces(podId: string): Promise<SlackAppWorkspaces>;
    /** Save the refresh token of a Slack app configuration token. Lemma
     *  rotates it at once, so a wrong paste fails here, not later. */
    saveSlackConfigurationToken(podId: string, refreshToken: string): Promise<SlackAppWorkspace>;
    /** Create this teammate's own Slack app; the server names it. Returns the
     *  install to authorise, which is the one step left. The same key, or the
     *  same teammate and workspace before it is authorised, answers with the
     *  same app rather than making another. */
    createSlackApp(podId: string, teamId: string, idempotencyKey: string): Promise<{ appId: string; authConfigId: string }>;
    /** Slack workspaces Lemma's own app manages for this pod's organization. */
    slackManagedWorkspaces(podId: string): Promise<SlackManagedWorkspace[]>;
    /** Make Lemma's own app the manager of the workspace this account
     *  authorised it in. */
    bindSlackManager(podId: string, accountId: string): Promise<SlackManagedWorkspace>;
    /** Start Sign in with Slack, to prove the signed-in person is the Slack
     *  user their App Home's link was for. Returns Slack's page to open. */
    startSlackSignIn(link: SlackPersonLink): Promise<string>;
    /** Whether Lemma's own Slack app is set up on this server, so "Add to
     *  Slack" can work. Asked before anybody is given an organization for it. */
    slackInstallAvailable(): Promise<boolean>;
    /** Somebody's first organization and the Lemma they land in, by the
     *  server's one rule for every way in: invitations accepted, then their
     *  company's organization if it is open to their email domain, else a new
     *  one with a Lemma everyone in it shares. Idempotent: asked again, it
     *  answers with what is already there. */
    ensureFirstWorkspace(wanted?: FirstWorkspaceWanted): Promise<FirstWorkspace>;
    /** Slack's consent page for Lemma's own app, for "Add to Slack" into
     *  this organization. */
    startSlackInstall(orgId: string): Promise<string>;
    /** Register an app the organization made itself, so its credentials are
     *  what the authorisation runs against. Returns the auth config to
     *  authorise. */
    addCustomApp(
        orgId: string,
        connectorId: string,
        name: string,
        config: Record<string, unknown>,
        kind?: string,
    ): Promise<string>;
    /** Begin authorising an account with the provider. Finishing happens on
     *  their consent page, and the account appears here afterwards.
     *  `returnTo` is the path inside this app the provider's tab comes back to.
     *  `connectionFields` carries what the sign-in cannot — Shopify's store
     *  `subdomain` — for the few connectors that declare any. `configSource`
     *  asks for an install of that kind when none is named: Lemma's own app,
     *  where an organization's own app of the same connector would not do.
     *  `podId` is the Lemma it was started from: when the sign-in finishes,
     *  the server adds the app to that Lemma and the new account as the
     *  person's own there (the connect request's `pod_id`). */
    startAccount(
        orgId: string, connectorId: string, authConfigId?: string, returnTo?: string,
        connectionFields?: Record<string, unknown>, configSource?: "SYSTEM_DEFAULT" | "ORG_CUSTOM", podId?: string,
    ): Promise<AccountConnect>;
    /** The account this authorisation produced, once it exists and is usable.
     *  Empty until then. */
    findAccount(orgId: string, connectorId: string, before: string[], authConfigId?: string): Promise<string>;
    /** The connectors this pod declares, by slug: whose account each runs as
     *  and whether it can run at all. */
    listPodConnectors(podId: string): Promise<PodConnector[]>;
    /** The apps this Lemma uses, one row each, judged for whoever asks:
     *  whose account a call runs as, and where they stand with it. Read-only;
     *  `GET /pods/{pod_id}/connections`. */
    podConnections(podId: string): Promise<PodConnections>;
    /** Ask GitHub again what my GitHub account reaches, past what was last
     *  heard: after installing the App, or after an admin acted on GitHub. */
    checkGithubAccount(orgId: string, accountId: string): Promise<void>;
    /** Which of the App's installations my GitHub account works through,
     *  when it can reach several. */
    pickGithubInstallation(orgId: string, accountId: string, installationId: string): Promise<void>;
    /** Put a surface on one of the pod's SHARED connectors, by slug — the one
     *  account it answers as, for everyone. */
    connectPodConnector(podId: string, platform: string, podConnector: string): Promise<Surface>;
    /** Put a surface on an account the signed-in person just authorised or
     *  typed in for it: shared into the pod as a SHARED connector (theirs to
     *  share, and connecting it here is the asking), then bound by that slug. */
    connectOwnAccount(podId: string, platform: string, accountId: string): Promise<Surface>;
    /** Declare a connector in this pod. `pod.connector.manage`. */
    addPodConnector(podId: string, draft: PodConnectorDraft): Promise<PodConnector>;
    /** Change one: its mode, the shared account it runs as, whether members
     *  are asked to connect, its purpose. */
    changePodConnector(podId: string, slug: string, patch: PodConnectorPatch): Promise<PodConnector>;
    removePodConnector(podId: string, slug: string): Promise<void>;
    /** Ask the members a per-member connector is waiting on to connect: a
     *  line each in their own channel, once a day at most. `userIds` asks only
     *  those. `pod.connector.manage`. */
    askMembersToConnect(podId: string, slug: string, userIds?: string[]): Promise<AskOutcome>;
    /** Who of the members allowed to use a required per-member connector has
     *  connected, and who it is waiting on. `pod.connector.manage` only (it
     *  refuses anyone else); listings no longer carry it. */
    podConnectorCoverage(podId: string, slug: string): Promise<Coverage>;
    /** The accounts in use here that I may see: mine, and everyone's shared
     *  ones. */
    listPodAccounts(podId: string): Promise<PodAccount[]>;
    /** Put one of my own accounts in this pod, for my calls alone unless I
     *  share it. */
    addPodAccount(podId: string, accountId: string, visibility?: PodAccountVisibility, shareWith?: Grantee[]): Promise<PodAccount>;
    /** Share, withdraw, or pin as my default here — the owner's acts. */
    changePodAccount(podId: string, podAccountId: string, patch: PodAccountPatch): Promise<PodAccount>;
    /** Take an account out of the pod: its owner, or an editor. */
    removePodAccount(podId: string, podAccountId: string): Promise<void>;
    /** Use my account for everyone in the pod as <slug>, in one request the
     *  server checks in full first: my account is shared with the pod if it
     *  was mine alone, and the SHARED connector <slug> pointed at it or
     *  declared — or, refused, nothing changes. Owner and
     *  `pod.connector.manage`. Returns the connector as saved. */
    shareAccountAs(podId: string, podAccountId: string, slug: string, purpose?: string): Promise<PodConnector>;
    /** Every pod one of my accounts is in, and what runs as it there. */
    accountUsage(accountId: string): Promise<AccountUsage[]>;
    /** What removing an installation would stop. Installation managers only. */
    installationImpact(orgId: string, authConfigId: string): Promise<InstallationImpact>;
    /** The organization's installations, which a pod connector is declared on. */
    listInstallations(orgId: string): Promise<Install[]>;
    /** The org-level permissions I hold in this organization. */
    orgActions(orgId: string): Promise<string[]>;
    /** The pod-level permissions I hold in this pod. */
    podActions(podId: string): Promise<string[]>;
    /** Replace an agent's grants, returning them as saved. */
    setAgentGrants(podId: string, name: string, grants: AgentGrant[]): Promise<AgentGrant[]>;
    /** Begin the guided path. Finishing happens in Telegram. */
    startGuided(podId: string, platform: string): Promise<GuidedSetup>;
    /** Has the guided setup finished? */
    checkGuided(podId: string, setupId: string): Promise<GuidedSetup>;
    /** Stop answering here. Frees the account, and the org's system claim. */
    disconnect(podId: string, surfaceName: string): Promise<void>;
    downloadFile(podId: string, path: string): Promise<Blob>;
    readFile(podId: string, path: string): Promise<FileContent>;
    /** The file's link in Lemma. `readFile` leaves it out for text it reads
     *  inline, so this is asked only by what offers the link. */
    fileAppUrl(podId: string, path: string): Promise<string | null>;
    /** Write a text file back, replacing what is there.
     *
     *  The whole file every time, because that is what the editor has: it
     *  holds a document as a tree, not as a diff against the bytes it was
     *  handed. Only markdown reaches this today — see `editableKind` in
     *  `thread/document-save.ts` for why the other text formats do not.
     */
    writeFile(podId: string, path: string, text: string): Promise<void>;
    /** Make a new text file, and refuse — with a 409 — if one is already
     *  there. `writeFile` replaces; a new page must never replace. */
    createFile(podId: string, path: string, text: string): Promise<void>;
    /** Move a file or folder. 409 when `to` is taken, 404 when `from` is gone. */
    renameFile(podId: string, from: string, to: string): Promise<void>;
    /** A signed URL the widget iframe can load. The serve route is
     *  authenticated and injects the runtime config the widget's browser SDK
     *  needs, which inline HTML in an iframe can never have. */
    widgetEmbedUrl(podId: string, conversationId: string, toolCallId: string): Promise<string>;
    /** The first page — what the sidebar, the rail and search want. */
    listConversations(podId: string): Promise<ConversationRef[]>;
    /** Any page, for the one place that shows every conversation. `search`
     *  keeps titles containing it (case-insensitive), matched by the server so
     *  it reaches conversations no page has loaded yet. */
    /** `everyone`: conversations with every bot here, not only the space's
     *  own — the full list rather than the sidebar's. */
    listConversationsPage(podId: string, cursor?: string | null, search?: string, everyone?: boolean): Promise<ConversationPage>;
    /** The call threads hanging off one conversation.
     *
     *  A call runs in a conversation of its own, parented to whatever was
     *  open. The default listing does not return children, which is right for
     *  it — they are not things you start, they are things that happened
     *  inside something you started — so they are asked for by parent, and
     *  only for the thread being read. */
    listCallThreads(podId: string, parentId: string): Promise<ConversationRef[]>;
    getConversation(podId: string, teammate?: Persona, conversationId?: string | null): Promise<Conversation>;
    /** The about-me page: who this teammate is, what it is standing on. */
    getProfile(podId: string): Promise<Profile>;
    /** Every agent in this pod, the one that answers you included. The list
     *  shape is lean by design — no instruction, no runtime, no schemas — so
     *  opening one costs `getAgent`. */
    listAgents(podId: string): Promise<AgentRow[]>;
    getAgent(podId: string, name: string): Promise<AgentDetail>;
    /** PATCH, sending only what changed. Returns the agent as saved, because
     *  the response carries a re-projected `allowed_actions` and the screen
     *  should redraw off that rather than off what it sent. */
    updateAgent(podId: string, name: string, before: AgentDraft, after: AgentDraft): Promise<AgentDetail>;
    /** Gone, along with every channel it answered on. */
    deleteAgent(podId: string, name: string): Promise<void>;
    /** The standing work: everything this teammate does without being asked.
     *
     *  Richer than `Profile.commitments`, which is the one-line version the
     *  profile header counts. This carries what fires each one, what it runs,
     *  and whether the last fire worked — the fields the profile threw away. */
    listSchedules(podId: string): Promise<StandingJob[]>;
    /** Recent firings of one schedule, newest first. `skipped: false` (the
     *  default) leaves out the events the schedule's filter skipped, which on a
     *  busy webhook would otherwise crowd out every real firing; `true` lists
     *  only those. */
    listScheduleRuns(podId: string, scheduleId: string, options?: { skipped?: boolean }): Promise<ScheduleRun[]>;
    /** Pause or resume. One PATCH, and resuming clears the failure count the
     *  breaker was holding — see `is_explicit_reactivation` in the schedule
     *  service — so the row is re-read from what comes back. */
    setScheduleActive(podId: string, scheduleId: string, active: boolean): Promise<StandingJob>;
    /** Turn a per-member schedule on or off for the caller alone. Everyone
     *  else's enrolment is theirs and stays as it is. */
    setMyEnrolment(podId: string, scheduleId: string, on: boolean): Promise<void>;
    /** Run a failed firing again, with the event it originally carried. */
    retryScheduleRun(podId: string, scheduleId: string, runId: string): Promise<ScheduleRun>;
    /** Start one run of a time schedule now, outside its timing, as the
     *  person asking. Held to the schedule's daily ceiling and how many runs
     *  it may have at once, like any firing. */
    runScheduleNow(podId: string, scheduleId: string): Promise<ScheduleRun>;
    createSchedule(podId: string, draft: ScheduleDraft): Promise<StandingJob>;
    /** What a new schedule could wake: this pod's agents and its workflows. */
    scheduleTargets(podId: string): Promise<TargetChoice[]>;
    /** Events on the MCP servers the caller connected, from the pod's event
     *  catalog — what else a new schedule could start on. */
    serverEvents(podId: string): Promise<ServerEvent[]>;
    /** `into` is a conversation id, `null` for the one already open, or
     *  NEW_CONVERSATION to start a fresh one with this first message. */
    send(podId: string, text: string, teammate?: Persona, into?: string | null): Promise<Conversation>;
}

/** A Slack workspace Lemma can create apps in. */
export interface SlackAppWorkspace {
    teamId: string;
    teamName: string | null;
    /** Slack refused the saved token, or Lemma can no longer read it. */
    needsNewToken: boolean;
}

/** What the reader may do about Slack apps here, and where. */
export interface SlackAppWorkspaces {
    canManage: boolean;
    workspaces: SlackAppWorkspace[];
}

/** A Slack workspace Lemma's own app manages. */
export interface SlackManagedWorkspace {
    teamId: string;
    teamName: string | null;
}

/** Whom the "Connect your Lemma account" link from Slack was shown to. It
 *  proves nothing by itself: Sign in with Slack does. */
export interface SlackPersonLink {
    teamId: string;
    slackUserId: string;
}
