import { afterEach, describe, expect, it, vi } from "vitest";
import type { GeneratedClientAdapter } from "../generated.js";
import { AgentHostNamespace } from "../namespaces/agent-host.js";
import {
  AgentRuntimeNamespace,
  type CreateAgentRuntimeProfileRequest,
} from "../namespaces/agent-runtime.js";
import { AgentsNamespace } from "../namespaces/agents.js";
import { DecisionsNamespace } from "../namespaces/decisions.js";
import { PodLinksNamespace } from "../namespaces/pod-links.js";
import { SchedulesNamespace } from "../namespaces/schedules.js";
import { TablesNamespace } from "../namespaces/tables.js";
import { FunctionsNamespace } from "../namespaces/functions.js";
import { RecordsNamespace } from "../namespaces/records.js";
import type { ConversationsNamespace } from "../namespaces/conversations.js";
import { AgentHostService } from "../openapi_client/services/AgentHostService.js";
import { AgentRuntimeService } from "../openapi_client/services/AgentRuntimeService.js";
import { AgentAsksService } from "../openapi_client/services/AgentAsksService.js";
import { DecisionsService } from "../openapi_client/services/DecisionsService.js";
import { SchedulesService } from "../openapi_client/services/SchedulesService.js";
import { TablesService } from "../openapi_client/services/TablesService.js";
import { FunctionsService } from "../openapi_client/services/FunctionsService.js";
import { RecordsService } from "../openapi_client/services/RecordsService.js";

// A pass-through adapter: invoke the thunk and return its result (no retry/timeout needed here).
const passthroughAdapter = { request: (op: () => unknown) => op() } as unknown as GeneratedClientAdapter;

afterEach(() => vi.restoreAllMocks());

describe("AgentHostNamespace", () => {
  it("exposes only authenticated management operations", async () => {
    const listSpy = vi
      .spyOn(AgentHostService, "agentHostList")
      .mockResolvedValue({ items: [] } as never);
    const harnessSpy = vi
      .spyOn(AgentHostService, "agentHostHarnessesList")
      .mockResolvedValue({ items: [] } as never);
    const hosts = new AgentHostNamespace(passthroughAdapter);

    await expect(hosts.list()).resolves.toEqual({ items: [] });
    await expect(hosts.listHarnesses("host-1")).resolves.toEqual({ items: [] });
    expect(listSpy).toHaveBeenCalledOnce();
    expect(harnessSpy).toHaveBeenCalledWith("host-1");
    expect("poll" in hosts).toBe(false);
  });

  it("delegates pairing and revocation", async () => {
    const pairingSpy = vi
      .spyOn(AgentHostService, "agentHostPairingCreate")
      .mockResolvedValue({
        pairing_id: "pair-1",
        pairing_code: "ABCD-EFGH",
        expires_at: "2026-07-27T00:00:00Z",
      } as never);
    const revokeSpy = vi
      .spyOn(AgentHostService, "agentHostRevoke")
      .mockResolvedValue({ id: "host-1" } as never);
    const hosts = new AgentHostNamespace(passthroughAdapter);

    // A paired computer belongs to the person who paired it: there is no
    // organization on the wire, and scope lives on the runtime profile instead.
    await hosts.createPairing({ display_name: "My computer" });
    await hosts.revoke("host-1");

    expect(pairingSpy).toHaveBeenCalledWith({ display_name: "My computer" });
    expect(revokeSpy).toHaveBeenCalledWith("host-1");
  });
});

describe("AgentRuntimeNamespace.createProfile", () => {
  // The endpoint takes a discriminated union of three profile kinds, and the
  // Agent Host member was missing from it while the backend and the Python SDK
  // both accepted it. This covers the delegation; the union itself is pinned by
  // _CreateUnionIsExhaustive in the namespace source, because the tsconfig
  // excludes test files and a type-level assertion here would never be checked.
  it("accepts an Agent Host profile", async () => {
    const createSpy = vi
      .spyOn(AgentRuntimeService, "agentRuntimeProfilesCreate")
      .mockResolvedValue({ id: "profile-1" } as never);
    const request: CreateAgentRuntimeProfileRequest = {
      name: "Claude Code on my laptop",
      harness_id: "harness-1",
      source: "AGENT_HOST",
    };
    const runtimes = new AgentRuntimeNamespace(passthroughAdapter);

    await runtimes.createProfile("org-1", request);

    expect(createSpy).toHaveBeenCalledWith("org-1", request);
  });
});

describe("FunctionsNamespace.run", () => {
  it("delegates to runs.create with input wrapped as input_data", async () => {
    const spy = vi
      .spyOn(FunctionsService, "functionRun")
      .mockResolvedValue({ id: "run1", status: "COMPLETED" } as never);
    const fns = new FunctionsNamespace(passthroughAdapter, () => "pod1");

    const result = await fns.run("my_fn", { input: { a: 1 } });

    expect(result).toEqual({ id: "run1", status: "COMPLETED" });
    expect(spy).toHaveBeenCalledWith("pod1", "my_fn", { input_data: { a: 1 }, wait: false });
  });
});

describe("AgentsNamespace.run", () => {
  function fakeConversations() {
    return {
      createForAgent: vi.fn(async () => ({ id: "conv1" })),
      sendMessageStream: vi.fn(async () => "STREAM"),
      messages: { send: vi.fn(async () => undefined) },
    } as unknown as ConversationsNamespace;
  }

  it("opens a conversation, sends the message, and returns the conversation", async () => {
    const conversations = fakeConversations();
    const agents = new AgentsNamespace(passthroughAdapter, () => "pod1", () => conversations);

    const conv = await agents.run("my_agent", "hello", { title: "T" });

    expect(conv).toEqual({ id: "conv1" });
    expect(conversations.createForAgent).toHaveBeenCalledWith("my_agent", {
      title: "T",
      metadata: undefined,
    });
    expect(conversations.messages.send).toHaveBeenCalledWith("conv1", { content: "hello" });
  });

  it("returns the SSE stream when stream: true", async () => {
    const conversations = fakeConversations();
    const agents = new AgentsNamespace(passthroughAdapter, () => "pod1", () => conversations);

    const stream = await agents.run("my_agent", "hello", { stream: true });

    expect(stream).toBe("STREAM");
    expect(conversations.sendMessageStream).toHaveBeenCalledWith(
      "conv1",
      { content: "hello" },
      { signal: undefined },
    );
    expect(conversations.messages.send).not.toHaveBeenCalled();
  });

  it("throws a clear error when the conversations namespace is unavailable", async () => {
    const agents = new AgentsNamespace(passthroughAdapter, () => "pod1");
    await expect(agents.run("my_agent", "hello")).rejects.toThrow(/conversations namespace/);
  });
});

describe("RecordsNamespace.bulk", () => {
  it("sends every row in a single request", async () => {
    const spy = vi
      .spyOn(RecordsService, "recordBulkCreate")
      .mockResolvedValue({ count: 50 } as never);
    const records = new RecordsNamespace(passthroughAdapter, () => "pod1");
    const rows = Array.from({ length: 50 }, (_, index) => ({ title: `row-${index}` }));

    await expect(records.bulk.create("tickets", rows)).resolves.toEqual({ count: 50 });

    // The whole point of a bulk endpoint: 50 rows cost one round trip.
    expect(spy).toHaveBeenCalledOnce();
    expect(spy).toHaveBeenCalledWith("pod1", "tickets", { records: rows, upsert: false });
  });

  it("forwards upsert, which re-seeding depends on", async () => {
    const spy = vi
      .spyOn(RecordsService, "recordBulkCreate")
      .mockResolvedValue({ count: 1 } as never);
    const records = new RecordsNamespace(passthroughAdapter, () => "pod1");

    await records.bulk.create("tickets", [{ id: "rec-1" }], { upsert: true });

    expect(spy).toHaveBeenCalledWith("pod1", "tickets", {
      records: [{ id: "rec-1" }],
      upsert: true,
    });
  });

  it("delegates update and delete with the pod bound", async () => {
    const updateSpy = vi
      .spyOn(RecordsService, "recordBulkUpdate")
      .mockResolvedValue({ count: 2 } as never);
    const deleteSpy = vi
      .spyOn(RecordsService, "recordBulkDelete")
      .mockResolvedValue({ count: 3 } as never);
    const records = new RecordsNamespace(passthroughAdapter, () => "pod1");

    await records.bulk.update("tickets", [{ id: "rec-1" }, { id: "rec-2" }]);
    await records.bulk.delete("tickets", ["rec-1", "rec-2", "rec-3"]);

    expect(updateSpy).toHaveBeenCalledWith("pod1", "tickets", {
      records: [{ id: "rec-1" }, { id: "rec-2" }],
    });
    expect(deleteSpy).toHaveBeenCalledWith("pod1", "tickets", {
      record_ids: ["rec-1", "rec-2", "rec-3"],
    });
  });
});

describe("RecordsNamespace.listAll", () => {
  /** Answers recordList with fixed-size pages, the way the API does. */
  function pagedRecordList(rows: Record<string, unknown>[], pageSize: number) {
    return vi.spyOn(RecordsService, "recordList").mockImplementation(
      ((
        _podId: string,
        _table: string,
        _limit?: number,
        _offset?: number,
        _filters?: string[],
        _sort?: string[],
        pageToken?: string,
      ) => {
        const start = pageToken ? Number(pageToken) : 0;
        const next = start + pageSize;
        return Promise.resolve({
          items: rows.slice(start, next),
          limit: pageSize,
          next_page_token: next < rows.length ? String(next) : null,
        });
      }) as never,
    );
  }

  it("pages to exhaustion, so a complete read is not a prefix", async () => {
    const rows = Array.from({ length: 7 }, (_, index) => ({ id: `rec-${index}` }));
    const spy = pagedRecordList(rows, 3);
    const records = new RecordsNamespace(passthroughAdapter, () => "pod1");

    await expect(records.listAll("tickets", { pageSize: 3 })).resolves.toEqual(rows);

    // 3 + 3 + 1: the last page carries no token and ends the walk.
    expect(spy).toHaveBeenCalledTimes(3);
  });

  it("re-sends the filter on every page", async () => {
    const rows = Array.from({ length: 4 }, (_, index) => ({ id: `rec-${index}` }));
    const spy = pagedRecordList(rows, 2);
    const records = new RecordsNamespace(passthroughAdapter, () => "pod1");

    await records.listAll("tickets", {
      pageSize: 2,
      filters: [{ field: "status", op: "eq", value: "open" }],
    });

    // A predicate dropped after page one would silently widen the result set.
    expect(spy).toHaveBeenCalledTimes(2);
    for (const call of spy.mock.calls) {
      expect(call[4]).toEqual(['{"field":"status","op":"eq","value":"open"}']);
    }
  });
});

describe("DecisionsNamespace.make", () => {
  it("asks the bound pod, sending the literal priority", async () => {
    const makeSpy = vi
      .spyOn(DecisionsService, "decisionMake")
      .mockResolvedValue({ answers: {}, provider: "model", model: null, usage: {} } as never);
    const decisions = new DecisionsNamespace(passthroughAdapter, () => "pod-1");
    const schema = {
      type: "object",
      properties: { urgent: { type: "boolean", description: "Reply today?" } },
    };

    await decisions.make({
      instruction: "Is it urgent?",
      evidence: { subject: "Server down" },
      schema,
      priority: "interactive",
    });

    expect(makeSpy).toHaveBeenCalledWith("pod-1", {
      instruction: "Is it urgent?",
      evidence: { subject: "Server down" },
      schema,
      priority: "interactive",
    });
  });
});

describe("SchedulesNamespace.runs", () => {
  it("asks for one status, or leaves out the events the filter skipped", async () => {
    const listSpy = vi
      .spyOn(SchedulesService, "scheduleRunList")
      .mockResolvedValue({ items: [], limit: 20 } as never);
    const schedules = new SchedulesNamespace(passthroughAdapter, () => "pod-1");

    await schedules.runs("sched-1", { limit: 20, skipped: false });
    await schedules.runs("sched-1", { status: "DEAD_LETTERED" });

    expect(listSpy).toHaveBeenNthCalledWith(1, "pod-1", "sched-1", 20, undefined, false);
    expect(listSpy).toHaveBeenNthCalledWith(2, "pod-1", "sched-1", 100, "DEAD_LETTERED", undefined);
  });
});

describe("SchedulesNamespace.events", () => {
  it("lists what a schedule in the bound pod can start on", async () => {
    const listSpy = vi
      .spyOn(SchedulesService, "scheduleEventList")
      .mockResolvedValue({ items: [] } as never);
    const schedules = new SchedulesNamespace(passthroughAdapter, () => "pod-1");

    await expect(schedules.events()).resolves.toEqual({ items: [] });
    expect(listSpy).toHaveBeenCalledWith("pod-1");
  });
});

describe("SchedulesNamespace.skips", () => {
  it("pages with the token the server returned", async () => {
    const listSpy = vi
      .spyOn(SchedulesService, "scheduleSkipList")
      .mockResolvedValue({ items: [], limit: 50 } as never);
    const schedules = new SchedulesNamespace(passthroughAdapter, () => "pod-1");

    await schedules.skips("sched-1");
    await schedules.skips("sched-1", { limit: 10, pageToken: "next" });

    expect(listSpy).toHaveBeenNthCalledWith(1, "pod-1", "sched-1", 50, undefined);
    expect(listSpy).toHaveBeenNthCalledWith(2, "pod-1", "sched-1", 10, "next");
  });
});

describe("SchedulesNamespace.runNow", () => {
  it("starts a run of the schedule in the bound pod and answers it", async () => {
    const run = { id: "run-1", status: "PROCESSING" };
    const createSpy = vi
      .spyOn(SchedulesService, "scheduleRunCreate")
      .mockResolvedValue(run as never);
    const schedules = new SchedulesNamespace(passthroughAdapter, () => "pod-1");

    await expect(schedules.runNow("sched-1")).resolves.toEqual(run);

    expect(createSpy).toHaveBeenCalledWith("pod-1", "sched-1");
  });
});

describe("PodLinksNamespace.connect", () => {
  it("shares tables and folders for reading only", async () => {
    const connectSpy = vi
      .spyOn(AgentAsksService, "agentPodLinkConnect")
      .mockResolvedValue(undefined as never);
    const links = new PodLinksNamespace(passthroughAdapter);

    await links.connect("pod-1", "pod-2", { tables: ["orders"], folders: ["/specs"] });
    await links.connect("pod-1", "pod-3");

    expect(connectSpy).toHaveBeenNthCalledWith(1, "pod-1", "pod-2", {
      shares: [
        {
          resource_type: "datastore_table",
          resource_name: "orders",
          permission_ids: ["datastore.table.read", "datastore.record.read"],
        },
        { resource_type: "folder", resource_name: "/specs", permission_ids: ["folder.read"] },
      ],
    });
    expect(connectSpy).toHaveBeenNthCalledWith(2, "pod-1", "pod-3", { shares: [] });
  });

  it("disconnects and lists against the pod named", async () => {
    const disconnectSpy = vi
      .spyOn(AgentAsksService, "agentPodLinkDisconnect")
      .mockResolvedValue(undefined as never);
    const listSpy = vi
      .spyOn(AgentAsksService, "agentPodLinkList")
      .mockResolvedValue({ items: [] } as never);
    const askableSpy = vi
      .spyOn(AgentAsksService, "agentAskablePodList")
      .mockResolvedValue({ items: [] } as never);
    const links = new PodLinksNamespace(passthroughAdapter);

    await links.disconnect("pod-1", "pod-2");
    await links.list("pod-1");
    await links.askable("pod-1");

    expect(disconnectSpy).toHaveBeenCalledWith("pod-1", "pod-2");
    expect(listSpy).toHaveBeenCalledWith("pod-1");
    expect(askableSpy).toHaveBeenCalledWith("pod-1");
  });
});

describe("TablesNamespace.columns.update", () => {
  it("sends the column change to the bound pod's table", async () => {
    const updateSpy = vi
      .spyOn(TablesService, "tableColumnUpdate")
      .mockResolvedValue({ name: "issues" } as never);
    const tables = new TablesNamespace(passthroughAdapter, () => "pod-1");

    await tables.columns.update("issues", "status", { options: ["open", "closed", "blocked"] });

    expect(updateSpy).toHaveBeenCalledWith("pod-1", "issues", "status", { options: ["open", "closed", "blocked"] });
  });
});
