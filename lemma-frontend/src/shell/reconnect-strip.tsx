"use client";

import { useEffect, useRef, useState } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { apiUrl, hasApiUrl } from "@/session/client";
import { source } from "@/data";
import {
    CONNECTED,
    RECONNECTED_EVENT,
    afterProbe,
    healthAnswered,
    isTransportFailure,
    probeDelay,
    rereadDelay,
    suspect,
    type Connection,
} from "./connection";

/** How long "Back" stays once the page has been read again. */
const BACK_MS = 2_000;

/** How long a probe waits, as the SDK's own does. One that is never answered
 *  says the server is not there, and another is sent after it. */
const PROBE_TIMEOUT_MS = 10_000;

async function probe(): Promise<boolean> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS);
    try {
        const response = await fetch(apiUrl().replace(/\/$/, "") + "/health/live", {
            credentials: "omit",
            cache: "no-store",
            signal: controller.signal,
        });
        return healthAnswered(response.status);
    } catch {
        return false;
    } finally {
        clearTimeout(timer);
    }
}

/** Whether something on screen still failed for want of an answer after it
 *  was all read again: then the page is not up to date, and is not said to
 *  be. */
function stillUnanswered(cache: QueryClient): boolean {
    return cache.getQueryCache().findAll({ type: "active" })
        .some((query) => query.state.status === "error" && isTransportFailure(query.state.error));
}

/** The connection, said in one pill at the top of the page (design.md,
 *  "States").
 *
 *  Offline: the browser says it has no network, and what is on screen
 *  stays. Can't reach Lemma: the network is there but the API does not
 *  answer -- a deploy, a local server restarted from Server setup, a gateway
 *  down -- and the pill counts down to the next real probe, with Try now.
 *  Back: the server answered again, every query was read again, and only
 *  once that finished does it say the page is up to date, for a moment.
 *  `RECONNECTED_EVENT` tells views holding state of their own (a
 *  conversation's live run) to reload it. The decisions about when to look
 *  and how long to wait live in `connection.ts`; nothing polls while things
 *  work. */
export function ReconnectStrip() {
    const cache = useQueryClient();
    const [connection, setConnection] = useState<Connection>(CONNECTED);
    const enabled = source.label !== "sample" && hasApiUrl();
    /* The browser's own word on its network. */
    const [offline, setOffline] = useState(false);
    /* Something may have been missed -- the browser was offline, or the
       server did not answer -- so the recovery reads everything again. */
    const missed = useRef(false);
    /* When everything on the page was last read again. */
    const reread = useRef<number | null>(null);
    /* When the next probe goes, for the countdown; null while one is out. */
    const [nextAt, setNextAt] = useState<number | null>(null);
    const [now, setNow] = useState(0);
    /* A Try now press: the next probe goes at once. */
    const [asked, setAsked] = useState(0);
    const hurry = useRef(false);
    /* The server is being looked for because somebody asked: if it is there,
       the page is read again without the wait a recovery may have. */
    const pressed = useRef(false);
    const [back, setBack] = useState(false);

    /* Start looking only when something failed in transport, or the browser
       went offline and back. */
    useEffect(() => {
        if (!enabled) return;
        const look = () => {
            setBack(false);
            setConnection((was) => suspect(was));
        };
        const unsubscribe = cache.getQueryCache().subscribe((event) => {
            if (event.type !== "updated") return;
            const { state } = event.query;
            if (isTransportFailure(state.fetchFailureReason ?? state.error)) look();
        });
        const wentOffline = () => {
            missed.current = true;
            setBack(false);
            setOffline(true);
        };
        const cameBack = () => {
            setOffline(false);
            look();
        };
        if (typeof navigator !== "undefined" && navigator.onLine === false) wentOffline();
        window.addEventListener("offline", wentOffline);
        window.addEventListener("online", cameBack);
        return () => {
            unsubscribe();
            window.removeEventListener("offline", wentOffline);
            window.removeEventListener("online", cameBack);
        };
    }, [cache, enabled]);

    /* Probe on the backoff while the server is in doubt; not while offline,
       when no probe could answer. */
    useEffect(() => {
        if (!enabled || offline || connection.phase === "up") {
            setNextAt(null);
            return;
        }
        if (connection.phase === "down") {
            missed.current = true;
            setBack(false);
        }
        let cancelled = false;
        const delay = hurry.current ? 0 : probeDelay(connection);
        hurry.current = false;
        setNow(Date.now());
        setNextAt(Date.now() + delay);
        const timer = setTimeout(async () => {
            setNextAt(null);
            const answered = await probe();
            if (cancelled) return;
            if (!answered) pressed.current = false;
            setConnection((was) => afterProbe(was, answered).next);
        }, delay);
        return () => {
            cancelled = true;
            clearTimeout(timer);
        };
    }, [connection, enabled, offline, asked]);

    /* The server is there, and something was missed while it was not: read
       everything again. Gone again before that, and the recovery from that
       does it instead. */
    useEffect(() => {
        if (!enabled || offline || connection.phase !== "up" || !missed.current) return;
        const timer = setTimeout(async () => {
            missed.current = false;
            pressed.current = false;
            reread.current = Date.now();
            window.dispatchEvent(new Event(RECONNECTED_EVENT));
            await cache.invalidateQueries();
            /* Gone again while it was being read: the next recovery says so. */
            if (!missed.current && !stillUnanswered(cache)) setBack(true);
        }, pressed.current ? 0 : rereadDelay(reread.current, Date.now()));
        return () => clearTimeout(timer);
    }, [cache, connection, enabled, offline]);

    /* The countdown, a second at a time, only while it is shown. */
    useEffect(() => {
        if (nextAt === null) return;
        const timer = setInterval(() => setNow(Date.now()), 250);
        return () => clearInterval(timer);
    }, [nextAt]);

    useEffect(() => {
        if (!back) return;
        const timer = setTimeout(() => setBack(false), BACK_MS);
        return () => clearTimeout(timer);
    }, [back]);

    if (!enabled) return null;
    if (offline) {
        return (
            <div className="reconnect-strip" role="status" aria-live="polite">
                <i aria-hidden="true" />
                <span>You’re offline. What’s on screen stays; nothing new loads or sends until you’re back.</span>
            </div>
        );
    }
    if (connection.phase === "down") {
        const seconds = nextAt === null ? null : Math.max(1, Math.ceil((nextAt - now) / 1000));
        return (
            <div className="reconnect-strip" role="status" aria-live="polite">
                <i aria-hidden="true" />
                <span>
                    Can’t reach Lemma.{" "}
                    {seconds === null ? "Trying again…" : <>Trying again in <span className="reconnect-strip__n">{seconds}</span> s</>}
                </span>
                <button
                    type="button"
                    className="b b--s b--secondary"
                    disabled={nextAt === null}
                    onClick={() => {
                        hurry.current = true;
                        pressed.current = true;
                        setAsked((n) => n + 1);
                    }}
                >
                    Try now
                </button>
            </div>
        );
    }
    if (back) {
        return (
            <div className="reconnect-strip reconnect-strip--ok" role="status" aria-live="polite">
                <i aria-hidden="true" />
                <span>Back. Everything on this page is up to date.</span>
            </div>
        );
    }
    return null;
}
