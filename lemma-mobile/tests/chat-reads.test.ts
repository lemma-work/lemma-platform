import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ChatReads } from "../src/thread/chat-reads";

/** How often an open chat is read again without anybody pressing for it. */

const MINUTE = 60_000;
const ANSWER_MS = 200;

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); });

function chat(options: { given?: () => boolean; answerMs?: number; covered?: () => boolean } = {}) {
    let open = 0;
    let most = 0;
    const read = vi.fn(async (_started: boolean) => {
        most = Math.max(most, open += 1);
        await new Promise((done) => setTimeout(done, options.answerMs ?? ANSWER_MS));
        open -= 1;
        return options.given?.() ?? true;
    });
    const reads = new ChatReads({ read, covered: options.covered ?? (() => false) });
    return { reads, read, most: () => most };
}

describe("reads of an open chat", () => {
    it("answers a burst of events with one read, soon after the first", async () => {
        const { reads, read } = chat();
        for (let event = 0; event < 20; event += 1) reads.catchUp(event === 3);
        await vi.advanceTimersByTimeAsync(400);
        expect(read).toHaveBeenCalledTimes(1);
        /* A run seen to start in the burst is not lost to what came after. */
        expect(read).toHaveBeenCalledWith(true);
    });

    it("spaces them out while events never stop, and still reads", async () => {
        const { reads, read, most } = chat();
        for (let at = 0; at < MINUTE; at += 50) {
            reads.catchUp(false);
            await vi.advanceTimersByTimeAsync(50);
        }
        expect(read.mock.calls.length).toBeGreaterThan(20);
        expect(read.mock.calls.length).toBeLessThanOrEqual(36);
        expect(most()).toBe(1);
    });

    it("never polls over a read the server is slow to answer", async () => {
        const { reads, read, most } = chat({ answerMs: 40_000 });
        for (let turn = 0; turn < 8; turn += 1) {
            reads.poll();
            await vi.advanceTimersByTimeAsync(15_000);
        }
        expect(most()).toBe(1);
        expect(read.mock.calls.length).toBeLessThanOrEqual(3);
    });

    it("stops once the chat is refused, until the person asks again", async () => {
        let given = false;
        const { reads, read } = chat({ given: () => given });
        for (let turn = 0; turn < 8; turn += 1) {
            reads.poll();
            reads.catchUp(true);
            await vi.advanceTimersByTimeAsync(15_000);
        }
        expect(read.mock.calls.length).toBeLessThanOrEqual(1);
        given = true;
        reads.again();
        reads.poll();
        await vi.advanceTimersByTimeAsync(15_000);
        reads.poll();
        await vi.advanceTimersByTimeAsync(1_000);
        expect(read.mock.calls.length).toBe(3);
    });

    it("does not take a refusal still on its way for the answer to being asked again", async () => {
        let given = false;
        const { reads, read, most } = chat({ given: () => given });
        reads.poll();
        await vi.advanceTimersByTimeAsync(ANSWER_MS / 2);
        reads.again();
        await vi.advanceTimersByTimeAsync(5_000);
        given = true;
        reads.poll();
        await vi.advanceTimersByTimeAsync(1_000);
        expect(read).toHaveBeenCalledTimes(2);
        expect(most()).toBe(1);
    });

    it("does not hold the last chat's refusal against the next one", async () => {
        const { reads, read } = chat({ given: () => false });
        reads.poll();
        await vi.advanceTimersByTimeAsync(ANSWER_MS / 2);
        reads.stop();
        reads.again();
        await vi.advanceTimersByTimeAsync(5_000);
        reads.poll();
        await vi.advanceTimersByTimeAsync(1_000);
        expect(read).toHaveBeenCalledTimes(2);
    });

    it("reads nothing while a stream carries the chat, or once it is left", async () => {
        let streaming = true;
        const { reads, read } = chat({ covered: () => streaming });
        reads.catchUp(false);
        await vi.advanceTimersByTimeAsync(1_000);
        streaming = false;
        reads.catchUp(false);
        reads.stop();
        await vi.advanceTimersByTimeAsync(MINUTE);
        expect(read).not.toHaveBeenCalled();
    });
});
