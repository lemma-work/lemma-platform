import type { IncomingMessage, ServerResponse } from "node:http";

import type { Plugin } from "vite";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AuthManager, clearTestingToken, setTestingToken } from "../auth.js";
import { DEV_TOKEN_PATH, devTokenSource } from "../dev-token.js";
import { HttpClient } from "../http.js";
import { lemmaDevAuth, type DevServerLike } from "../vite/index.js";

// The plugin is typed structurally so `lemma-sdk/vite` compiles without vite;
// this is what proves Vite still accepts it. (Test files are typechecked by
// tsconfig.test.json.)
const _acceptedByVite: Plugin = lemmaDevAuth();
void _acceptedByVite;

type Handler = (req: IncomingMessage, res: ServerResponse, next: () => void) => void | Promise<void>;

function serve(plugin: ReturnType<typeof lemmaDevAuth>, port = 5173): { handler: Handler | null } {
  const mounted: { handler: Handler | null } = { handler: null };
  const server: DevServerLike = {
    middlewares: {
      use(path: string, handler: Handler) {
        expect(path).toBe(DEV_TOKEN_PATH);
        mounted.handler = handler;
      },
    },
    httpServer: { address: () => ({ address: "127.0.0.1", family: "IPv4", port }) },
  };
  plugin.configureServer(server);
  return mounted;
}

interface Answer {
  status: number;
  body: string;
  headers: Record<string, string>;
}

async function call(handler: Handler, headers: Record<string, string>, method = "GET"): Promise<Answer> {
  const answer: Answer = { status: 200, body: "", headers: {} };
  const res = {
    set statusCode(value: number) {
      answer.status = value;
    },
    setHeader(name: string, value: string) {
      answer.headers[name.toLowerCase()] = value;
    },
    end(body?: string) {
      answer.body = body ?? "";
    },
  } as unknown as ServerResponse;
  await handler({ method, headers } as IncomingMessage, res, () => undefined);
  return answer;
}

describe("lemmaDevAuth", () => {
  it("applies only to vite serve", () => {
    expect(lemmaDevAuth().apply).toBe("serve");
  });

  it("hands the token to its own page", async () => {
    const { handler } = serve(lemmaDevAuth({ run: async () => "tok-1\n" }));
    const answer = await call(handler!, { host: "127.0.0.1:5173", "sec-fetch-site": "same-origin" });
    expect(answer).toMatchObject({ status: 200, body: "tok-1" });
    expect(answer.headers["cache-control"]).toBe("no-store");
  });

  it("runs the configured command without a shell", async () => {
    // A shell would expand $(echo injected); without one it is a plain word.
    const command = `${process.execPath} -e process.stdout.write(process.argv[1]) $(echo injected)`;
    const { handler } = serve(lemmaDevAuth({ command }));
    const answer = await call(handler!, { host: "127.0.0.1:5173", "sec-fetch-site": "same-origin" });
    expect(answer).toMatchObject({ status: 200, body: "$(echo" });
  });

  it.each([
    ["a foreign Host (DNS rebinding)", { host: "evil.test:5173" }],
    ["another port", { host: "127.0.0.1:9999" }],
    ["a foreign Origin", { host: "localhost:5173", origin: "https://evil.test" }],
    ["a cross-site fetch", { host: "localhost:5173", "sec-fetch-site": "cross-site" }],
  ])("refuses %s with 403", async (_label, headers) => {
    const run = vi.fn(async () => "tok");
    const { handler } = serve(lemmaDevAuth({ run }));
    const answer = await call(handler!, headers);
    expect(answer.status).toBe(403);
    expect(answer.body).toBe("");
    expect(run).not.toHaveBeenCalled();
  });

  it("refuses anything but GET", async () => {
    const { handler } = serve(lemmaDevAuth({ run: async () => "tok" }));
    expect((await call(handler!, { host: "localhost:5173" }, "POST")).status).toBe(403);
  });

  it("answers 503 when the CLI has no token", async () => {
    const { handler } = serve(
      lemmaDevAuth({
        run: async () => {
          throw new Error("not logged in");
        },
      }),
    );
    const answer = await call(handler!, { host: "localhost:5173" });
    expect(answer.status).toBe(503);
    expect(answer.body).toBe("");
  });

  it("asks the CLI once for requests that arrive together", async () => {
    let release: (value: string) => void = () => undefined;
    const run = vi.fn(() => new Promise<string>((resolve) => (release = resolve)));
    const plugin = lemmaDevAuth({ run });
    const { handler } = serve(plugin);
    const answers = Promise.all([
      call(handler!, { host: "localhost:5173" }),
      call(handler!, { host: "localhost:5173" }),
      plugin.transformIndexHtml(),
    ]);
    release("tok-shared");
    const [first, second, tags] = await answers;
    expect(run).toHaveBeenCalledTimes(1);
    expect(first.body).toBe("tok-shared");
    expect(second.body).toBe("tok-shared");
    expect(tags?.[0].children).toContain('"tok-shared"');
  });

  it("asks the CLI again after it had no token", async () => {
    let calls = 0;
    const plugin = lemmaDevAuth({
      run: async () => {
        calls += 1;
        if (calls === 1) throw new Error("not logged in");
        return "tok-2\n";
      },
    });
    expect(await plugin.transformIndexHtml()).toBeUndefined();
    expect((await plugin.transformIndexHtml())?.[0].children).toContain('"tok-2"');
    expect(calls).toBe(2);
  });

  it("runs the command it is given", async () => {
    const command = `${JSON.stringify(process.execPath)} -e "console.log('tok-cli')"`;
    const tags = await lemmaDevAuth({ command }).transformIndexHtml();
    expect(tags?.[0].children).toContain('"tok-cli"');
  });

  it("seeds the token and marks the page as renewable", async () => {
    const tags = await lemmaDevAuth({ run: async () => "tok-page" }).transformIndexHtml();
    expect(tags).toHaveLength(1);
    expect(tags![0].injectTo).toBe("head-prepend");
    expect(tags![0].children).toContain(`window.__LEMMA_DEV_TOKEN_PATH__=${JSON.stringify(DEV_TOKEN_PATH)}`);
    expect(tags![0].children).toContain('localStorage.setItem("lemma_token","tok-page")');
  });

  it("leaves the page alone without a token, and does nothing when switched off", async () => {
    expect(await lemmaDevAuth({ run: async () => "" }).transformIndexHtml()).toBeUndefined();
    const run = vi.fn(async () => "tok");
    const off = lemmaDevAuth({ command: "", run });
    expect(serve(off).handler).toBeNull();
    expect(await off.transformIndexHtml()).toBeUndefined();
    expect(run).not.toHaveBeenCalled();
  });
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

function authorization(init: RequestInit | undefined): string | undefined {
  return new Headers(init?.headers).get("authorization") ?? undefined;
}

describe("AuthManager under lemmaDevAuth", () => {
  afterEach(() => {
    clearTestingToken();
    delete window.__LEMMA_DEV_TOKEN_PATH__;
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("renews a refused token from the dev server and sends the request again", async () => {
    setTestingToken("tok-expired");
    window.__LEMMA_DEV_TOKEN_PATH__ = DEV_TOKEN_PATH;
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === DEV_TOKEN_PATH) return new Response("tok-fresh\n");
      return authorization(init) === "Bearer tok-fresh"
        ? jsonResponse({ ok: true })
        : jsonResponse({ message: "expired" }, 401);
    });
    vi.stubGlobal("fetch", fetchMock);

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    const http = new HttpClient("https://api.x.test", auth, { maxRetries: 0 });
    await expect(http.request("GET", "/thing")).resolves.toEqual({ ok: true });

    const urls = fetchMock.mock.calls.map(([url]) => url);
    expect(urls).toEqual(["https://api.x.test/thing", DEV_TOKEN_PATH, "https://api.x.test/thing"]);
    expect(auth.getBearerToken()).toBe("tok-fresh");
    expect(localStorage.getItem("lemma_token")).toBe("tok-fresh");
    expect(await auth.getAccessToken()).toBe("tok-fresh");
  });

  it("keeps the old behaviour on a page the dev server did not mark", async () => {
    setTestingToken("tok-expired");
    const fetchMock = vi.fn(async () => jsonResponse({ message: "expired" }, 401));
    vi.stubGlobal("fetch", fetchMock);

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    const http = new HttpClient("https://api.x.test", auth, { maxRetries: 0 });
    await expect(http.request("GET", "/thing")).rejects.toMatchObject({ statusCode: 401 });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("prefers a token source the caller passed", async () => {
    setTestingToken("tok-stored");
    window.__LEMMA_DEV_TOKEN_PATH__ = DEV_TOKEN_PATH;
    const mine = { current: async () => "tok-mine", renew: async () => "tok-mine-2" };
    const auth = new AuthManager("https://api.x.test", "https://auth.x.test", null, mine);
    expect(await auth.getAccessToken()).toBe("tok-mine");
  });

  it("ignores a marker that names another origin", async () => {
    setTestingToken("tok-expired");
    window.__LEMMA_DEV_TOKEN_PATH__ = "//evil.test/steal";
    const fetchMock = vi.fn(async () => jsonResponse({ message: "expired" }, 401));
    vi.stubGlobal("fetch", fetchMock);

    const auth = new AuthManager("https://api.x.test", "https://auth.x.test");
    expect(await auth.renewEmbeddedToken()).toBe(false);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("devTokenSource reports a dev server that cannot get a token", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 503 })));
    await expect(devTokenSource().renew()).rejects.toThrow(/lemma auth login/);
  });
});
