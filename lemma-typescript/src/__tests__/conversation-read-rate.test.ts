import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AuthState } from "../auth.js";
import type { LemmaClient } from "../client.js";
import type { Conversation } from "../types.js";
import { useAssistantSession, type UseAssistantSessionResult } from "../react/index.js";

/**
 * How often an open conversation may ask the server about itself.
 *
 * Every read here is one the person did not ask for, so nothing about the
 * page -- how many times it asked, a session that ended, a stream that keeps
 * dropping -- may turn them into a loop.
 */

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const roots: Root[] = [];

function sse(...events: Record<string, unknown>[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const event of events) controller.enqueue(encoder.encode(`data: ${JSON.stringify(event)}\n\n`));
      controller.close();
    },
  });
}

/** The session every scoped client shares, as `AuthManager` publishes it. */
function fakeAuth() {
  let state: AuthState = { status: "authenticated", user: null };
  const listeners = new Set<(state: AuthState) => void>();
  return {
    /** Another one once somebody else is signed in. */
    person: {},
    getState: () => state,
    subscribe(listener: (state: AuthState) => void) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    become(status: AuthState["status"]) {
      state = { status, user: null };
      for (const listener of [...listeners]) listener(state);
    },
  };
}

function record(fields: Record<string, unknown>): Conversation {
  return { id: "conv-1", pod_id: "pod-1", ...fields } as unknown as Conversation;
}

const onWork = record({ status: "WAITING", waiting_on_work: true, last_run_finished_at: "2026-01-01T00:00:00.000Z" });

async function open(options: {
  read: (id: string) => Conversation | Promise<Conversation>;
  resumeStream?: () => Promise<ReadableStream<Uint8Array>>;
}) {
  const auth = fakeAuth();
  const get = vi.fn(async (id: string) => {
    if (auth.getState().status === "unauthenticated") {
      throw Object.assign(new Error("Unauthorized"), { statusCode: 401 });
    }
    return options.read(id);
  });
  const messagesList = vi.fn(async () => ({ items: [], limit: 100, next_page_token: null }));
  const resumeStream = vi.fn(options.resumeStream ?? (async () => sse({ type: "completed", data: { status: "COMPLETED" } })));
  const client = {
    podId: "pod-1",
    auth,
    withPod() {
      return this;
    },
    conversations: {
      get,
      list: async () => ({ items: [], limit: 20, next_page_token: null }),
      messages: { list: messagesList },
      resumeStream,
    },
  } as unknown as LemmaClient;

  const session = { current: null as unknown as UseAssistantSessionResult };
  function Harness() {
    session.current = useAssistantSession({ client, podId: "pod-1", conversationId: "conv-1", autoLoad: false });
    return null;
  }
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  roots.push(root);
  await act(async () => { root.render(createElement(Harness)); });

  return {
    auth,
    get,
    messagesList,
    resumeStream,
    session,
    advance: (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); }),
    follow: () => act(async () => {
      void session.current.resumeIfRunning("conv-1", { knownConversation: onWork, force: true });
      await vi.advanceTimersByTimeAsync(0);
    }),
    unmount: async () => {
      roots.splice(roots.indexOf(root), 1);
      await act(async () => root.unmount());
    },
  };
}

beforeEach(() => { vi.useFakeTimers(); });

afterEach(async () => {
  while (roots.length > 0) await act(async () => roots.pop()!.unmount());
  document.body.innerHTML = "";
  vi.useRealTimers();
});

describe("following a conversation that waits on its agent's own work", () => {
  it("asks no more often for having been told to follow it many times", async () => {
    const once = await open({ read: () => onWork });
    await once.follow();
    await once.advance(120_000);
    const reads = once.get.mock.calls.length;

    const often = await open({ read: () => onWork });
    for (let time = 0; time < 20; time += 1) await often.follow();
    const asking = often.get.mock.calls.length;
    await often.advance(120_000);

    // Each ask reads once, at once; after that there is one follower.
    expect(asking).toBe(20);
    expect(often.get.mock.calls.length - asking).toBeLessThanOrEqual(reads);
  });

  it("still attaches to the run when it comes, after being asked again", async () => {
    let status: Conversation = onWork;
    const harness = await open({ read: () => status });
    await harness.follow();
    await harness.follow();
    status = record({ status: "RUNNING" });
    await harness.advance(500);

    expect(harness.resumeStream).toHaveBeenCalledOnce();
  });

  it("asks nothing once the session has ended, and carries on when it is renewed", async () => {
    let status: Conversation = onWork;
    const harness = await open({ read: () => status });
    await harness.follow();
    await harness.advance(20_000);

    await act(async () => { harness.auth.become("unauthenticated"); });
    const reads = harness.get.mock.calls.length;
    await harness.advance(20 * 60_000);
    expect(harness.get.mock.calls.length).toBe(reads);

    status = record({ status: "RUNNING" });
    await act(async () => {
      harness.auth.become("loading");
      harness.auth.become("authenticated");
    });
    await harness.advance(1_000);
    expect(harness.resumeStream).toHaveBeenCalledOnce();
  });

  it("carries on with the conversation on screen, not the one left before the session ended", async () => {
    let running = false;
    const harness = await open({
      read: (id) => record({ ...onWork, id, ...(running ? { status: "RUNNING" } : {}) }),
    });
    // A decision queued in one conversation, waited for ever more rarely.
    await act(async () => {
      void harness.session.current.resumeIfRunning("conv-1", { expectRun: "queued", force: true });
      await vi.advanceTimersByTimeAsync(0);
    });
    await harness.advance(20_000);
    await act(async () => { harness.session.current.setConversationId("conv-2"); });
    await act(async () => {
      void harness.session.current.resumeIfRunning("conv-2", { knownConversation: record({ ...onWork, id: "conv-2" }), force: true });
      await vi.advanceTimersByTimeAsync(0);
    });
    await act(async () => { harness.auth.become("unauthenticated"); });
    await harness.advance(5 * 60_000);
    expect(harness.resumeStream).not.toHaveBeenCalled();

    running = true;
    await act(async () => { harness.auth.become("authenticated"); });
    await harness.advance(1_000);
    expect(harness.resumeStream.mock.calls.map(([id]: unknown[]) => id)).toEqual(["conv-2"]);
  });

  const finished = record({ ...onWork, last_run_finished_at: "2026-01-01T00:05:00.000Z" });

  it("shows what a run left that came and went as it was asked again", async () => {
    let now: Conversation = onWork;
    const harness = await open({ read: () => now });
    await harness.follow();
    await harness.advance(1_000);
    now = finished;
    await harness.follow();
    await harness.follow();
    await harness.advance(10_000);
    expect(harness.messagesList).toHaveBeenCalledOnce();

    // And goes on to the run it was asked to follow.
    now = record({ status: "RUNNING" });
    await harness.advance(15_000);
    expect(harness.resumeStream).toHaveBeenCalledOnce();
  });

  it("shows what a run left that came and went while nobody was signed in", async () => {
    let now: Conversation = onWork;
    const harness = await open({ read: () => now });
    await harness.follow();
    await harness.advance(1_000);
    await act(async () => { harness.auth.become("unauthenticated"); });
    await harness.advance(60_000);
    now = finished;
    await act(async () => { harness.auth.become("authenticated"); });
    await harness.advance(10_000);
    expect(harness.messagesList).toHaveBeenCalledOnce();
  });

  it.each([
    ["is answered first", 100, 200],
    ["is answered last", 200, 100],
  ])("shows it though the earlier follower's own first read was still out, and %s", async (_, earlier, later) => {
    const answers: [Conversation, number][] = [[onWork, earlier], [finished, later]];
    let now: Conversation = finished;
    const harness = await open({
      read: async () => {
        const [answer, after] = answers.shift() ?? [now, 0];
        await new Promise((resolve) => { setTimeout(resolve, after); });
        return answer;
      },
    });
    await harness.follow();
    await harness.follow();
    expect(harness.get).toHaveBeenCalledTimes(2);
    await harness.advance(10_000);
    expect(harness.messagesList).toHaveBeenCalledOnce();
    expect(harness.resumeStream).not.toHaveBeenCalled();

    now = record({ status: "RUNNING" });
    await harness.advance(15_000);
    expect(harness.resumeStream).toHaveBeenCalledOnce();
  });

  it.each([
    ["had stopped when they signed out", 60_000],
    ["was asleep all the while", 0],
  ])("does not go on for whoever signs in next, though it %s", async (_, signedOutFor) => {
    const harness = await open({ read: () => onWork });
    await harness.follow();
    await harness.advance(20_000);
    harness.auth.person = {};
    await act(async () => { harness.auth.become("unauthenticated"); });
    await harness.advance(signedOutFor);
    const reads = harness.get.mock.calls.length;
    await act(async () => { harness.auth.become("authenticated"); });
    await harness.advance(5 * 60_000);
    expect(harness.get.mock.calls.length).toBe(reads);

    // One of their own is another matter.
    await harness.follow();
    expect(harness.get.mock.calls.length).toBe(reads + 1);
  });

  it("nor when somebody else is only found to be signed in once they are", async () => {
    const harness = await open({ read: () => onWork });
    await harness.follow();
    await act(async () => { harness.auth.become("unauthenticated"); });
    await harness.advance(60_000);
    const reads = harness.get.mock.calls.length;
    harness.auth.person = {};
    await act(async () => { harness.auth.become("authenticated"); });
    await harness.advance(5 * 60_000);
    expect(harness.get.mock.calls.length).toBe(reads);
  });

  it("does not read the messages again for a follower that had ended", async () => {
    let now: Conversation = onWork;
    const harness = await open({ read: () => now });
    await harness.follow();
    now = finished;
    await harness.advance(10_000);
    expect(harness.messagesList).toHaveBeenCalledOnce();
    now = record({ ...onWork, last_run_finished_at: "2026-01-01T00:10:00.000Z" });
    await harness.follow();
    await harness.advance(10_000);
    expect(harness.messagesList).toHaveBeenCalledOnce();
  });

  it("ends with the view that asked for it", async () => {
    const harness = await open({ read: () => onWork });
    await harness.follow();
    const reads = harness.get.mock.calls.length;
    await harness.unmount();
    await harness.advance(20 * 60_000);

    expect(harness.get.mock.calls.length).toBe(reads);
  });
});

describe("reconnecting to a run whose stream keeps dropping", () => {
  const running = record({ status: "RUNNING" });

  async function reconnecting(resumeStream: () => Promise<ReadableStream<Uint8Array>>) {
    const harness = await open({ read: () => running, resumeStream });
    await act(async () => {
      void harness.session.current.resume("conv-1").catch(() => undefined);
      await vi.advanceTimersByTimeAsync(0);
    });
    return harness;
  }

  it("backs off from a stream that says one thing and ends", async () => {
    const harness = await reconnecting(async () => sse({ type: "token", data: "Thinking" }));
    await harness.advance(15_000);

    // The first attach, then 1 + 2 + 4 + 8 s.
    expect(harness.resumeStream).toHaveBeenCalledTimes(5);
  });

  it("backs off from a stream that keeps repeating the same message", async () => {
    const message = { id: "m-1", role: "assistant", kind: "text", text: "Same", created_at: "2026-01-01T00:00:00.000Z" };
    const harness = await reconnecting(async () => sse({ type: "message", data: message }));
    await harness.advance(15_000);

    // The message is news the first time only.
    expect(harness.resumeStream.mock.calls.length).toBeLessThanOrEqual(5);
  });

  it("comes back within a second each time the run has moved on", async () => {
    let sent = 0;
    const harness = await reconnecting(async () => {
      sent += 1;
      return sse({ type: "message", data: { id: `m-${sent}`, role: "assistant", kind: "text", text: "Next", created_at: "2026-01-01T00:00:00.000Z" } });
    });
    await harness.advance(5_000);

    expect(harness.resumeStream).toHaveBeenCalledTimes(6);
  });

  it("carries on with the run when the session is renewed", async () => {
    const harness = await reconnecting(async () => sse());
    await act(async () => { harness.auth.become("unauthenticated"); });
    await harness.advance(60_000);
    const reads = harness.get.mock.calls.length;
    const attaches = harness.resumeStream.mock.calls.length;
    await harness.advance(10 * 60_000);
    expect(harness.get.mock.calls.length).toBe(reads);
    expect(harness.session.current.isStreaming).toBe(false);

    await act(async () => { harness.auth.become("authenticated"); });
    await harness.advance(1_000);
    expect(harness.resumeStream.mock.calls.length).toBeGreaterThan(attaches);
  });

  it.each([
    ["had stopped when they signed out", 60_000],
    ["was waiting to reconnect all the while", 0],
  ])("does not go on for whoever signs in next, though it %s", async (_, signedOutFor) => {
    const harness = await reconnecting(async () => sse());
    await harness.advance(20_000);
    harness.auth.person = {};
    await act(async () => { harness.auth.become("unauthenticated"); });
    await harness.advance(signedOutFor);
    const reads = harness.get.mock.calls.length;
    const attaches = harness.resumeStream.mock.calls.length;
    await act(async () => { harness.auth.become("authenticated"); });
    await harness.advance(5 * 60_000);
    expect(harness.get.mock.calls.length).toBe(reads);
    expect(harness.resumeStream.mock.calls.length).toBe(attaches);
    expect(harness.session.current).toMatchObject({ isStreaming: false, error: null });
  });

  it("carries on when it is renewed before the page has drawn that the stream ended", async () => {
    const harness = await reconnecting(async () => sse());
    let attaches = 0;
    await act(async () => {
      harness.auth.become("unauthenticated");
      await vi.advanceTimersByTimeAsync(60_000);
      attaches = harness.resumeStream.mock.calls.length;
      expect(harness.session.current.isStreaming).toBe(true);
      harness.auth.become("authenticated");
    });
    await harness.advance(1_000);
    expect(harness.resumeStream.mock.calls.length).toBeGreaterThan(attaches);
  });
});
