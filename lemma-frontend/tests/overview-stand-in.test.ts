import test from "node:test";
import assert from "node:assert/strict";
import { standInEvery } from "../src/outcomes/stand-in.ts";

/** Reading each Lemma on its own while the one read for all of them is down
 *  must not ask a failing server for more than that read did. */

const HOUR = 60 * 60_000;
const readsAnHour = (problem: unknown, lemmas: number) =>
    Array.from({ length: lemmas }, (_, index) => HOUR / standInEvery(problem, index === 0)).reduce((sum, one) => sum + one, 0);

test("a server with no overview is asked for each Lemma as often as before there was one", () => {
    assert.equal(readsAnHour({ statusCode: 404 }, 10), 600);
});

test("a server whose overview failed is asked for each Lemma far less often", () => {
    for (const problem of [{ statusCode: 500 }, { statusCode: 503 }, new Error("It took too long to answer.")]) {
        assert.equal(standInEvery(problem, true), 60_000, "the one in view keeps its pace");
        assert.ok(readsAnHour(problem, 10) <= 170);
    }
});
