import { useEffect, useState, type RefObject } from "react";
import { TRANSPORT_RELOAD_MS } from "./stuck-run";

/** The longest wait before reading again, and how long nothing has to have
 *  failed for the next failure to be waited out from the start. */
export const TRANSPORT_RELOAD_MAX_MS = 60_000;

/** Reads a conversation again after its requests failed in transport.
 *
 *  Failures arrive in numbers -- the conversation and its messages are two
 *  requests, and a re-read that fails reports both -- so a re-read for each
 *  would double them for as long as the network was gone. They would then keep
 *  it gone: enough copies of a transcript at once hold each other past the
 *  request timeout on a slow link, and every one of those is a failure too.
 *  So one re-read is waited for at a time, however much failed, and each waits
 *  longer than the last. Nor does one asked for at once join another on its
 *  way: it comes straight after.
 *
 *  Getting through is not what brings the wait back down, since a re-read can
 *  succeed and the stream it opens fail, over and over: a quiet spell is. */
export class TransportReload {
    private readonly read: () => Promise<void>;
    private timer: ReturnType<typeof setTimeout> | null = null;
    private mounted = false;
    private reading = false;
    private askedWhileReading = false;
    private failedWhileReading = false;
    private attempt = 0;
    private lastReadAt = 0;

    constructor(read: () => Promise<void>) {
        this.read = read;
    }

    start(): void {
        this.mounted = true;
    }

    /** The view is going: nothing more is read for it. */
    stop(): void {
        this.mounted = false;
        this.cancel();
    }

    /** A request failed in transport. */
    failed(): void {
        if (this.reading) this.failedWhileReading = true;
        else this.schedule();
    }

    /** Read again at once: the server is back, or the person asked. */
    async now(): Promise<void> {
        if (!this.mounted) return;
        this.cancel();
        if (this.reading) {
            this.askedWhileReading = true;
            return;
        }
        this.reading = true;
        try {
            await this.read();
        } finally {
            this.reading = false;
            this.lastReadAt = Date.now();
            const asked = this.askedWhileReading;
            const failed = this.failedWhileReading;
            this.askedWhileReading = false;
            this.failedWhileReading = false;
            if (asked) void this.now();
            else if (failed) this.schedule();
        }
    }

    private schedule(): void {
        if (!this.mounted || this.timer !== null) return;
        if (Date.now() - this.lastReadAt >= TRANSPORT_RELOAD_MAX_MS) this.attempt = 0;
        const wait = Math.min(TRANSPORT_RELOAD_MS * 2 ** this.attempt, TRANSPORT_RELOAD_MAX_MS);
        this.attempt += 1;
        this.timer = setTimeout(() => {
            this.timer = null;
            void this.now();
        }, wait);
    }

    private cancel(): void {
        if (this.timer !== null) clearTimeout(this.timer);
        this.timer = null;
    }
}

/** A `TransportReload` for as long as the view is mounted. The read is taken
 *  through a ref because the session that does it is made with an `onError`
 *  that already needs this. */
export function useTransportReload(read: RefObject<() => Promise<void>>): TransportReload {
    const [reload] = useState(() => new TransportReload(() => read.current()));
    useEffect(() => {
        reload.start();
        return () => reload.stop();
    }, [reload]);
    return reload;
}
