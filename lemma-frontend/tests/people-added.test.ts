import test from "node:test";
import assert from "node:assert/strict";
import { POD_ROLES } from "../src/data/pod-roles.ts";
import { peopleAdded } from "../src/outcomes/people-added.ts";

/** "Add people" says it worked, rather than closing as if nothing happened. */

test("somebody added straight away is named, with what they can do", () => {
    assert.deepEqual(peopleAdded({ kind: "added", name: "Ada", access: POD_ROLES.find((one) => one.value === "POD_USER")?.label ?? "" }, "Acme"), {
        title: "Ada is in Acme",
        said: "They can open it now. Access: Can use.",
    });
});

test("an emailed invitation says where it was sent and where they'll land", () => {
    const said = peopleAdded({ kind: "invited", email: "ada@example.com" }, "Acme");
    assert.equal(said.title, "Invite sent to ada@example.com");
    assert.match(said.said, /land in Acme once they accept/);
});
