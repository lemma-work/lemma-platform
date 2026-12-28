/** The reads of an open chat that nobody pressed for: the poll while the live
 *  socket is down, and the look after something happened in it elsewhere.
 *
 *  One at a time, with a pause after each, however many events ask; and none
 *  once the server has said the chat is not there, until `again`. */

/** Events come in bursts; one read answers them all. */
export const SETTLE_MS = 300;
/** The least time from one read's answer to the next read. */
export const APART_MS = 1_500;

export interface ChatReadsDeps {
    /** Reads the chat, and follows its run. `started` is that a run was seen
     *  to start. Answers false once the server refused it. */
    read: (started: boolean) => Promise<boolean>;
    /** Whether something else is keeping the chat up to date. */
    covered: () => boolean;
}

export class ChatReads {
    private timer: ReturnType<typeof setTimeout> | null = null;
    private reading = false;
    private refused = false;
    private started = false;
    private asked = false;
    private answeredAt = Number.NEGATIVE_INFINITY;
    /** Which asking this is: what is still to come of one before, about
     *  another chat or from before the person asked again, says nothing now. */
    private asking = 0;

    constructor(private readonly deps: ChatReadsDeps) {}

    /** The poll's turn: left out while a read is on its way. */
    poll(): void {
        if (!this.reading && !this.timer) this.ask(false, 0);
    }

    /** Something happened in the chat. */
    catchUp(started: boolean): void {
        this.ask(started, SETTLE_MS);
    }

    /** The person asked for it, or it is another chat: refusals are forgotten. */
    again(): void {
        this.asking += 1;
        this.refused = false;
    }

    stop(): void {
        this.asking += 1;
        if (this.timer) clearTimeout(this.timer);
        this.timer = null;
        this.asked = false;
        this.started = false;
    }

    private ask(started: boolean, settleMs: number): void {
        if (this.refused) return;
        this.asked = true;
        this.started ||= started;
        if (this.reading || this.timer) return;
        const wait = Math.max(settleMs, this.answeredAt + APART_MS - Date.now());
        this.timer = setTimeout(() => void this.run(), wait);
    }

    private async run(): Promise<void> {
        this.timer = null;
        const started = this.started;
        this.asked = false;
        this.started = false;
        if (this.deps.covered()) return;
        this.reading = true;
        const asking = this.asking;
        try {
            const given = await this.deps.read(started);
            if (asking === this.asking) this.refused = !given;
        } catch {
            /* What is on screen is what the server last said. */
        } finally {
            this.reading = false;
            this.answeredAt = Date.now();
        }
        if (this.asked) this.ask(this.started, SETTLE_MS);
    }
}
