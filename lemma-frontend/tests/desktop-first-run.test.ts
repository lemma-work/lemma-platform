import test, { afterEach } from "node:test";
import assert from "node:assert/strict";
import { forgetFirstRunAnswers, readFirstRunAnswers, takeFirstRunAnswers } from "../src/desktop/first-run.ts";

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

/* ── against a pretend shell ───────────────────────────────────────── */

type Call = { command: string; args?: Record<string, unknown> };

/** The local workspace inside the desktop app, whose shell answers with
 *  `shell`. */
function localWorkspace(shell: (call: Call) => unknown): Call[] {
    const calls: Call[] = [];
    (globalThis as { window?: unknown }).window = {
        __LEMMA_SITE__: { analyticsKey: "", analyticsHost: "", deployment: "local" },
        location: { hostname: "app.lemma.localhost" },
        __TAURI__: {
            core: {
                invoke: async (command: string, args?: Record<string, unknown>) => {
                    calls.push({ command, args });
                    return shell({ command, args });
                },
            },
        },
    };
    return calls;
}

afterEach(() => {
    delete (globalThis as { window?: unknown }).window;
});

test("in a browser nothing is asked of a shell", async () => {
    assert.equal(await takeFirstRunAnswers(), null);
    await forgetFirstRunAnswers();
});

/* The order below matters: both are remembered for the life of the module,
   as they are for the life of a page. */

test("reading leaves the answers with the shell, and is asked once a page", async () => {
    const calls = localWorkspace(() => ({ first_name: "Ada", jobs: ["SALES"], other: "" }));
    assert.deepEqual(await takeFirstRunAnswers(), { firstName: "Ada", jobs: ["SALES"] });
    assert.deepEqual(await takeFirstRunAnswers(), { firstName: "Ada", jobs: ["SALES"] });
    // No `forget`: a reload before they are used must find them again.
    assert.deepEqual(calls, [{ command: "first_run_answers", args: undefined }]);
});

test("forgetting is its own request, and one that failed is tried again", async () => {
    let refuse = true;
    const calls = localWorkspace(() => {
        if (refuse) throw new Error("the shell is busy");
        return null;
    });
    await forgetFirstRunAnswers();
    refuse = false;
    await forgetFirstRunAnswers();
    await forgetFirstRunAnswers();
    assert.deepEqual(calls, [
        { command: "first_run_answers", args: { forget: true } },
        { command: "first_run_answers", args: { forget: true } },
    ]);
    // What this page already read is still what it uses.
    assert.deepEqual(await takeFirstRunAnswers(), { firstName: "Ada", jobs: ["SALES"] });
});
