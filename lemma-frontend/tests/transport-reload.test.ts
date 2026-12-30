import test, { mock } from "node:test";
import assert from "node:assert/strict";
import { TransportReload, TRANSPORT_RELOAD_MAX_MS } from "../src/thread/transport-reload.ts";
import { TRANSPORT_RELOAD_MS } from "../src/thread/stuck-run.ts";

const settle = () => new Promise<void>((resolve) => { setImmediate(resolve); });

/** A re-read whose requests fail as `fails` says, each taking `takesMs`. */
async function reloading(options: { takesMs?: number; fails: () => boolean }, run: (view: {
    reload: TransportReload;
    /** When each re-read began, from the start. */
    began: number[];
    advance: (ms: number) => Promise<void>;
}) => Promise<void>) {
    mock.timers.enable({ apis: ["setTimeout", "Date"], now: 1_000_000 });
    const began: number[] = [];
    const wait = () => new Promise<void>((resolve) => { setTimeout(resolve, options.takesMs ?? 0); });
    const reload: TransportReload = new TransportReload(async () => {
        began.push(Date.now() - 1_000_000);
        /* The conversation, then its messages: a failure each. */
        for (let request = 0; request < 2; request += 1) {
            await wait();
            if (options.fails()) reload.failed();
        }
    });
    reload.start();
    try {
        await run({
            reload,
            began,
            advance: async (ms) => {
                for (let gone = 0; gone < ms; gone += 500) { mock.timers.tick(500); await settle(); }
            },
        });
    } finally {
        reload.stop();
        mock.timers.reset();
    }
}

test("however many requests fail together, one re-read is waited for", async () => {
    await reloading({ fails: () => false }, async ({ reload, began, advance }) => {
        for (let request = 0; request < 50; request += 1) reload.failed();
        await advance(TRANSPORT_RELOAD_MAX_MS * 2);
        assert.deepEqual(began, [TRANSPORT_RELOAD_MS]);
    });
});

test("each re-read that fails is waited out longer than the last, up to a limit", async () => {
    await reloading({ fails: () => true }, async ({ reload, began, advance }) => {
        reload.failed();
        await advance(10 * 60_000);
        const waits = began.slice(1).map((at, index) => at - began[index]);
        assert.ok(waits.every((wait, index) => index === 0 || wait >= waits[index - 1]));
        assert.ok(waits.at(-1)! >= TRANSPORT_RELOAD_MAX_MS);
        assert.ok(began.length <= 15, `${began.length} re-reads in ten minutes`);
    });
});

test("a link too slow to answer in time never has two re-reads on it", async () => {
    let reading = 0;
    let most = 0;
    mock.timers.enable({ apis: ["setTimeout", "Date"], now: 1_000_000 });
    const reload: TransportReload = new TransportReload(async () => {
        reading += 1;
        most = Math.max(most, reading);
        for (let request = 0; request < 2; request += 1) {
            await new Promise<void>((resolve) => { setTimeout(resolve, 30_000); });
            reload.failed();
        }
        reading -= 1;
    });
    reload.start();
    try {
        reload.failed();
        for (let gone = 0; gone < 10 * 60_000; gone += 500) { mock.timers.tick(500); await settle(); }
        assert.equal(most, 1);
    } finally {
        reload.stop();
        mock.timers.reset();
    }
});

test("getting through does not shorten the wait while the stream after it keeps failing", async () => {
    await reloading({ fails: () => false }, async ({ reload, began, advance }) => {
        for (let round = 0; round < 6; round += 1) {
            reload.failed();
            const before = began.length;
            while (began.length === before) await advance(500);
        }
        assert.ok(began.at(-1)! - began.at(-2)! >= TRANSPORT_RELOAD_MAX_MS);
    });
});

test("after a quiet spell a failure is read past as quickly as the first", async () => {
    await reloading({ fails: () => false }, async ({ reload, began, advance }) => {
        for (let round = 0; round < 4; round += 1) {
            reload.failed();
            const before = began.length;
            while (began.length === before) await advance(500);
        }
        /* The last re-read is still going: the spell is counted from its end. */
        await advance(1_000 + TRANSPORT_RELOAD_MAX_MS);
        const from = Date.now() - 1_000_000;
        reload.failed();
        await advance(TRANSPORT_RELOAD_MS);
        assert.equal(began.at(-1)! - from, TRANSPORT_RELOAD_MS);
    });
});

test("asked for, it reads at once, and in place of the wait", async () => {
    await reloading({ fails: () => false }, async ({ reload, began, advance }) => {
        reload.failed();
        void reload.now();
        assert.deepEqual(began, [0]);
        await advance(TRANSPORT_RELOAD_MAX_MS);
        assert.equal(began.length, 1);
    });
});

test("asked for while a read is on its way, it is read once more straight after, not alongside", async () => {
    await reloading({ takesMs: 5_000, fails: () => false }, async ({ reload, began, advance }) => {
        void reload.now();
        await advance(1_000);
        for (let ask = 0; ask < 5; ask += 1) void reload.now();
        await advance(8_000);
        assert.deepEqual(began, [0]);
        await advance(TRANSPORT_RELOAD_MAX_MS);
        assert.deepEqual(began, [0, 10_000]);
    });
});

test("nothing is read for a view that has gone", async () => {
    await reloading({ fails: () => true }, async ({ reload, began, advance }) => {
        reload.failed();
        reload.stop();
        reload.failed();
        void reload.now();
        await advance(TRANSPORT_RELOAD_MAX_MS * 2);
        assert.equal(began.length, 0);
    });
});
