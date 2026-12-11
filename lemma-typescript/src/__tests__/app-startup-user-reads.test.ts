// @vitest-environment jsdom
/**
 * An app's first screen read `/users/me` three times in a row -- the auth
 * check, the pod-access check, then the page's own `useCurrentUser` -- and the
 * pod-membership lookup waited behind the second, so no data request started
 * until four round trips had passed. These hold it to one read.
 */
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthManager } from "../auth.js";
import type { LemmaClient } from "../client.js";
import type { GeneratedClientAdapter } from "../generated.js";
import { UsersNamespace } from "../namespaces/users.js";
import { UsersService } from "../openapi_client/services/UsersService.js";
import { useCurrentUser, usePodAccess } from "../react/index.js";

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const USER = { id: "user-1", email: "ada@example.test" };
const roots: Root[] = [];

async function render(element: ReturnType<typeof createElement>) {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  roots.push(root);
  await act(async () => {
    root.render(element);
    await Promise.resolve();
  });
}

afterEach(async () => {
  while (roots.length > 0) await act(async () => roots.pop()!.unmount());
  document.body.innerHTML = "";
  vi.restoreAllMocks();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function signedIn(): Promise<AuthManager> {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(USER), { status: 200 })));
  const auth = new AuthManager("https://api.example.test", "https://auth.example.test", "a-token");
  await auth.checkAuth();
  return auth;
}

describe("the user an app's first screen reads", () => {
  it("is the auth check's answer while that is fresh", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const auth = await signedIn();
    expect(auth.recentUser()).toEqual(USER);
    vi.advanceTimersByTime(31_000);
    expect(auth.recentUser()).toBeNull();
  });

  it("is never one the session no longer has", async () => {
    const auth = await signedIn();
    auth.markUnauthenticated();
    expect(auth.recentUser()).toBeNull();
  });

  it("is asked for once by callers that ask together", async () => {
    const auth = await signedIn();
    let answer!: (user: typeof USER) => void;
    const get = vi.spyOn(UsersService, "userCurrentGet").mockImplementation(() => new Promise((resolve) => { answer = resolve; }) as never);
    const users = new UsersNamespace({ request: (op: () => unknown) => op() } as unknown as GeneratedClientAdapter, auth);

    const first = users.current();
    const second = users.current();
    answer(USER);
    await expect(Promise.all([first, second])).resolves.toEqual([USER, USER]);
    expect(get).toHaveBeenCalledTimes(1);

    // Settled, the next call asks again: this shares a request, it caches nothing.
    get.mockResolvedValue(USER as never);
    await users.current();
    expect(get).toHaveBeenCalledTimes(2);
  });

  it("is not shared with whoever is signed in after a sign-out", async () => {
    const auth = await signedIn();
    const answers: Array<(user: typeof USER) => void> = [];
    const get = vi.spyOn(UsersService, "userCurrentGet").mockImplementation(() => new Promise((resolve) => { answers.push(resolve); }) as never);
    const users = new UsersNamespace({ request: (op: () => unknown) => op() } as unknown as GeneratedClientAdapter, auth);

    const before = users.current();
    auth.markUnauthenticated();
    const after = users.current();
    expect(after).not.toBe(before);
    expect(get).toHaveBeenCalledTimes(2);
    for (const answer of answers) answer(USER);
    await Promise.all([before, after]);
  });

  it("is not shared across a sign-out even when the auth state looks the same", async () => {
    const auth = await signedIn();
    auth.markUnauthenticated();
    const answers: Array<(user: typeof USER) => void> = [];
    const get = vi.spyOn(UsersService, "userCurrentGet").mockImplementation(() => new Promise((resolve) => { answers.push(resolve); }) as never);
    const users = new UsersNamespace({ request: (op: () => unknown) => op() } as unknown as GeneratedClientAdapter, auth);

    const before = users.current();
    await auth.signOut();
    const after = users.current();
    expect(after).not.toBe(before);
    expect(get).toHaveBeenCalledTimes(2);
    for (const answer of answers) answer(USER);
    await Promise.all([before, after]);
  });

  it("is not shared across an auth check, even one that ends where it began", async () => {
    const auth = await signedIn();
    const answers: Array<(user: typeof USER) => void> = [];
    const get = vi.spyOn(UsersService, "userCurrentGet").mockImplementation(() => new Promise((resolve) => { answers.push(resolve); }) as never);
    const users = new UsersNamespace({ request: (op: () => unknown) => op() } as unknown as GeneratedClientAdapter, auth);

    const before = users.current();
    expect(users.current()).toBe(before);
    await auth.checkAuth();
    const after = users.current();
    expect(after).not.toBe(before);
    expect(get).toHaveBeenCalledTimes(2);
    for (const answer of answers) answer(USER);
    await Promise.all([before, after]);
  });

  it("is read again after the user changes it", async () => {
    const auth = await signedIn();
    const answers: Array<(user: typeof USER) => void> = [];
    const get = vi.spyOn(UsersService, "userCurrentGet").mockImplementation(() => new Promise((resolve) => { answers.push(resolve); }) as never);
    vi.spyOn(UsersService, "userProfileUpsert").mockResolvedValue({} as never);
    const users = new UsersNamespace({ request: (op: () => unknown) => op() } as unknown as GeneratedClientAdapter, auth);

    const before = users.current();
    await users.upsertProfile({ first_name: "Grace" } as never);
    expect(auth.recentUser()).toBeNull();
    const after = users.current();
    expect(after).not.toBe(before);
    expect(get).toHaveBeenCalledTimes(2);
    for (const answer of answers) answer(USER);
    await Promise.all([before, after]);
  });

  it("is read again by every client on the same sign-in after any of them writes", async () => {
    const auth = await signedIn();
    const answers: Array<(user: typeof USER) => void> = [];
    const get = vi.spyOn(UsersService, "userCurrentGet").mockImplementation(() => new Promise((resolve) => { answers.push(resolve); }) as never);
    vi.spyOn(UsersService, "userProfileUpsert").mockResolvedValue({} as never);
    const adapter = { request: (op: () => unknown) => op() } as unknown as GeneratedClientAdapter;
    const root = new UsersNamespace(adapter, auth);
    const scoped = new UsersNamespace(adapter, auth);

    const before = root.current();
    expect(scoped.current()).toBe(before);
    await scoped.upsertProfile({ first_name: "Grace" } as never);
    const after = root.current();
    expect(after).not.toBe(before);
    expect(get).toHaveBeenCalledTimes(2);
    for (const answer of answers) answer(USER);
    await Promise.all([before, after]);
  });

  it("is not made fresh by an auth check that was out when the user changed", async () => {
    const auth = await signedIn();
    let answer!: (response: Response) => void;
    vi.mocked(fetch).mockImplementation(() => new Promise((resolve) => { answer = resolve; }));
    auth.forgetRecentUser();
    const check = auth.checkAuth();
    await Promise.resolve();
    auth.forgetRecentUser();
    answer(new Response(JSON.stringify(USER), { status: 200 }));
    await check;
    expect(auth.isAuthenticated()).toBe(true);
    expect(auth.recentUser()).toBeNull();
  });

  it("leaves useCurrentUser empty until refresh when autoLoad is off", async () => {
    const auth = await signedIn();
    const client = { auth, users: { current: vi.fn() } } as unknown as LemmaClient;
    let seen: string | undefined = "unset";
    function Probe() {
      seen = useCurrentUser({ client, autoLoad: false }).user?.email;
      return null;
    }

    await render(createElement(Probe));

    expect(seen).toBeUndefined();
  });

  it("lets the pod-access check look up membership without reading the user again", async () => {
    const auth = await signedIn();
    const current = vi.fn();
    const lookupByUserId = vi.fn(async () => ({ id: "member-1", user_id: USER.id }));
    const client = { auth, podId: "pod-1", users: { current }, podMembers: { lookupByUserId } } as unknown as LemmaClient;
    let status = "";
    function Probe() {
      status = usePodAccess({ client }).status;
      return null;
    }

    await render(createElement(Probe));
    await act(async () => { await Promise.resolve(); });

    expect(status).toBe("member");
    expect(current).not.toHaveBeenCalled();
    expect(lookupByUserId).toHaveBeenCalledWith("pod-1", USER.id);
  });

  it("lets useCurrentUser render the user at once, with no request of its own", async () => {
    const auth = await signedIn();
    const current = vi.fn();
    const client = { auth, users: { current } } as unknown as LemmaClient;
    const seen: Array<string | undefined> = [];
    function Probe() {
      seen.push(useCurrentUser({ client }).user?.email);
      return null;
    }

    await render(createElement(Probe));

    expect(seen[0]).toBe(USER.email);
    expect(current).not.toHaveBeenCalled();
  });
});
