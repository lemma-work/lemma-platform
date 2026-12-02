import test from "node:test";
import assert from "node:assert/strict";
import { readFirstRunAnswers } from "../src/desktop/first-run.ts";

/** What the download page asked reaches the way in only in the shape it
 *  can use: a name, and jobs the server knows. */

test("answers carry a name and known jobs", () => {
    assert.deepEqual(
        readFirstRunAnswers({ first_name: "  Deepak ", jobs: ["SALES", "ASTRONAUT", "SALES", "FOUNDER"], other: "" }),
        { firstName: "Deepak", jobs: ["SALES", "FOUNDER"] },
    );
    assert.deepEqual(readFirstRunAnswers({ first_name: "", jobs: ["ENGINEERING"] }), { firstName: "", jobs: ["ENGINEERING"] });
});

test("nothing answered, or nothing the shell held, is no answers", () => {
    assert.equal(readFirstRunAnswers(null), null);
    assert.equal(readFirstRunAnswers("Deepak"), null);
    assert.equal(readFirstRunAnswers({ first_name: "  ", jobs: [] }), null);
    assert.equal(readFirstRunAnswers({ jobs: ["ASTRONAUT"] }), null);
});
