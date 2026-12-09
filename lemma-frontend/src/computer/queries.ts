import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { lemma } from "@/session/client";
import { live } from "@/usage/queries";
import { useEffect, useRef } from "react";
import { startupProgress } from "./startup";
import { MAX_READ_BYTES, MAX_TEXT_BYTES, viewerFor, type BrowserState, type Listing } from "./machine";
import { wholeFileFrom, type Slice } from "./whole-file";
import { openExternalWhenReady } from "@/desktop/open-external";
import { settlesWithin } from "./settles";

export function useWorkspaceStatus(enabled: boolean) {
    const cache = useQueryClient();
    const result = useQuery({
        queryKey: ["computer", "status"],
        queryFn: () => lemma().machines.startup("me"),
        enabled: live() && enabled,
        /* Quickly while it is coming up, slowly otherwise -- unavailable
           included: on Desktop that is this Mac's Agent Host not connected
           yet, which a relaunch or a wake from sleep fixes by itself. */
        refetchInterval: (query) => startupProgress(query.state.data) ? 3_000 : 15_000,
        refetchOnWindowFocus: true,
        retry: false,
    });
    const previous = useRef<string | undefined>(undefined);
    const state = result.data?.state;
    useEffect(() => {
        if (state === "ready" && previous.current && previous.current !== "ready") {
            void cache.invalidateQueries({ queryKey: ["computer", "files"] });
            void cache.invalidateQueries({ queryKey: ["computer", "browser"] });
        }
        previous.current = state;
    }, [state, cache]);
    return result;
}

/** Reading the computer without starting it.
 *
 *  Everything here is the person's own default machine, `me`, under
 *  `/machines/me`. The paths are written out once here rather than through the
 *  SDK's `machines` namespace because these hooks want the raw shapes in
 *  `machine.ts` and, for file bodies, the whole `Response`.
 *
 *  One rule runs through the whole file and it is a cost rule, not a
 *  correctness one: **looking must not start a machine.** A paused sandbox is
 *  released after fifteen idle minutes, so a pane that woke one on render
 *  would hold compute for as long as somebody left the tab open. The listing
 *  route takes `wake` and defaults it off, answering `sleeping: true` instead;
 *  the browser status route never provisions at all. Everything that does cost
 *  something — reading a file, opening the browser — is behind a click.
 */

/** One directory of your own sandbox, ambient by default.
 *
 *  `path` is nullable, and null is the important case: it means *the server's
 *  own default*, which is the only way to open this pane without first
 *  guessing a root. The reply carries `home_root` and `workspace_root`, so one
 *  request both lists a directory and says where the machine keeps things —
 *  and a client that asks for nothing cannot ask for the wrong thing.
 *
 *  `wake` is a one-way door within a session: once somebody has asked for the
 *  machine to start, asking again with it off would answer `sleeping` about a
 *  machine that is plainly running, so the caller keeps it on.
 *
 *  Paged, because a workspace holding a `node_modules` is the ordinary case
 *  and the route stops at a thousand entries. Unpaged, a directory with more
 *  than that is a dead end: the rest can be counted and never reached.
 */
export function useFiles(path: string | null, wake: boolean, enabled = true) {
    return useInfiniteQuery({
        queryKey: ["computer", "files", path ?? "", wake],
        initialPageParam: undefined as string | undefined,
        queryFn: ({ pageParam }) => lemma().request<Listing>("GET", "/machines/me/files", {
            params: { path: path ?? undefined, wake: wake || undefined, after: pageParam },
        }),
        /* The server's cursor, in the server's order. The view sorts folders
           to the top for reading and must not sort this. */
        getNextPageParam: (page) => page.next_after || undefined,
        enabled: live() && enabled,
        /* An agent writing into this directory changes it under the reader,
           but a listing costs the server a round trip into the sandbox, so
           this refreshes when somebody comes back to it rather than on a
           timer nobody is watching. */
        staleTime: 5_000,
        refetchOnWindowFocus: true,
        retry: false,
    });
}

const BROWSER_CHECK_MS = 20_000;

/** Whether there is a browser to watch. Never starts anything. */
export function useBrowser(enabled: boolean) {
    return useQuery({
        queryKey: ["computer", "browser"],
        queryFn: async () => {
            /* Bounded body and all: the client lets go of its timeout, and of
               any signal it was given, once the headers arrive, and a check
               that never settles holds "Check again" disabled for good. */
            const found = await settlesWithin(
                lemma().request<{ state?: string; detail?: string | null }>("GET", "/machines/me/browser"),
                BROWSER_CHECK_MS,
            );
            /* With the server's sentence, which is what an `unsupported`
               answer has to say to anybody. */
            return { state: (found?.state ?? "unavailable") as BrowserState, detail: found?.detail ?? null };
        },
        enabled: live() && enabled,
        staleTime: 15_000,
        refetchOnWindowFocus: true,
        retry: false,
    });
}

export interface FileBody {
    blob: Blob;
    /** Decoded, or null when this is an image or past the reading ceiling. */
    text: string | null;
    tooLarge: boolean;
    sizeBytes: number;
}

/** One slice of a file, or all of it the server will give at once.
 *
 *  Through `streamResponse` rather than `request`, and that is not a style choice: the
 *  route answers `application/octet-stream`, which `request` hands back as
 *  `response.text()` — a UTF-8 decode that silently replaces every byte a PNG
 *  is made of. The stream gives a real body, so one path serves text, images
 *  and the download alike, and no part of this has to touch a credential to do
 *  it.
 */
async function slice(path: string, options: { length?: number }): Promise<Blob> {
    return (await sliceWithStatus(path, options)).blob;
}

/** The same read, with the status it came back with — which is how a ranged
 *  read knows it got the slice it asked for. See `whole-file.ts`. */
async function sliceWithStatus(path: string, options: { length?: number; range?: { start: number; end: number } }): Promise<Slice> {
    const response = await lemma().streamResponse("/machines/me/files:content", {
        method: "GET",
        params: { path, length: options.length },
        headers: options.range ? { Range: `bytes=${options.range.start}-${options.range.end}` } : undefined,
    });
    return {
        blob: await response.blob(),
        status: response.status,
        contentRange: response.headers.get("Content-Range"),
    };
}

export function useFileBody(path: string | null) {
    const viewer = viewerFor(path?.split("/").pop() ?? "");
    return useQuery({
        queryKey: ["computer", "file", path ?? ""],
        queryFn: async (): Promise<FileBody> => {
            if (viewer === "image") {
                /* Exactly the ceiling, not one past it: the route validates
                   `length` against its own maximum and answers 422 for asking
                   over. So a full slice is the signal there may be more, and
                   an image that lands exactly on it is offered rather than
                   drawn — a rare file shown as a download beats a common one
                   shown torn. */
                const whole = await slice(path!, { length: MAX_READ_BYTES });
                const cut = whole.size >= MAX_READ_BYTES;
                return { blob: whole, text: null, tooLarge: cut, sizeBytes: whole.size };
            }
            const blob = await slice(path!, { length: MAX_TEXT_BYTES + 1 });
            if (blob.size > MAX_TEXT_BYTES) return { blob, text: null, tooLarge: true, sizeBytes: blob.size };
            return { blob, text: await blob.text(), tooLarge: false, sizeBytes: blob.size };
        },
        enabled: live() && Boolean(path),
        staleTime: 30_000,
        retry: false,
    });
}

/** One file's own line from the listing, asked for directly.
 *
 *  What this is for is the *size*, and the size matters because the body this
 *  pane holds is capped: a 200 MB log and a 1 MB one both come back as a
 *  megabyte of blob, so the blob cannot say how big the file is. It said so
 *  anyway, and reported every large file as exactly the size of the ceiling.
 *
 *  A stat rather than the listing entry that led here, because the listing is
 *  a snapshot and the interesting files are the ones an agent is still
 *  writing.
 */
export function useFileStat(path: string | null) {
    return useQuery({
        queryKey: ["computer", "stat", path ?? ""],
        queryFn: () => lemma().request<{ size_bytes: number }>(
            "GET", "/machines/me/files:stat", { params: { path: path! } },
        ),
        enabled: live() && Boolean(path),
        staleTime: 30_000,
        retry: false,
    });
}

export function wholeFile(path: string, sizeBytes = 0): Promise<Blob> {
    return wholeFileFrom(range => sliceWithStatus(path, { range }), sizeBytes);
}

/** A signed, expiring URL onto the sandbox's own browser.
 *
 *  It opens in a tab rather than a frame because the proxy sends
 *  `frame-ancestors` naming the platform's own origins and not this app's — a
 *  leaked signed link must not be drivable from somebody else's page, and this
 *  app is on the wrong side of that line. A refused frame would have looked
 *  like a broken pane.
 *
 *  Unlike everything else here it provisions: asking for the browser is asking
 *  for the machine.
 */
export function useBrowserAccess() {
    return useMutation({
        mutationFn: () => lemma().request<{ url: string; expires_at: string }>(
            "POST", "/machines/me/browser:access", { body: { ttl_seconds: 1800 } },
        ),
    });
}

/** The same browser, in a tab, for where this pane cannot carry it.
 *
 *  A top-level page is not a framed one, so the proxy's `frame-ancestors` has
 *  nothing to say about it — which makes this the one route to the display
 *  that still works when the socket is refused.
 *
 *  The grant takes a round trip and a provision to come back, by which time
 *  the click is long over — so the tab has to be claimed inside the click and
 *  pointed later, which `openExternalWhenReady` does (and does differently in
 *  the desktop app, which refuses a blank window).
 */
export function useOpenBrowserTab() {
    const access = useBrowserAccess();
    const open = () => {
        /* Failure is already on `access`, which is what `failed` reads. */
        void openExternalWhenReady(access.mutateAsync().then((grant) => grant.url), "the browser").catch(() => undefined);
    };
    return { open, busy: access.isPending, failed: access.isError };
}

/** Put the machine's screen at one of the presets (`presets.ts`).
 *
 *  Asked once, when somebody picks a preset or a driving pane connects — never
 *  because the pane changed shape, which only rescales the picture locally.
 *  `viewer` names the pane, so the machine can hold the size for whoever is
 *  driving and tell a second driver who has it.
 *
 *  A refusal is not an error for the person: they keep the screen they had.
 *  The route answers `{size: null, reason}` rather than a status code, and
 *  the reason is a sentence the toolbar shows.
 */
export function useBrowserResize() {
    return useMutation({
        mutationFn: (size: { width: number; height: number; viewer: string }) =>
            lemma().request<{ size: string | null; reason?: string | null }>(
                "POST", "/machines/me/browser:display", { body: size },
            ),
    });
}

/** What the screen's toolbar shows: transport, density, the display's size
 *  and who holds it, who is watching, and whether the agent is driving.
 *  Refreshed while somebody is looking; never starts anything. */
export interface BrowserDetails {
    state: BrowserState;
    transport?: "vnc" | "webrtc" | "auto" | null;
    density?: number | null;
    size?: string | null;
    presets?: Record<string, string> | null;
    lease?: string | null;
    watching?: { viewer: string; mode: string; transport: string }[];
    agent_driving?: boolean;
}

export function useBrowserDetails(enabled: boolean) {
    return useQuery({
        queryKey: ["computer", "browser", "details"],
        queryFn: async () => {
            const found = await lemma().request<Partial<BrowserDetails>>("GET", "/machines/me/browser");
            return { ...found, state: (found?.state ?? "unavailable") as BrowserState } as BrowserDetails;
        },
        enabled: live() && enabled,
        refetchInterval: 10_000,
        retry: false,
    });
}

export interface BrowserTab { id: string; title: string; url: string }

export type BrowserCommand =
    | { command: "navigate"; url: string }
    | { command: "back" | "forward" | "reload" | "tabs" }
    | { command: "activate" | "close"; target: string };

/** One toolbar command — back, forward, reload, go, tabs — and the tabs after it. */
export function useBrowserCommand() {
    return useMutation({
        mutationFn: (action: BrowserCommand) =>
            lemma().request<{ tabs: BrowserTab[] }>("POST", "/machines/me/browser:command", { body: { action } }),
    });
}

/** How a viewing session went, said once when it ends (`beacon.ts`). */
export function sendStreamBeacon(beacon: Record<string, unknown>): void {
    void lemma().request("POST", "/machines/me/browser:beacon", { body: beacon }).catch(() => undefined);
}

/** Where the browser signing in to `origin` actually is.
 *
 *  Polled, because VNC is pixels rather than events: there is nothing on the
 *  wire to react to the way a navigation message would be. It is the only
 *  thing that can answer "which site am I about to type my password into"
 *  while a sign-in redirects through an identity provider and back.
 */
export function useCurrentPage(origin: string | null, enabled: boolean) {
    return useQuery({
        queryKey: ["computer", "page", origin ?? ""],
        queryFn: async () => {
            const found = await lemma().request<{ url: string | null }>(
                "GET", "/machines/me/browser/current-page-url", { params: { origin: origin! } },
            );
            return found?.url ?? null;
        },
        enabled: live() && enabled && Boolean(origin),
        refetchInterval: 1_500,
        staleTime: 0,
        retry: false,
    });
}

/** What a sign-in link is asking for, addressed by the pause it is for.
 *
 *  The conversation and tool call are a lookup, not a credential: the server
 *  resolves both against the caller's own session, so a forwarded link answers
 *  exactly as an invented one does.
 */
export interface PendingSignIn {
    tool_call_id: string;
    origin: string;
    /** What the agent is doing, in its own words, to show the person. */
    reason: string;
}

export function usePendingSignIn(conversationId: string | null, toolCallId: string | null) {
    return useQuery({
        queryKey: ["computer", "sign-in", conversationId ?? "", toolCallId ?? ""],
        queryFn: () => lemma().request<PendingSignIn>(
            "GET",
            "/web-logins/sign-ins/" + encodeURIComponent(conversationId!) + "/" + encodeURIComponent(toolCallId!),
        ),
        enabled: live() && Boolean(conversationId && toolCallId),
        retry: false,
    });
}

export interface SignInOutcome {
    origin: string;
    signed_in: boolean;
    /** Whether the site stopped asking for a login straight afterwards.
     *  Reported, not enforced — the check is a guess, and the person has
     *  already done what was asked. */
    working: boolean;
}

/** Say whether you signed in, so the waiting run can carry on.
 *
 *  **This is the only route back to the paused run.** Nothing detects a
 *  completed login on its own, so a surface that shows the browser without
 *  this lets somebody sign in and leaves the agent waiting for ever. One call
 *  for both answers because it is one answer, and nothing is stored: the
 *  browser holds the session, so finishing is the person finishing.
 */
export function useAnswerSignIn(conversationId: string | null, toolCallId: string | null) {
    const cache = useQueryClient();
    return useMutation({
        mutationFn: (signedIn: boolean) => lemma().request<SignInOutcome>(
            "POST",
            "/web-logins/sign-ins/" + encodeURIComponent(conversationId!) + "/"
                + encodeURIComponent(toolCallId!) + "/answer",
            { body: { signed_in: signedIn } },
        ),
        /* The transcript is where the answered card lives, and the list of
           sites has just gained one. Neither refetches on its own. */
        onSuccess: () => {
            void cache.invalidateQueries({ queryKey: ["computer", "logins"] });
            void cache.invalidateQueries({ queryKey: ["conversation"] });
        },
    });
}

/** One site the sandbox's browser is signed in to. */
export interface WebLogin {
    /** The site, as a person would name it — grouped by registrable domain, so
     *  a host and its API are one login rather than two. */
    site: string;
    cookie_count: number;
    /** When the soonest of them lapses. Null when they are all session
     *  cookies, which is the closest a browser gets to "no idea". */
    expires: string | null;
    /** Whether somebody answered "yes, I signed in" for this site. `false`
     *  means "nobody said so", not "no session". */
    signed_in: boolean;
}

/** The sites your sandbox's browser is signed in to.
 *
 *  Read from the browser every time rather than from a table: it keeps its own
 *  profile, so what it holds is the only true answer. Nothing here returns a
 *  secret, and that is structural rather than a promise — cookie values never
 *  leave the sandbox.
 *
 *  Not paged: this is what one browser is holding, not a table that grows.
 *  `wake` is off until somebody asks, because opening a pane should not be
 *  what starts a computer.
 */
export function useWebLogins(wake: boolean, enabled: boolean) {
    return useQuery({
        queryKey: ["computer", "logins", wake],
        queryFn: () => lemma().request<{ items?: WebLogin[]; sleeping?: boolean }>(
            "GET", "/web-logins", { params: { wake: wake || undefined } },
        ),
        enabled: live() && enabled,
        staleTime: 10_000,
        retry: false,
    });
}

/** Sign the browser out of a site.
 *
 *  Really signs it out, which is why it needs the machine running and says so
 *  rather than reporting a success it did not achieve.
 */
export function useForgetWebLogin() {
    const cache = useQueryClient();
    return useMutation({
        mutationFn: (origin: string) => lemma().request<{ site: string; forgotten: boolean }>(
            "DELETE", "/web-logins", { params: { origin } },
        ),
        /* Both keys: forgetting is done from the woken list, and the sleeping
           one is what renders on the next visit. */
        onSuccess: () => { void cache.invalidateQueries({ queryKey: ["computer", "logins"] }); },
    });
}

export function useConversationDirectory(podId: string, conversationId: string | null) {
    return useQuery({
        queryKey: ["computer", "cwd", podId, conversationId ?? ""],
        queryFn: async () => {
            const found = await lemma(podId).conversations.get(conversationId!, { pod_id: podId });
            const cwd = (found as { workspace_cwd?: string } | null)?.workspace_cwd;
            return typeof cwd === "string" && cwd.startsWith("/") ? cwd : null;
        },
        enabled: live() && Boolean(conversationId),
        staleTime: 5 * 60_000,
        retry: false,
    });
}
