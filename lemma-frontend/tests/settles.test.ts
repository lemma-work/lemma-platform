import test from "node:test";
import assert from "node:assert/strict";
import { settlesWithin } from "../src/computer/settles.ts";

test("a check that never settles is given up on, so Check again comes back", async () => {
    await assert.rejects(settlesWithin(new Promise(() => undefined), 20), /no answer within/);
});

test("a check that answers in time passes its answer through", async () => {
    assert.equal(await settlesWithin(Promise.resolve("ready"), 1_000), "ready");
});
