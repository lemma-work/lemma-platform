import test from "node:test";
import assert from "node:assert/strict";
import { FAILED_LOOK_MAX_MS, LOOK_MS, QUIET_LOOK_MS, keepLooking, type Look } from "../src/thread/file-watch.ts";

/** How often a page on screen asks whether its file was written elsewhere. */

const MINUTE = 60_000;

function clock(t: test.TestContext) {
    t.mock.timers.enable({ apis: ["setTimeout"] });
    return async (ms: number) => {
        for (let at = 0; at < ms; at += 500) {
            t.mock.timers.tick(500);
            for (let turn = 0; turn < 5; turn += 1) await Promise.resolve();
        }
    };
}

test("a file being written is looked at every few seconds, one left alone less often", async (t) => {
    const pass = clock(t);
    let looks = 0;
    let found: Look = "changed";
    const stop = keepLooking(async () => { looks += 1; return found; });
    await pass(MINUTE);
    assert.ok(looks >= 14 && looks <= 16, `${looks} looks a minute while it is written`);
    found = "same";
    await pass(4 * MINUTE);
    looks = 0;
    await pass(MINUTE);
    assert.ok(looks <= 5, `${looks} looks a minute once it is quiet`);
    /* Written again: seen within one quiet wait, then followed closely. */
    found = "changed";
    await pass(QUIET_LOOK_MS);
    looks = 0;
    await pass(MINUTE);
    assert.ok(looks >= 14);
    stop();
});

test("a file the server refuses, or does not answer for, is asked for about once a minute", async (t) => {
    const pass = clock(t);
    let looks = 0;
    let down = true;
    const stop = keepLooking(async () => { looks += 1; if (down) throw Object.assign(new Error("Not found"), { statusCode: 404 }); return "same"; });
    await pass(3 * MINUTE);
    looks = 0;
    await pass(3 * MINUTE);
    assert.ok(looks <= 3, `${looks} looks in three minutes`);
    down = false;
    await pass(FAILED_LOOK_MAX_MS);
    looks = 0;
    await pass(LOOK_MS * 3);
    assert.ok(looks >= 2, "back to its pace once it answers");
    stop();
});

test("the next look waits for the last one's answer, and leaving ends them", async (t) => {
    const pass = clock(t);
    let looks = 0;
    let answer: ((found: Look) => void) | null = null;
    const stop = keepLooking(() => { looks += 1; return new Promise((resolve) => { answer = resolve; }); });
    await pass(MINUTE);
    assert.equal(looks, 1);
    stop();
    answer!("same");
    await pass(MINUTE);
    assert.equal(looks, 1);
});
