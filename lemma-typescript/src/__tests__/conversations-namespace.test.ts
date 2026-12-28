import { describe, expect, it, vi } from "vitest";
import type { HttpClient } from "../http.js";
import { ConversationsNamespace } from "../namespaces/conversations.js";

describe("ConversationsNamespace.pendingInteractions", () => {
  it("asks the pod once for everything waiting on the caller, paged by token", async () => {
    const request = vi.fn(async () => ({ items: [], limit: 10, next_page_token: null }));
    const http = { request } as unknown as HttpClient;
    const conversations = new ConversationsNamespace(http, () => "pod-1");

    await conversations.pendingInteractions({ limit: 10, page_token: "next-page" });
    await conversations.pendingInteractions();

    expect(request).toHaveBeenNthCalledWith(1, "GET", "/pods/pod-1/conversations/pending-interactions", {
      params: { limit: 10, page_token: "next-page" },
    });
    expect(request).toHaveBeenNthCalledWith(2, "GET", "/pods/pod-1/conversations/pending-interactions", {
      params: { limit: 50, page_token: undefined },
    });
  });
});

describe("ConversationsNamespace.run", () => {
  it("reads one run of a conversation in the bound pod", async () => {
    const request = vi.fn(async () => ({ id: "run-1", status: "COMPLETED" }));
    const http = { request } as unknown as HttpClient;
    const conversations = new ConversationsNamespace(http, () => "pod-1");

    await expect(conversations.run("conv-1", "run-1")).resolves.toEqual({ id: "run-1", status: "COMPLETED" });

    expect(request).toHaveBeenCalledWith("GET", "/pods/pod-1/conversations/conv-1/runs/run-1");
  });
});

function setup() {
  const request = vi.fn(async () => ({
    items: [],
    limit: 20,
    next_page_token: null,
  }));
  const stream = vi.fn(async () => new ReadableStream<Uint8Array>());
  const http = { request, stream } as unknown as HttpClient;
  return {
    conversations: new ConversationsNamespace(http, () => "pod-1"),
    request,
    stream,
  };
}

describe("ConversationsNamespace.repositories", () => {
  it("lists the repositories a conversation can open in, for the pod named or the client's own", async () => {
    const { conversations, request } = setup();

    await conversations.repositories();
    await conversations.repositories({ pod_id: "pod-2" });

    expect(request).toHaveBeenNthCalledWith(1, "GET", "/pods/pod-1/conversations/repositories");
    expect(request).toHaveBeenNthCalledWith(2, "GET", "/pods/pod-2/conversations/repositories");
  });
});

describe("ConversationsNamespace.changes", () => {
  it("reads one conversation's checkout, asking for the patch only when told to", async () => {
    const { conversations, request } = setup();

    await conversations.changes("conv-1");
    await conversations.changes("conv-1", { patch: true, max_patch_bytes: 4096, pod_id: "pod-2" });

    expect(request).toHaveBeenNthCalledWith(1, "GET", "/pods/pod-1/conversations/conv-1/changes", {
      params: { patch: undefined, max_patch_bytes: undefined },
    });
    expect(request).toHaveBeenNthCalledWith(2, "GET", "/pods/pod-2/conversations/conv-1/changes", {
      params: { patch: true, max_patch_bytes: 4096 },
    });
  });
});

describe("ConversationsNamespace.usage", () => {
  it("reads what one conversation cost, in the pod named or the client's own", async () => {
    const { conversations, request } = setup();

    await conversations.usage("conv-1");
    await conversations.usage("conv-2", { pod_id: "pod-2" });

    expect(request).toHaveBeenNthCalledWith(1, "GET", "/pods/pod-1/conversations/conv-1/usage");
    expect(request).toHaveBeenNthCalledWith(2, "GET", "/pods/pod-2/conversations/conv-2/usage");
  });
});

describe("ConversationsNamespace.list", () => {
  it("omits agent_name when listing conversations across the pod", async () => {
    const { conversations, request } = setup();

    await conversations.list();

    expect(request).toHaveBeenCalledWith(
      "GET",
      "/pods/pod-1/conversations",
      expect.objectContaining({
        params: expect.objectContaining({ agent_name: undefined }),
      }),
    );
  });

  it("passes a status filter through, for the conversations paused on someone", async () => {
    const { conversations, request } = setup();

    await conversations.list({ status: "WAITING", limit: 20 });

    expect(request).toHaveBeenCalledWith(
      "GET",
      "/pods/pod-1/conversations",
      expect.objectContaining({
        params: expect.objectContaining({ status: "WAITING" }),
      }),
    );
  });

  it("encodes explicit null as POD_DEFAULT for the default assistant", async () => {
    const { conversations, request } = setup();

    await conversations.list({ agent_name: null });

    expect(request).toHaveBeenCalledWith(
      "GET",
      "/pods/pod-1/conversations",
      expect.objectContaining({
        params: expect.objectContaining({ agent_name: "POD_DEFAULT" }),
      }),
    );
  });

  it("keeps named-agent filtering explicit", async () => {
    const { conversations, request } = setup();

    await conversations.listByAgent("researcher");

    expect(request).toHaveBeenCalledWith(
      "GET",
      "/pods/pod-1/conversations",
      expect.objectContaining({
        params: expect.objectContaining({ agent_name: "researcher" }),
      }),
    );
  });

  it("lists default-assistant conversations through listDefault", async () => {
    const { conversations, request } = setup();

    await conversations.listDefault();

    expect(request).toHaveBeenCalledWith(
      "GET",
      "/pods/pod-1/conversations",
      expect.objectContaining({
        params: expect.objectContaining({ agent_name: "POD_DEFAULT" }),
      }),
    );
  });

  it("passes a title search and a page token through listDefault", async () => {
    const { conversations, request } = setup();

    await conversations.listDefault({ search: "launch", page_token: "next" });

    expect(request).toHaveBeenCalledWith(
      "GET",
      "/pods/pod-1/conversations",
      expect.objectContaining({
        params: expect.objectContaining({ search: "launch", page_token: "next" }),
      }),
    );
  });

  it("starts a failed-run retry and returns the run identity", async () => {
    const { conversations, request } = setup();

    await conversations.retryFailedRun("conversation-1");

    expect(request).toHaveBeenCalledWith(
      "POST",
      "/pods/pod-1/conversations/conversation-1/retry",
      expect.objectContaining({ signal: undefined }),
    );
  });

  it("filters a resumed stream to the requested run", async () => {
    const { conversations, stream } = setup();

    await conversations.resumeStream("conversation-1", { agent_run_id: "run-1" });

    expect(stream).toHaveBeenCalledWith(
      "/pods/pod-1/conversations/conversation-1/stream",
      expect.objectContaining({ params: { agent_run_id: "run-1" } }),
    );
  });

  it("appends a message without opening a stream", async () => {
    const { conversations, request, stream } = setup();

    await conversations.appendMessage("conversation-1", { content: "steer this" });

    expect(request).toHaveBeenCalledWith(
      "POST",
      "/pods/pod-1/conversations/conversation-1/messages/append",
      // Every send names itself, so a retried append is stored once.
      expect.objectContaining({
        body: { content: "steer this", client_message_id: expect.any(String) },
      }),
    );
    expect(stream).not.toHaveBeenCalled();
  });
});
