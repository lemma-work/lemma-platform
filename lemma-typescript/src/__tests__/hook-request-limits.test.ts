import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, Suspense, act, createElement, startTransition, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LemmaClient } from "../client.js";
import {
  useAgentTask,
  useConversations,
  useDatastoreQuery,
  useFile,
  useFileSearch,
  useFileTree,
  useFiles,
  useFlowRunHistory,
  useFlowSession,
  useForeignKeyOptions,
  useFunctionRun,
  useFunctionRuns,
  useGlobalSearch,
  useJoinedRecords,
  useLiveRecords,
  useMembers,
  useOrganizationMembers,
  useRecordAggregates,
  useRecordForm,
  useRecords,
  useReferencingRecords,
  useRelatedRecords,
  useReverseRelatedRecords,
  useSchedules,
  useTables,
  useWorkflowRun,
  useWorkflowRunWaitAssignments,
  useWorkflowRuns,
  useWorkflowStart,
} from "../react/index.js";

/**
 * How many requests a hook makes when it is used the way people write React:
 * options built inline, a function it returned listed in an effect's
 * dependencies, a query taken straight from an input.
 */

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const MINUTE = 60_000;
const REPLY_MS = 40;
const roots: Root[] = [];

async function render(component: () => null, options: { strict?: boolean } = {}): Promise<void> {
  const root = createRoot(document.createElement("div"));
  roots.push(root);
  const cache = new QueryClient();
  const page = createElement(QueryClientProvider, { client: cache }, createElement(component));
  await act(async () => { root.render(options.strict ? createElement(StrictMode, null, page) : page); });
}

async function pass(ms: number): Promise<void> {
  for (let gone = 0; gone < ms; gone += 50) {
    await act(async () => { await vi.advanceTimersByTimeAsync(50); });
  }
}

/**
 * A client answering any namespace call with what `answer` makes of its path
 * ("records.list") and arguments, and counting the calls.
 */
function fakeClient(answer: (path: string, args: unknown[]) => unknown) {
  const calls: string[] = [];
  const at = (path: string): unknown => new Proxy(() => undefined, {
    get: (_, key) => {
      if (path === "" && key === "podId") return "pod-1";
      if (path === "" && key === "withPod") return () => client;
      if (path === "" && key === "auth") return session;
      if (path === "auth" && key === "session") return session;
      if (path === "auth" && key === "getState") return () => ({ status: "authenticated", user: null });
      if (path === "auth" && key === "subscribe") return () => () => undefined;
      return at(path ? `${path}.${String(key)}` : String(key));
    },
    apply: async (_, __, args: unknown[]) => {
      calls.push(path);
      if (calls.length > 5_000) return new Promise(() => undefined);
      await new Promise((resolve) => { setTimeout(resolve, REPLY_MS); });
      return answer(path, args);
    },
  });
  const session = at("auth");
  const client = at("") as LemmaClient;
  const count = (path?: string) => (path ? calls.filter((call) => call === path) : calls).length;
  return { client, calls, count };
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
});

afterEach(async () => {
  await act(async () => { for (const root of roots.splice(0)) root.unmount(); });
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("a function a hook returned, used in an effect", () => {
  it("useFunctionRun.start runs the function once", async () => {
    const { client, count } = fakeClient((path) => (path.endsWith("start") ? { id: "r1", status: "COMPLETED" } : { items: [] }));
    await render(() => {
      const { start } = useFunctionRun({ client, functionName: "f" });
      useEffect(() => { void start({ day: 1 }); }, [start]);
      return null;
    });
    await pass(2_000);
    expect(count("functions.runs.start")).toBe(1);
  });

  it.each([
    ["useFunctionRun.listRuns", (client: LemmaClient) => useFunctionRun({ client, functionName: "f" }).listRuns],
    ["useWorkflowRun.listRuns", (client: LemmaClient) => useWorkflowRun({ client, workflowName: "w" }).listRuns],
    ["useWorkflowStart.listHistory", (client: LemmaClient) => useWorkflowStart({ client, workflowName: "w" }).listHistory],
  ])("%s reads the list once", async (_, useList) => {
    const { client, calls } = fakeClient(() => ({ items: [], nodes: [] }));
    await render(() => {
      const list = useList(client);
      const [, set] = useState<unknown[]>([]);
      useEffect(() => { void list({ limit: 10 }).then(set); }, [list]);
      return null;
    });
    await pass(2_000);
    expect(calls.filter((call) => call.endsWith("runs.list"))).toHaveLength(1);
  });

  it("useAgentTask.run is one function while its metadata is written inline", async () => {
    const { client } = fakeClient(() => ({ items: [] }));
    const seen = new Set<unknown>();
    let again: (value: number) => void = () => undefined;
    await render(() => {
      again = useState(0)[1];
      seen.add(useAgentTask({ client, metadata: { from: "page" } } as Parameters<typeof useAgentTask>[0]).run);
      return null;
    });
    for (let at = 1; at < 5; at += 1) await act(async () => { again(at); });
    expect(seen.size).toBe(1);
  });
});

/** The page is drawn with something new, and React gives that up for want of
 *  data before it is shown: what is on screen is still the page before. */
async function renderAndGiveUp(use: (value: string) => void, before?: () => Promise<void>): Promise<void> {
  let next: (value: string) => void = () => undefined;
  const never = new Promise<never>(() => undefined);
  const Page = () => {
    const [value, set] = useState("shown");
    next = set;
    use(value);
    if (value !== "shown") throw never;
    return null;
  };
  await render(() => createElement(Suspense, { fallback: null }, createElement(Page)) as never);
  await pass(500);
  await before?.();
  await act(async () => { startTransition(() => { next("given up"); }); });
}

describe("options built inline", () => {
  it("a client scoped to a pod is its holder's own to point elsewhere", async () => {
    const asked: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      asked.push(String(url));
      return new Response(JSON.stringify({ items: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
    }));
    const client = new LemmaClient({ apiUrl: "https://api.example.test", authUrl: "https://auth.example.test", podId: "home", token: "t" });
    const one = client.withPod("a");
    const other = client.withPod("a");
    one.setPodId("b");
    await other.tables.list();
    expect(asked).toEqual([expect.stringContaining("/pods/a/")]);
    expect(client.podId).toBe("home");
  });

  /** A page holding one client, then another for the same pod. */
  async function replaced<T>(use: (client: LemmaClient) => T, answer: (path: string) => unknown, again = 0) {
    const asked: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = new URL(String(url)).pathname;
      asked.push(`${init?.method ?? "GET"} ${path}`);
      return new Response(JSON.stringify(answer(path)), { status: 200, headers: { "Content-Type": "application/json" } });
    }));
    const root = new LemmaClient({ apiUrl: "https://api.example.test", authUrl: "https://auth.example.test", token: "t" });
    const before = root.withPod("a");
    const after = root.withPod("a");
    let give: (client: LemmaClient) => void = () => undefined;
    let held: T | null = null;
    await render(() => {
      const [client, set] = useState(before);
      give = set;
      held = use(client);
      return null;
    });
    await pass(500);
    const read = asked.length;
    await act(async () => { give(after); });
    await pass(500);
    // The same thing asked of the same session: nothing to read again for.
    expect(asked).toHaveLength(read + again);
    const first = asked.splice(0);
    return { before, after, first, asked, held: () => held! };
  }

  it("a hook asks with the client it was given last, not one like it", async () => {
    const page = await replaced((client) => useTables({ client }), () => ({ items: [] }));
    page.before.setPodId("b");
    await act(async () => { void page.held().refresh(); });
    await pass(100);
    expect(page.asked).toEqual([expect.stringContaining("GET /pods/a/")]);
    page.after.setPodId("c");
    await act(async () => { void page.held().refresh(); });
    await pass(100);
    expect(page.asked[1]).toContain("GET /pods/c/");
  });

  it("a form saves with the client it was given last, not one like it", async () => {
    const page = await replaced(
      (client) => useRecordForm({ client, tableName: "t", initialValues: { name: "x" } }),
      (path) => (path.endsWith("/tables/t")
        ? { name: "t", primary_key_column: "id", columns: [{ name: "name", type: "TEXT" }] }
        : { id: "1" }),
    );
    page.before.setPodId("b");
    await act(async () => { void page.held().submit(); });
    await pass(100);
    expect(page.asked.filter((one) => one.startsWith("POST"))).toEqual([expect.stringContaining("POST /pods/a/")]);
  });

  it("a client given in place of another is asked from the first layout effect on", async () => {
    const page = await replaced((client) => {
      const start = useWorkflowStart({ client, workflowName: "w", autoPoll: false });
      const shown = useRef(client);
      useLayoutEffect(() => {
        if (shown.current === client) return;
        shown.current.setPodId("b");
        shown.current = client;
        void start.refreshWorkflow();
      });
      return start;
    }, () => ({ name: "w" }), 1);
    expect(page.first.at(-1)).toContain("GET /pods/a/");
  });

  it("a form tells whoever submitted it how that went", async () => {
    const { client } = fakeClient((path) => (path === "tables.get"
      ? { name: "t", primary_key_column: "id", columns: [{ name: "name", type: "TEXT" }] }
      : { id: "1", name: "x" }));
    const told: string[] = [];
    let change: (value: string) => void = () => undefined;
    let form: ReturnType<typeof useRecordForm> | null = null;
    await render(() => {
      const [who, set] = useState("first");
      change = set;
      form = useRecordForm({ client, tableName: "t", initialValues: { name: "x" }, onSubmitSuccess: () => { told.push(who); } });
      return null;
    });
    await pass(200);
    await act(async () => { void form!.submit(); });
    await act(async () => { change("second"); });
    await pass(200);
    expect(told).toEqual(["first"]);
    await act(async () => { void form!.submit(); });
    await pass(200);
    expect(told).toEqual(["first", "second"]);
  });

  it("a form submitted from a layout effect is the one on screen's", async () => {
    const sent: unknown[] = [];
    const { client } = fakeClient((path, args) => {
      if (path === "tables.get") return { name: "t", primary_key_column: "id", columns: [{ name: "name", type: "TEXT" }] };
      sent.push((args[1] as { input: unknown }).input);
      return { id: "run", output_data: { id: "1", name: "x" } };
    });
    const told: string[] = [];
    let change: (value: string) => void = () => undefined;
    await render(() => {
      const [who, set] = useState("first");
      change = set;
      const { submit } = useRecordForm({
        client,
        tableName: "t",
        initialValues: { name: "x" },
        submitVia: "function",
        submitFunctionInput: (data) => ({ ...data, who }),
        onSubmitSuccess: () => { told.push(who); },
      });
      useLayoutEffect(() => {
        if (who !== "first") void submit();
      }, [who]);
      return null;
    });
    await pass(200);
    await act(async () => { change("second"); });
    await pass(200);
    expect(sent).toEqual([{ name: "x", who: "second" }]);
    expect(told).toEqual(["second"]);
  });

  it.each([
    ["useFile", (client: LemmaClient) => useFile({ client, path: "", enabled: false })],
    ["useFiles", (client: LemmaClient) => useFiles({ client, enabled: false })],
    ["useFileTree", (client: LemmaClient) => useFileTree({ client, enabled: false })],
    ["useTables", (client: LemmaClient) => useTables({ client, enabled: false })],
  ] as [string, (client: LemmaClient) => object][])("%s can be turned off for want of a client", async (_, use) => {
    const none = null as unknown as LemmaClient;
    const given = fakeClient(() => ({ items: [] }));
    let give: (client: LemmaClient) => void = () => undefined;
    let held: Partial<ReturnType<typeof useTables>> = {};
    await render(() => {
      const [client, set] = useState(none);
      give = (next) => set(() => next);
      held = use(client);
      return null;
    });
    await act(async () => { give(given.client); });
    await act(async () => { give(none); });
    await act(async () => { await held.loadMore?.(); });
    expect(given.count()).toBe(0);
  });

  it.each([
    ["useRecords", (client: LemmaClient) => useRecords({ client: client.withPod("p2"), tableName: "t" })],
    ["useConversations", (client: LemmaClient) => useConversations({ client: client.withPod("p2") })],
    ["useTables", (client: LemmaClient) => useTables({ client: client.withPod("p2") })],
    ["useFiles", (client: LemmaClient) => useFiles({ client: client.withPod("p2") })],
    ["useMembers", (client: LemmaClient) => useMembers({ client: client.withPod("p2") })],
    ["useSchedules", (client: LemmaClient) => useSchedules({ client: client.withPod("p2") })],
    ["useWorkflowRuns", (client: LemmaClient) => useWorkflowRuns({ client: client.withPod("p2"), workflowName: "w" })],
    ["useDatastoreQuery", (client: LemmaClient) => useDatastoreQuery({ client: client.withPod("p2"), query: "SELECT 1" })],
    ["useFileSearch", (client: LemmaClient) => useFileSearch({ client: client.withPod("p2"), query: "refund" })],
  ])("%s given client.withPod(...) loads once", async (_, useHook) => {
    const fetched = vi.fn(async () => new Response(JSON.stringify({ items: [] }), { status: 200, headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetched);
    const client = new LemmaClient({ apiUrl: "https://api.example.test", authUrl: "https://auth.example.test", token: "t" });
    await render(() => { useHook(client); return null; });
    await pass(2_000);
    expect(fetched).toHaveBeenCalledTimes(1);
  });

  it("useRecordForm given onError reads the record once, and calls the latest one", async () => {
    const failing = { now: false };
    const { client, count } = fakeClient((path) => {
      if (path === "tables.get") return { name: "t", columns: [], primary_key_column: "id" };
      if (failing.now) throw new Error("gone");
      return { id: "1", title: "x" };
    });
    const heard: number[] = [];
    let form: ReturnType<typeof useRecordForm> | null = null;
    let again: (value: number) => void = () => undefined;
    await render(() => {
      const [tick, set] = useState(0);
      again = set;
      form = useRecordForm({ client, tableName: "t", recordId: "1", onError: () => { heard.push(tick); } });
      return null;
    });
    await pass(2_000);
    expect(count("records.get")).toBe(1);
    await act(async () => { again(7); });
    failing.now = true;
    await act(async () => { void form!.refreshRecord(); });
    await pass(200);
    expect(heard).toEqual([7]);
  });

  it("a form sends what the page on screen makes of it, not one that was never shown", async () => {
    const sent: unknown[] = [];
    const { client } = fakeClient((path, args) => {
      if (path === "tables.get") return { name: "t", columns: [], primary_key_column: "id" };
      if (path === "functions.runs.create") sent.push((args[1] as { input: unknown }).input);
      return { id: "1", output_data: { id: "1" } };
    });
    let form: ReturnType<typeof useRecordForm> | null = null;
    await renderAndGiveUp((value) => {
      const made = useRecordForm({ client, tableName: "t", submitVia: "function", submitFunctionInput: () => ({ from: value }) });
      if (value === "shown") form = made;
    });
    await act(async () => { void form!.submit(); });
    await pass(500);
    expect(sent).toEqual([{ from: "shown" }]);
  });

  it("a task is made the way the page on screen says", async () => {
    const made: unknown[] = [];
    const { client } = fakeClient((path, args) => {
      if (path === "conversations.create") made.push((args[0] as { title: unknown }).title);
      return { id: "c1", items: [] };
    });
    let run: ReturnType<typeof useAgentTask>["run"] | null = null;
    await renderAndGiveUp((title) => {
      const task = useAgentTask({ client, title });
      if (title === "shown") run = task.run;
    });
    await act(async () => { void run!("go").catch(() => undefined); });
    await pass(500);
    expect(made).toEqual(["shown"]);
  });

  it("a filter that is different on every render does not load without end, and is named", async () => {
    let row = 0;
    const { client, count } = fakeClient(() => { row += 1; return { items: [{ id: `r${row}` }], total: 1 }; });
    let tick = 0;
    let list: ReturnType<typeof useRecords> | null = null;
    await render(() => {
      tick += 1;
      list = useRecords({ client, tableName: "t", filters: [{ field: "created_at", op: "gte", value: `now-${tick}` }] });
      return null;
    });
    await pass(MINUTE + 500);
    const burst = count("records.list");
    expect(burst).toBeLessThanOrEqual(40);
    await pass(MINUTE);
    expect(count("records.list") - burst).toBeLessThanOrEqual(20);
    // And what it loads is still shown.
    expect(list!.records).toHaveLength(1);
    expect(list!.isLoading).toBe(false);
    expect(vi.mocked(console.warn).mock.calls.flat().join(" ")).toMatch(/useRecords.*useMemo/);
  });

  it("a filter somebody is changing loads each time", async () => {
    const { client, count } = fakeClient(() => ({ items: [], total: 0 }));
    let set: (value: string) => void = () => undefined;
    await render(() => {
      const [value, change] = useState("a");
      set = change;
      useRecords({ client, tableName: "t", filters: [{ field: "state", op: "eq", value }] });
      return null;
    });
    for (const value of ["b", "c", "d", "e"]) {
      await pass(300);
      await act(async () => { set(value); });
    }
    await pass(100);
    expect(count("records.list")).toBe(5);
    expect(console.warn).not.toHaveBeenCalled();
  });
});

describe("a list that reads its next page when its end is in view", () => {
  type More = { nextPageToken: string | null; loadMore: () => Promise<unknown> };
  const LISTS: [string, (client: LemmaClient) => More][] = [
    ["useRecords", (client) => useRecords({ client, tableName: "t" })],
    ["useFiles", (client) => useFiles({ client })],
    ["useTables", (client) => useTables({ client })],
    ["useSchedules", (client) => useSchedules({ client })],
    ["useMembers", (client) => useMembers({ client })],
    ["useOrganizationMembers", (client) => useOrganizationMembers({ client, organizationId: "o1" })],
    ["useWorkflowRuns", (client) => useWorkflowRuns({ client, workflowName: "w" })],
    ["useFunctionRuns", (client) => useFunctionRuns({ client, functionName: "f" })],
    ["useWorkflowRunWaitAssignments", (client) => useWorkflowRunWaitAssignments({ client })],
  ];

  function endInView(useList: (client: LemmaClient) => More, more: () => unknown) {
    let loads = 0;
    const fake = fakeClient(() => {
      loads += 1;
      return loads === 1 ? { items: [{ id: "1" }], total: 100, next_page_token: "n" } : more();
    });
    const Page = () => {
      const { nextPageToken, loadMore } = useList(fake.client);
      useEffect(() => { if (nextPageToken) void loadMore().catch(() => undefined); }, [nextPageToken, loadMore]);
      return null;
    };
    return { ...fake, Page };
  }

  it.each(LISTS)("%s asks for a page that fails less and less often", async (_, useList) => {
    const { Page, count } = endInView(useList, () => { throw new Error("failed"); });
    await render(Page);
    await pass(5_000);
    expect(count()).toBeGreaterThanOrEqual(3);
    await pass(MINUTE);
    expect(count()).toBeLessThanOrEqual(12);
  });

  function podServer() {
    const asked: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      asked.push(new URL(String(url)).pathname);
      return new Response(JSON.stringify({ items: [{ id: "1" }], total: 9, next_page_token: "n" }), { status: 200, headers: { "Content-Type": "application/json" } });
    }));
    const client = new LemmaClient({ apiUrl: "https://api.example.test", authUrl: "https://auth.example.test", podId: "a", token: "t" });
    return { asked, client };
  }

  it("of an organization's members is not a pod's", async () => {
    const { asked, client } = podServer();
    let list: More | null = null;
    await render(() => { list = useOrganizationMembers({ client, organizationId: "o" }); return null; });
    await pass(200);
    client.setPodId("b");
    let more: unknown;
    await act(async () => { more = await list!.loadMore(); });
    expect(more).toHaveLength(1);
    expect(asked).toHaveLength(2);
  });

  it.each(LISTS.filter(([name]) => name !== "useOrganizationMembers"))("%s asks for it in the pod the list is from", async (_, useList) => {
    const { asked, client } = podServer();
    let list: More | null = null;
    await render(() => { list = useList(client); return null; });
    await pass(200);
    await act(async () => {
      void list!.loadMore();
      client.setPodId("b");
    });
    await pass(200);
    expect(asked).toHaveLength(2);
    expect(asked[1]).toBe(asked[0]);
  });

  it("asks again for one that comes back empty with more promised, less and less often", async () => {
    const { Page, count } = endInView(
      (client) => {
        const list = useRecords({ client, tableName: "t" });
        return { nextPageToken: list.records.length < list.total ? "offset" : null, loadMore: list.loadMore };
      },
      () => ({ items: [], total: 100 }),
    );
    await render(Page);
    await pass(MINUTE);
    expect(count()).toBeLessThanOrEqual(12);
  });

  it("goes on at once when the pages come", async () => {
    let page = 0;
    const { Page, count } = endInView(
      (client) => useRecords({ client, tableName: "t" }),
      () => { page += 1; return { items: [{ id: `p${page}` }], total: 100, next_page_token: page < 5 ? `n${page}` : null }; },
    );
    await render(Page);
    await pass(1_000);
    expect(count()).toBe(6);
  });

  it("reads the page once the server is back", async () => {
    let failing = true;
    let rows = 0;
    const { Page } = endInView(
      (client) => { const list = useRecords({ client, tableName: "t" }); rows = list.records.length; return list; },
      () => { if (failing) throw new Error("failed"); return { items: [{ id: "2" }], total: 2, next_page_token: null }; },
    );
    await render(Page);
    await pass(3_000);
    failing = false;
    await pass(5_000);
    expect(rows).toBe(2);
  });
});

describe("a page waited for when the list becomes another", () => {
  type Paged = { loadMore: () => Promise<unknown>; isLoadingMore: boolean };
  /** A page that failed once, asked for again and waiting its turn when
   *  `change` comes. Answers the pages asked for after that. */
  async function waiting<T extends Paged>(
    useList: (value: string) => T,
    failing: { page: boolean },
    calls: string[],
  ): Promise<{ list: () => T; asked: string[] }> {
    let list: T | null = null;
    let change: (value: string) => void = () => undefined;
    await render(() => {
      const [value, set] = useState("before");
      change = set;
      list = useList(value);
      return null;
    });
    await pass(200);
    failing.page = true;
    await act(async () => { void list!.loadMore(); });
    await pass(100);
    await act(async () => { void list!.loadMore(); });
    expect(list!.isLoadingMore).toBe(true);
    failing.page = false;
    const before = calls.length;
    await act(async () => { change("after"); });
    await pass(5_000);
    expect(list!.isLoadingMore).toBe(false);
    return { list: () => list!, asked: calls.slice(before) };
  }

  /** Its pages say which client, pod and page they are, and which comes next
   *  is the same whatever the list. */
  function pages(name: string, failing: { page: boolean }, calls: string[], podId = "pod-1"): LemmaClient {
    const list = (given: { pageToken?: string; offset?: number } = {}) => {
      const at = given.pageToken ?? given.offset ?? "first";
      calls.push(`${name}:${at}`);
      return new Promise((resolve, reject) => { setTimeout(() => {
        if (failing.page && at !== "first" && at !== 0) reject(new Error("failed"));
        else resolve({ items: [{ id: `${name}:${at}`, name: `${name}:${at}` }], total: 9, next_page_token: given.offset === undefined ? "2" : null });
      }, REPLY_MS); });
    };
    return {
      podId,
      auth: {},
      withPod: (other: string) => pages(`${name}/${other}`, failing, calls, other),
      tables: { list },
      records: { list: (_table: string, given: { offset?: number }) => list(given) },
      podMembers: { list: (_pod: string, given: { pageToken?: string }) => list(given) },
    } as unknown as LemmaClient;
  }

  it("is not added to another client's list", async () => {
    const failing = { page: false };
    const calls: string[] = [];
    const clients = { before: pages("a", failing, calls), after: pages("b", failing, calls) };
    const { list, asked } = await waiting((value) => useTables({ client: clients[value as "before" | "after"] }), failing, calls);
    expect(asked).toEqual(["b:first"]);
    expect(list().tables.map((table) => table.name)).toEqual(["b:first"]);
  });

  it("is not added to another pod's list, when only the client says which pod", async () => {
    const failing = { page: false };
    const calls: string[] = [];
    const root = pages("root", failing, calls);
    const scoped = { before: root.withPod("p1"), after: root.withPod("p2") };
    const { list, asked } = await waiting((value) => useTables({ client: scoped[value as "before" | "after"] }), failing, calls);
    expect(asked).toEqual(["root/p2:first"]);
    expect(list().tables).toHaveLength(1);
  });

  it("is not added to rows read from somewhere else", async () => {
    const failing = { page: false };
    const calls: string[] = [];
    const client = pages("a", failing, calls);
    const { list, asked } = await waiting(
      (value) => useRecords({ client, tableName: "t", offset: value === "before" ? 0 : 100 }),
      failing,
      calls,
    );
    expect(asked).toEqual(["a:100"]);
    expect(list().records).toEqual([{ id: "a:100", name: "a:100" }].map((row) => expect.objectContaining({ id: row.id })));
  });

  /** The first page read, the next asked for, and the list read again as
   *  another before that is answered. */
  async function readAgain<T extends { loadMore: () => Promise<unknown>; isLoadingMore: boolean }>(
    useList: (client: LemmaClient) => T,
    again: (list: T) => Promise<unknown>,
    failing: boolean,
  ) {
    let refuse = false;
    const { client, calls } = fakeClient(async (_path, args) => {
      const given = args.at(-1) as { pageToken?: string; directoryPath?: string; filters?: { value: string }[] };
      const of = given.filters?.[0].value ?? given.directoryPath ?? "/";
      if (refuse && given.pageToken) throw new Error("failed");
      if (given.pageToken) await new Promise((resolve) => { setTimeout(resolve, 300); });
      return { items: [{ id: `${of}:${given.pageToken ?? "first"}` }], total: 9, next_page_token: "same" };
    });
    let list: T | null = null;
    await render(() => { list = useList(client); return null; });
    await pass(200);
    if (failing) {
      refuse = true;
      await act(async () => { void list!.loadMore(); });
      await pass(100);
      refuse = false;
    }
    await act(async () => { void list!.loadMore(); });
    const before = calls.length;
    await act(async () => { void again(list!); });
    await pass(3_000);
    expect(list!.isLoadingMore).toBe(false);
    const asked = calls.length - before;
    await act(async () => { void list!.loadMore(); });
    await pass(400);
    // What is asked for next is the first ask of a new list, not a repeat.
    expect(calls.length - before).toBe(asked + 1);
    return { asked, list: () => list! };
  }
  const byFilter = (client: LemmaClient) => useRecords({ client, tableName: "t" });
  const toNew = (list: ReturnType<typeof useRecords>) => list.refresh({ filters: [{ field: "f", op: "eq", value: "new" }] });

  it.each([["waiting its turn", true], ["on its way", false]])("is not added to records read again, %s", async (_, failing) => {
    const { asked, list } = await readAgain(byFilter, toNew, failing);
    expect(asked).toBe(1);
    expect(list().records.map((row) => row.id)).toEqual(["new:first", "/:same"]);
  });

  it.each([["waiting its turn", true], ["on its way", false]])("is not added to files read again, %s", async (_, failing) => {
    const { asked, list } = await readAgain((client) => useFiles({ client }), (files) => files.refresh({ directoryPath: "/new" }), failing);
    expect(asked).toBe(1);
    expect(list().files.map((file) => file.id)).toEqual(["/new:first", "/:same"]);
  });

  it("is not asked for once the list is turned off", async () => {
    const failing = { page: false };
    const calls: string[] = [];
    const client = pages("a", failing, calls);
    const { list, asked } = await waiting((value) => useMembers({ client, enabled: value === "before" }), failing, calls);
    expect(asked).toEqual([]);
    expect(list().members).toHaveLength(1);
  });

  it("still comes when another list was drawn meanwhile and never shown", async () => {
    let failing = false;
    const { client } = fakeClient(() => {
      if (failing) throw new Error("failed");
      return { items: [{ id: "1" }], total: 9, next_page_token: "2" };
    });
    let list: ReturnType<typeof useRecords> | null = null;
    let more: Promise<unknown[]> = Promise.resolve([]);
    await renderAndGiveUp((value) => {
      const drawn = useRecords({ client, tableName: value });
      if (value === "shown") list = drawn;
    }, async () => {
      failing = true;
      await act(async () => { void list!.loadMore(); });
      await pass(200);
      failing = false;
      await act(async () => { more = list!.loadMore(); });
    });
    await pass(2_000);
    await expect(more).resolves.toHaveLength(1);
  });
});

describe("a list that is read again on every change", () => {
  function live() {
    let change: () => void = () => undefined;
    const fake = fakeClient(() => ({ items: [], total: 0 }));
    const client = new Proxy(fake.client, {
      get: (target, key) => (key === "datastore"
        ? { watchChanges: (options: { onChange: (frame: unknown) => void }) => {
          change = () => options.onChange({ operation: "update", record_id: "1", payload: {} });
          return { close: () => undefined, closed: false };
        } }
        : Reflect.get(target, key)),
    });
    return { ...fake, client, change: () => { change(); } };
  }

  it("is not read once per change, and is read after the last of them", async () => {
    const { client, count, change } = live();
    await render(() => { useLiveRecords({ client, tableName: "t", reconcile: "refetch" }); return null; });
    await pass(500);
    const before = count("records.list");
    for (let at = 0; at < 100; at += 1) {
      change();
      await pass(200);
    }
    const during = count("records.list") - before;
    expect(during).toBeGreaterThanOrEqual(8);
    expect(during).toBeLessThanOrEqual(15);
    await pass(5_000);
    const settled = count("records.list");
    change();
    await pass(300);
    expect(count("records.list")).toBe(settled + 1);
  });

  it("waits while nobody is looking, then catches up once", async () => {
    const { client, count, change } = live();
    const shown = vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
    await render(() => { useLiveRecords({ client, tableName: "t", reconcile: "refetch" }); return null; });
    await pass(500);
    const before = count("records.list");
    shown.mockReturnValue("hidden");
    for (let at = 0; at < 20; at += 1) {
      change();
      await pass(200);
    }
    expect(count("records.list")).toBe(before);
    shown.mockReturnValue("visible");
    await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
    await pass(2_000);
    expect(count("records.list")).toBe(before + 1);
  });
});

describe("a search taken from an input", () => {
  const SEARCHES: [string, number, (client: LemmaClient, query: string) => unknown][] = [
    ["useGlobalSearch", 3, (client, query) => useGlobalSearch({
      client,
      query,
      tables: ["a", "b"].map((tableName) => ({ tableName, searchFields: ["name"] })),
    })],
    ["useFileSearch", 1, (client, query) => useFileSearch({ client, query })],
    ["useForeignKeyOptions", 2, (client, search) => useForeignKeyOptions({ client, tableName: "t", columnName: "team_id", search })],
  ];

  it.each(SEARCHES)("%s searches once the typing stops", async (_, perSearch, useSearch) => {
    const { client, count } = fakeClient((path) => (path === "tables.get"
      ? { name: "t", columns: [{ name: "team_id", foreign_key: { references: "teams.id" } }] }
      : { items: [], total: 0 }));
    let type: (value: string) => void = () => undefined;
    await render(() => {
      const [query, set] = useState("re");
      type = set;
      useSearch(client, query);
      return null;
    });
    await pass(150);
    // What it is opened with is searched for straight away.
    expect(count()).toBe(perSearch);
    const text = "refund policy";
    for (let end = 3; end <= text.length; end += 1) {
      await act(async () => { type(text.slice(0, end)); });
      await pass(100);
    }
    await pass(500);
    expect(count()).toBe(perSearch * 2);
  });

  const SWITCHED: [string, (client: LemmaClient, query: string, autoLoad: boolean) => { isLoading: boolean }][] = [
    ["useGlobalSearch", (client, query, autoLoad) => useGlobalSearch({ client, query, autoLoad, tables: [{ tableName: "a", searchFields: ["name"] }] })],
    ["useFileSearch", (client, query, autoLoad) => useFileSearch({ client, query, autoLoad })],
    ["useForeignKeyOptions", (client, search, autoLoad) => useForeignKeyOptions({ client, tableName: "t", columnName: "team_id", search, autoLoad })],
  ];

  it.each(SWITCHED)("%s is not loading once the search it was waiting to make is called off", async (_, useSearch) => {
    const { client } = fakeClient((path) => (path === "tables.get" ? { name: "t", columns: [] } : { items: [], total: 0 }));
    let set: (value: { query: string; autoLoad: boolean }) => void = () => undefined;
    let search: { isLoading: boolean } | null = null;
    await render(() => {
      const [given, change] = useState({ query: "re", autoLoad: true });
      set = change;
      search = useSearch(client, given.query, given.autoLoad);
      return null;
    });
    await pass(300);
    await act(async () => { set({ query: "refund", autoLoad: true }); });
    await pass(100);
    expect(search!.isLoading).toBe(true);
    await act(async () => { set({ query: "refund", autoLoad: false }); });
    await pass(1_000);
    expect(search!.isLoading).toBe(false);
  });
});

describe("a search asked for outright", () => {
  type Searching = { isLoading: boolean };
  /** Opened on "re", then "refund" is typed and `outright` called before it
   *  is searched for. */
  async function overTyping<T extends Searching>(
    use: (client: LemmaClient, query: string) => T,
    outright: (search: T) => Promise<unknown>,
    afterMs: number,
    takesMs: (query: string) => number = () => 0,
  ) {
    const searched: string[] = [];
    const { client } = fakeClient(async (path, args) => {
      if (path === "tables.get") return { name: "t", columns: [{ name: "team_id", foreign_key: { references: "teams.id" } }] };
      const query = path === "records.list" ? "options" : String(args[0]).match(/re(?!f)|refund|policy/)![0];
      searched.push(query);
      await new Promise((resolve) => { setTimeout(resolve, takesMs(query)); });
      return { items: [{ id: query, path: query }], total: 1 };
    });
    let held: T | null = null;
    let type: (value: string) => void = () => undefined;
    await render(() => {
      const [query, set] = useState("re");
      type = set;
      held = use(client, query);
      return null;
    });
    await pass(200);
    searched.length = 0;
    await act(async () => { type("refund"); });
    await pass(afterMs);
    await act(async () => { void outright(held!); });
    await pass(2_000);
    expect(held!.isLoading).toBe(false);
    return { searched, held: held! as T };
  }
  const files = (client: LemmaClient, query: string) => useFileSearch({ client, query });
  const everything = (client: LemmaClient, query: string) => useGlobalSearch({
    client, query, files: false, tables: [{ tableName: "a", searchFields: ["name"] }],
  });

  it("is the last one made, whatever had been typed: useFileSearch", async () => {
    const { searched, held } = await overTyping(files, (list) => list.search({ query: "policy" }), 100);
    expect(searched).toEqual(["policy"]);
    expect(held.results).toEqual([expect.objectContaining({ path: "policy" })]);
  });

  it("is the last one made, whatever had been typed: useGlobalSearch", async () => {
    const { searched, held } = await overTyping(everything, (list) => list.search({ query: "policy" }), 100);
    expect(searched).toEqual(["policy"]);
    expect(held.results).toEqual([expect.objectContaining({ id: "policy" })]);
  });

  it("is the last one made, whatever had been typed: useForeignKeyOptions", async () => {
    const { searched } = await overTyping(
      (client, search) => useForeignKeyOptions({ client, tableName: "t", columnName: "team_id", search }),
      (list) => list.refresh(),
      100,
    );
    expect(searched).toEqual(["options"]);
  });

  it("is what is shown, though the one for what was typed is answered later", async () => {
    const { searched, held } = await overTyping(
      files,
      (list) => list.search({ query: "policy" }),
      350,
      (query) => (query === "refund" ? 1_000 : 0),
    );
    expect(searched).toEqual(["refund", "policy"]);
    expect(held.results).toEqual([expect.objectContaining({ path: "policy" })]);
  });
});

describe("the same thing asked for twice", () => {
  /** Every path asked of a server whose tables refer to one another, each
   *  answer taking a moment. */
  function tablesServer() {
    const asked: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const path = new URL(String(url)).pathname;
      asked.push(path);
      await new Promise((resolve) => { setTimeout(resolve, REPLY_MS); });
      const name = path.split("/tables/")[1];
      const body = path.endsWith("/tables") ? { items: [{ name: "t0" }, { name: "notes" }] }
        : name === "notes" ? { name, columns: [{ name: "parent_id", foreign_key: { references: "t0.id" } }] }
          : name === "t0" ? { name, columns: [] }
            : path.includes("/records/") ? { id: "r" } : { items: [], total: 0 };
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    }));
    const client = new LemmaClient({ apiUrl: "https://api.example.test", authUrl: "https://auth.example.test", podId: "a", token: "t" });
    const show = () => render(() => { useReverseRelatedRecords({ client, tableName: "t0", recordId: "r" }); return null; });
    const lists = () => asked.filter((path) => path.endsWith("/tables")).length;
    return { asked, client, show, lists };
  }

  it("the tables one person was shown are not what the next is answered with", async () => {
    const { client, show, lists } = tablesServer();
    await show();
    await pass(500);
    await show();
    await pass(500);
    expect(lists()).toBe(1);
    await act(async () => { await client.auth.signOut(); });
    await show();
    await pass(500);
    expect(lists()).toBe(2);
  });

  it("nor when they sign out of a session that had been refused", async () => {
    const { client, show, lists } = tablesServer();
    client.auth.markUnauthenticated();
    await show();
    await pass(500);
    await act(async () => { await client.auth.signOut(); });
    await show();
    await pass(500);
    expect(lists()).toBe(2);
  });

  it.each([
    ["useReverseRelatedRecords", 5, (client: LemmaClient) => useReverseRelatedRecords({ client, tableName: "t0", recordId: "r" })],
    ["useReferencingRecords", 2, (client: LemmaClient) => useReferencingRecords({ client, table: "notes", foreignKey: "parent_id", recordId: "r" })],
    ["useRelatedRecords", 2, (client: LemmaClient) => useRelatedRecords({ client, tableName: "notes", include: [{ foreignKey: "parent_id" }] })],
    ["useJoinedRecords", 2, (client: LemmaClient) => useJoinedRecords({ client, baseTable: "notes", joins: [{ table: "t0", on: "parent_id" }] })],
    ["useForeignKeyOptions", 2, (client: LemmaClient) => useForeignKeyOptions({ client, tableName: "notes", columnName: "parent_id" })],
  ] as [string, number, (client: LemmaClient) => unknown][])("%s reads all it needs from the pod it began in", async (_, reads, use) => {
    const { asked, client } = tablesServer();
    await render(() => { use(client); return null; });
    client.setPodId("b");
    await pass(500);
    expect(asked.length).toBeGreaterThanOrEqual(reads);
    expect(asked.filter((path) => !path.startsWith("/pods/a/"))).toEqual([]);
  });

  it("twenty rows looking for what refers to them read the tables once between them", async () => {
    const { client, count } = fakeClient((path, args) => {
      if (path === "tables.list") return { items: Array.from({ length: 50 }, (_, at) => ({ name: `t${at}` })) };
      if (path === "tables.get") {
        return { name: args[0], columns: args[0] === "t1" ? [{ name: "parent_id", foreign_key: { references: "t0.id" } }] : [] };
      }
      return path === "records.get" ? { id: args[1] } : { items: [], total: 0 };
    });
    const lists: ReturnType<typeof useReverseRelatedRecords>[] = [];
    for (let row = 0; row < 20; row += 1) {
      await render(() => { lists[row] = useReverseRelatedRecords({ client, tableName: "t0", recordId: `r${row}` }); return null; });
    }
    await pass(1_000);
    expect(count("records.list")).toBe(20);
    expect(count("tables.list")).toBe(1);
    expect(count("tables.get")).toBe(50);
    // Asked to look again, it does.
    await act(async () => { void lists[0].refresh(); });
    await pass(500);
    expect(count("tables.get")).toBe(100);
  });

  it("a client pointed at another pod is not answered with the tables of the one before", async () => {
    const pod = { now: "a" };
    const fake = fakeClient((path, args) => {
      if (path === "tables.list") return { items: [{ name: "t0" }, { name: `${pod.now}-notes` }] };
      if (path === "tables.get") {
        return { name: args[0], columns: args[0] === "t0" ? [] : [{ name: "parent_id", foreign_key: { references: "t0.id" } }] };
      }
      return path === "records.get" ? { id: args[1] } : { items: [], total: 0 };
    });
    const looking = (at: () => string): LemmaClient => new Proxy(fake.client, {
      get: (target, key) => (key === "podId" ? at() : key === "withPod" ? (id: string) => looking(() => id) : Reflect.get(target, key)),
    });
    const client = looking(() => pod.now);
    const lists: ReturnType<typeof useReverseRelatedRecords>[] = [];
    for (const at of [0, 1]) {
      await render(() => { lists[at] = useReverseRelatedRecords({ client, tableName: "t0", recordId: "r" }); return null; });
      await pass(500);
      pod.now = "b";
    }
    expect(lists.map((list) => list.relations.map((relation) => relation.tableName))).toEqual([["a-notes"], ["b-notes"]]);
  });

  it("a run history is listed once when it opens on a run", async () => {
    const { client, count } = fakeClient((path) => (path.endsWith("runs.get") ? { id: "r1", status: "COMPLETED" } : { items: [] }));
    await render(() => {
      const session = useFlowSession({ client, flowName: "w", runId: "r1" });
      useFlowRunHistory({ session, flowName: "w" });
      return null;
    });
    await pass(1_000);
    expect(count("workflows.runs.list")).toBe(1);
  });
});

describe("what the pacing must leave alone", () => {
  type Paced = { isLoading: boolean; refresh: () => Promise<unknown> };
  const PACED: [string, (client: LemmaClient, value: number, autoLoad: boolean) => Paced][] = [
    ["useRecords", (client, value, autoLoad) => useRecords({ client, tableName: "t", filters: [{ field: "f", op: "eq", value }], autoLoad })],
    ["useDatastoreQuery", (client, value, autoLoad) => useDatastoreQuery({ client, query: `select ${value}`, autoLoad })],
    ["useRecordAggregates", (client, value, autoLoad) => useRecordAggregates({ client, tableName: "t", metrics: [{ key: "n", op: "count" }], limit: value + 1, autoLoad })],
    ["useJoinedRecords", (client, value, autoLoad) => useJoinedRecords({ client, query: { from: `t${value}` }, autoLoad })],
  ];

  /** More changes of options than are read at once, so that the last one waits. */
  async function waiting<T extends Paced>(use: (client: LemmaClient, value: number, autoLoad: boolean) => T) {
    const { client, calls, count } = fakeClient((_path, args) => ({ items: [{ id: args[0] }], total: 1 }));
    let change: (value: number) => void = () => undefined;
    let auto: (value: boolean) => void = () => undefined;
    let held: T | null = null;
    await render(() => {
      const [value, set] = useState(0);
      const [autoLoad, setAuto] = useState(true);
      change = set;
      auto = setAuto;
      held = use(client, value, autoLoad);
      return null;
    });
    for (let value = 0; value < 60; value += 1) await act(async () => { change(value); });
    expect(count()).toBeLessThan(60);
    expect(held!.isLoading).toBe(true);
    return { calls, count, stop: () => act(async () => { auto(false); }), held: () => held! };
  }

  it.each(PACED)("%s is not left loading when it is told to stop", async (_, use) => {
    const { count, stop, held } = await waiting(use);
    const read = count();
    await stop();
    await pass(200);
    expect(held().isLoading).toBe(false);
    await pass(10_000);
    expect(count()).toBe(read);
  });

  it.each(PACED)("%s does not read by itself what was waiting once it is told to read", async (_, use) => {
    const { count, held } = await waiting(use);
    const read = count();
    await act(async () => { void held().refresh(); });
    await pass(10_000);
    expect(count()).toBe(read + 1);
    expect(held().isLoading).toBe(false);
  });

  it.each([["another query", "select other", 1], ["none", " ", 0]])("what was asked for outright stays on screen: %s", async (_, query, reads) => {
    const { count, held } = await waiting((client, value) => useDatastoreQuery({ client, query: `select ${value}` }));
    const read = count();
    await act(async () => { void held().refresh({ query }); });
    await pass(200);
    const shown = held().items;
    await pass(10_000);
    expect(count()).toBe(read + reads);
    expect(held().items).toBe(shown);
    expect(shown).toHaveLength(reads);
    expect(held().isLoading).toBe(false);
  });

  const row = (id: unknown) => ({ id });

  it("the next page comes as fast after a refresh as it did the first time", async () => {
    const rows = Array.from({ length: 30 }, (_, index) => row(index));
    const { client } = fakeClient((_, args) => {
      const from = (args[1] as { offset?: number }).offset ?? 0;
      return { items: rows.slice(from, from + 20), total: 30, next_page_token: null };
    });
    let list: ReturnType<typeof useRecords> | null = null;
    await render(() => { list = useRecords({ client, tableName: "t" }); return null; });
    await pass(200);
    for (let round = 0; round < 6; round += 1) {
      await act(async () => { void list!.loadMore(); });
      await pass(100);
      expect(list!.records).toHaveLength(30);
      await act(async () => { void list!.refresh(); });
      await pass(100);
      expect(list!.records).toHaveLength(20);
    }
  });

  it("another list does not wait for the page of the one before it", async () => {
    const { client } = fakeClient((_, args) => {
      const asked = args[1] as { pageToken?: string; filters: { value: string }[] };
      if (asked.pageToken === "a-2") throw new Error("Failed");
      return { items: [row(asked.filters[0].value + (asked.pageToken ?? ""))], total: 9, next_page_token: `${asked.filters[0].value}-2` };
    });
    let list: ReturnType<typeof useRecords> | null = null;
    let choose: (value: string) => void = () => undefined;
    await render(() => {
      const [value, setValue] = useState("a");
      choose = setValue;
      list = useRecords({ client, tableName: "t", filters: [{ field: "n", op: "eq", value }] as never });
      return null;
    });
    await pass(200);
    for (let ask = 0; ask < 4; ask += 1) {
      await act(async () => { void list!.loadMore(); });
      await pass(10_000);
    }
    await act(async () => { void list!.loadMore(); });
    await pass(100);
    await act(async () => { choose("b"); });
    await pass(200);
    expect(list!.isLoadingMore).toBe(false);
    await act(async () => { void list!.loadMore(); });
    await pass(200);
    expect(list!.records).toHaveLength(2);
  });

  it("typing into a filter shows the rows for what was typed, and is not called a loop", async () => {
    const warned = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const { client } = fakeClient((_, args) => ({
      items: [row((args[1] as { filters: { value: string }[] }).filters[0].value)], total: 1, next_page_token: null,
    }));
    let list: ReturnType<typeof useRecords> | null = null;
    let type: (value: string) => void = () => undefined;
    await render(() => {
      const [value, setValue] = useState("");
      type = setValue;
      list = useRecords({ client, tableName: "t", filters: [{ field: "n", op: "ilike", value }] as never });
      return null;
    });
    await pass(200);
    const words = "a warehouse on north street";
    for (let typed = 1; typed <= words.length; typed += 1) {
      await act(async () => { type(words.slice(0, typed)); });
      await pass(100);
    }
    await pass(100);
    expect(list!.records).toEqual([row(words)]);
    expect(list!.isLoading).toBe(false);
    expect(warned).not.toHaveBeenCalled();
  });

  it("rows that are not yet the answer are said to be loading", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const { client } = fakeClient((_, args) => ({
      items: [row((args[1] as { filters: { value: string }[] }).filters[0].value)], total: 1, next_page_token: null,
    }));
    let list: ReturnType<typeof useRecords> | null = null;
    let type: (value: string) => void = () => undefined;
    await render(() => {
      const [value, setValue] = useState("");
      type = setValue;
      list = useRecords({ client, tableName: "t", filters: [{ field: "n", op: "ilike", value }] as never });
      return null;
    });
    await pass(200);
    // A key held down.
    for (let change = 1; change <= 80; change += 1) {
      await act(async () => { type(String(change)); });
      await pass(50);
    }
    for (let at = 0; at < 5_000; at += 50) {
      if ((list!.records[0] as { id: string }).id !== "80") expect(list!.isLoading).toBe(true);
      await pass(50);
    }
    expect(list!.records).toEqual([row("80")]);
    expect(list!.isLoading).toBe(false);
  });

  it("a slow answer to an earlier filter is not shown for a later one", async () => {
    const seen: unknown[] = [];
    let slowMs = 0;
    const { client, count } = fakeClient(async (_, args) => {
      await new Promise((resolve) => { setTimeout(resolve, slowMs); });
      return { items: [row((args[1] as { filters: { value: string }[] }).filters[0].value)], total: 1, next_page_token: null };
    });
    let type: (value: string) => void = () => undefined;
    await render(() => {
      const [value, setValue] = useState("");
      type = setValue;
      const list = useRecords({ client, tableName: "t", filters: [{ field: "n", op: "ilike", value }] as never });
      seen.push((list.records[0] as { id: string } | undefined)?.id);
      return null;
    });
    await pass(200);
    // A key held down until the reads have to wait their turn.
    for (let change = 1; change <= 60; change += 1) {
      await act(async () => { type(String(change)); });
      await pass(50);
    }
    slowMs = 200;
    // The read for the last of them begins, and is still out when it changes.
    const before = count();
    while (count() === before) await pass(50);
    await act(async () => { type("wanted"); });
    seen.length = 0;
    await pass(5_000);
    expect(new Set(seen).has("60")).toBe(false);
    expect(seen.at(-1)).toBe("wanted");
  });

  it("a workflow started once by an effect is followed to its end in strict mode", async () => {
    let looks = 0;
    const { client } = fakeClient((path) => (path === "workflows.runs.get"
      ? { id: "r", status: (looks += 1) > 2 ? "COMPLETED" : "RUNNING" }
      : { id: "r", status: "RUNNING", items: [] }));
    let run: ReturnType<typeof useWorkflowRun> | null = null;
    await render(() => {
      run = useWorkflowRun({ client, workflowName: "w" } as never);
      const started = useRef(false);
      const { start } = run;
      useEffect(() => {
        if (started.current) return;
        started.current = true;
        void start();
      }, [start]);
      return null;
    }, { strict: true });
    await pass(20_000);
    expect(run!.status).toBe("COMPLETED");
  });

  it("a history closed and opened again is read again", async () => {
    const { client, count } = fakeClient((path) => (path === "workflows.runs.list" ? { items: [] } : { id: "r", status: "COMPLETED" }));
    let open: (value: boolean) => void = () => undefined;
    await render(() => {
      const [autoRefresh, setAutoRefresh] = useState(true);
      open = setAutoRefresh;
      const session = useFlowSession({ client, flowName: "w" });
      useFlowRunHistory({ session, flowName: "w", autoRefresh });
      return null;
    });
    await pass(200);
    const before = count("workflows.runs.list");
    await act(async () => { open(false); });
    await pass(200);
    await act(async () => { open(true); });
    await pass(200);
    expect(count("workflows.runs.list")).toBe(before + 1);
  });
});
