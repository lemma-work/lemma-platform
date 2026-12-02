import test from "node:test";
import assert from "node:assert/strict";
import { peopleAdded } from "../src/outcomes/people-added.ts";

/** "Add people" says it worked, rather than closing as if nothing happened. */

test("somebody added straight away is named, with what they can do", () => {
    assert.deepEqual(peopleAdded({ kind: "added", name: "Ada", role: "User" }, "Acme"), {
        title: "Ada is in Acme",
        said: "They can open it now, as User.",
    });
});

test("an emailed invitation says where it was sent and where they'll land", () => {
    const said = peopleAdded({ kind: "invited", email: "ada@example.com" }, "Acme");
    assert.equal(said.title, "Invite sent to ada@example.com");
    assert.match(said.said, /land in Acme once they accept/);
});
