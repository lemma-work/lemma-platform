import { afterEach, describe, expect, it, vi } from "vitest";
import { LemmaClient } from "../client.js";
import { WorkflowRunStreamInterruptedError } from "../namespaces/workflows.js";
import { clearTestingToken, setTestingToken } from "../auth.js";

/** Methods added so every spec operation the Python SDK wraps is reachable
 *  here too (see sdk-coverage.test.ts): lock the routes and bodies they send. */

afterEach(() => {
  clearTestingToken();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function answering(body: unknown, init: { status?: number; contentType?: string } = {}) {
  const fetch = vi.fn().mockImplementation(async () =>
    new Response(typeof body === "string" ? body : JSON.stringify(body), {
      status: init.status ?? 200,
      headers: { "content-type": init.contentType ?? "application/json" },
    }));
  vi.stubGlobal("fetch", fetch);
  setTestingToken("TOKEN");
  return fetch;
}

function sent(fetch: ReturnType<typeof vi.fn>, call = 0): { url: string; method: string; body: unknown } {
  const [url, init] = fetch.mock.calls[call] as [string, RequestInit];
  return { url: String(url), method: String(init.method), body: init.body ? JSON.parse(String(init.body)) : undefined };
}

const client = () => new LemmaClient({ apiUrl: "https://api.test", authUrl: "https://auth.test", podId: "p1" });

const issued = { name: "stripe", table: "events", url: "https://in.test/h", secret: "s" };

describe("hooks", () => {
  it("lists and reads a pod's hooks", async () => {
    let fetch = answering({ items: [] });
    await client().hooks.list();
    expect(sent(fetch)).toMatchObject({ url: "https://api.test/pods/p1/datastore/hooks", method: "GET" });

    fetch = answering({ name: "stripe" });
    await client().hooks.get("stripe");
    expect(sent(fetch)).toMatchObject({ url: "https://api.test/pods/p1/datastore/hooks/stripe", method: "GET" });
  });

  it("creates a hook, with a mapping only when one is given", async () => {
    let fetch = answering(issued);
    const hook = await client().hooks.create("stripe", "events");
    expect(hook.secret).toBe("s");
    expect(sent(fetch)).toMatchObject({
      url: "https://api.test/pods/p1/datastore/hooks", method: "POST", body: { name: "stripe", table: "events" },
    });
    expect(sent(fetch).body).not.toHaveProperty("fields");

    fetch = answering(issued);
    await client().hooks.create("stripe", "events", { fields: { amount: "data.amount" } });
    expect(sent(fetch).body).toEqual({ name: "stripe", table: "events", fields: { amount: "data.amount" } });
  });

  it("updates only what is said, and null fields goes back to the whole body", async () => {
    let fetch = answering({ name: "stripe" });
    await client().hooks.update("stripe", { enabled: false });
    expect(sent(fetch)).toMatchObject({
      url: "https://api.test/pods/p1/datastore/hooks/stripe", method: "PATCH", body: { enabled: false },
    });

    fetch = answering({ name: "stripe" });
    await client().hooks.update("stripe", { fields: null });
    expect(sent(fetch).body).toEqual({ fields: null });
  });

  it("rotates and deletes a hook", async () => {
    let fetch = answering(issued);
    await client().hooks.rotate("stripe");
    expect(sent(fetch)).toMatchObject({ url: "https://api.test/pods/p1/datastore/hooks/stripe/rotate", method: "POST" });

    fetch = answering(null, { status: 204 });
    vi.stubGlobal("fetch", fetch.mockImplementation(async () => new Response(null, { status: 204 })));
    await client().hooks.delete("stripe");
    expect(sent(fetch)).toMatchObject({ url: "https://api.test/pods/p1/datastore/hooks/stripe", method: "DELETE" });
  });
});

describe("workflow run streams", () => {
  const frame = (type: string, status: string) =>
    `data: ${JSON.stringify({ type, data: { id: "r1", status } })}\n\n`;

  it("streams a run's raw frames", async () => {
    const fetch = answering(frame("completed", "COMPLETED"), { contentType: "text/event-stream" });
    const body = await client().workflows.runs.stream("r1");
    expect(await new Response(body).text()).toContain('"completed"');
    expect(sent(fetch)).toMatchObject({ url: "https://api.test/pods/p1/workflow-runs/r1/stream", method: "GET" });
  });

  it("watches a run until its completed frame, skipping keepalives", async () => {
    answering(
      `${frame("run", "RUNNING")}: keepalive\n\n${frame("completed", "COMPLETED")}${frame("run", "IGNORED")}`,
      { contentType: "text/event-stream" },
    );
    const seen: string[] = [];
    for await (const run of client().workflows.runs.watch("r1")) seen.push(String(run.status));
    expect(seen).toEqual(["RUNNING", "COMPLETED"]);
  });

  it("throws on the server's error frame instead of yielding its message as a run", async () => {
    answering(
      `${frame("run", "RUNNING")}data: ${JSON.stringify({ type: "error", data: "Realtime stream interrupted." })}\n\n`,
      { contentType: "text/event-stream" },
    );
    const seen: string[] = [];
    const watching = (async () => {
      for await (const run of client().workflows.runs.watch("r1")) seen.push(String(run.status));
    })();
    await expect(watching).rejects.toMatchObject({
      name: "WorkflowRunStreamInterruptedError",
      message: "Realtime stream interrupted.",
      lastRun: { status: "RUNNING" },
    });
    expect(seen).toEqual(["RUNNING"]);
  });

  it("throws when the stream closes before a completed frame", async () => {
    answering(frame("run", "RUNNING"), { contentType: "text/event-stream" });
    const watching = (async () => {
      for await (const _run of client().workflows.runs.watch("r1")) { /* drain */ }
    })();
    await expect(watching).rejects.toBeInstanceOf(WorkflowRunStreamInterruptedError);
  });
});

describe("connectors", () => {
  it("searches operations across every installation", async () => {
    const fetch = answering({ items: [] });
    await client().connectors.operations.searchAll("o1", { query: "send email", limit: 5 });
    const { url, method } = sent(fetch);
    expect(method).toBe("GET");
    expect(url).toMatch(/^https:\/\/api\.test\/organizations\/o1\/connector-operations\?/);
    expect(new URL(url).searchParams.get("query")).toBe("send email");
    expect(new URL(url).searchParams.get("limit")).toBe("5");
  });

  it("reads the pod's connections", async () => {
    const fetch = answering({ items: [], may_manage: false });
    await client().connectors.pod.connections();
    expect(sent(fetch)).toMatchObject({ url: "https://api.test/pods/p1/connections", method: "GET" });
  });

  it("mints a git credential, read by default", async () => {
    let fetch = answering({ token: "t" });
    await client().connectors.pod.gitCredential("github", "acme/repo");
    expect(sent(fetch)).toMatchObject({
      url: "https://api.test/pods/p1/connectors/github/git-credential",
      method: "POST",
      body: { repository: "acme/repo", access: "read" },
    });

    fetch = answering({ token: "t" });
    await client().connectors.pod.gitCredential("github", "acme/repo", { access: "write" });
    expect(sent(fetch).body).toEqual({ repository: "acme/repo", access: "write" });
  });

  it("releases a GitHub installation and manages its holders", async () => {
    let fetch = answering({ message: "ok" });
    await client().connectors.releaseGithubInstallation("o1", "42");
    expect(sent(fetch)).toMatchObject({
      url: "https://api.test/organizations/o1/connectors/github/installations/42", method: "DELETE",
    });

    fetch = answering({ items: [] });
    await client().connectors.githubInstallationHolders("o1", "42", { accountId: "a1" });
    expect(sent(fetch)).toMatchObject({
      url: "https://api.test/organizations/o1/connectors/github/installations/42/holders?account_id=a1",
      method: "GET",
    });

    fetch = answering({ message: "ok" });
    await client().connectors.revokeGithubInstallationHolder("o1", "42", "o2", { accountId: "a1" });
    expect(sent(fetch)).toMatchObject({
      url: "https://api.test/organizations/o1/connectors/github/installations/42/holders/o2?account_id=a1",
      method: "DELETE",
    });
  });
});

describe("machine browser", () => {
  it("sends a toolbar command and a session beacon", async () => {
    let fetch = answering({ tabs: [] });
    await client().machines.browser.command("me", { command: "navigate", url: "https://example.com" });
    expect(sent(fetch)).toMatchObject({
      url: "https://api.test/machines/me/browser:command",
      method: "POST",
      body: { action: { command: "navigate", url: "https://example.com" } },
    });

    fetch = answering(null, { status: 204 });
    vi.stubGlobal("fetch", fetch.mockImplementation(async () => new Response(null, { status: 204 })));
    await client().machines.browser.beacon("me", { seconds: 12, transport: "webrtc" as never, fps: 30 });
    expect(sent(fetch)).toMatchObject({
      url: "https://api.test/machines/me/browser:beacon",
      method: "POST",
      body: { seconds: 12, transport: "webrtc", fps: 30 },
    });
  });
});

describe("channel files", () => {
  it("reads a file a line shares, each part escaped", async () => {
    const fetch = vi.fn().mockImplementation(async () =>
      new Response("bytes", { status: 200, headers: { "content-type": "text/plain" } }));
    vi.stubGlobal("fetch", fetch);
    setTestingToken("TOKEN");
    await client().channels.file("p1", "c 1", "m1", "f1");
    // The bytes themselves are checked in binary-downloads.test.ts, which runs
    // under node: this file runs under jsdom, whose Blob on CI has neither
    // text() nor arrayBuffer().
    expect(sent(fetch)).toMatchObject({
      url: "https://api.test/pods/p1/channels/c%201/messages/m1/files/f1", method: "GET",
    });
  });
});
