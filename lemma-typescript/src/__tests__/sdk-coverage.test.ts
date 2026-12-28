/**
 * Guards the SDK against drifting from the backend OpenAPI spec, the way
 * lemma-python/tests/test_sdk_coverage.py guards the Python SDK.
 *
 * Every operation in the committed spec is either reached by hand-written SDK
 * code (everything under src/ but the generated client and the tests) or
 * named in KNOWN_UNEXPOSED with the reason it is left out. Hand-written code
 * reaches an operation in one of two ways, and both are read from the source:
 *
 * - a generated service method, `FooService.fooBar(...)`, which is the
 *   operation whose camelCased operationId is `fooBar`;
 * - a raw `http` call: an HTTP method literal followed by a path, a template
 *   literal such as `/pods/${podId}/conversations`, matched against the
 *   spec's path templates.
 *
 * And the other way round: a service method or raw route the spec no longer
 * has fails here, instead of at call time.
 */
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const SRC = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const SERVICES_DIR = path.join(SRC, "openapi_client", "services");
const SKIPPED_DIRS = new Set(["openapi_client", "__tests__"]);

/**
 * Backend operations deliberately not wrapped by the TypeScript SDK, keyed by
 * operationId prefix (or a whole operationId). Where the Python SDK leaves the
 * same operation out, the reason is the same one. Remove an entry when the SDK
 * adopts the operation; an entry that no longer matches an unreached
 * operation fails the test.
 */
const KNOWN_UNEXPOSED: Record<string, string> = {
  "auth.": "Sign-in flows go through the SuperTokens client in src/auth.ts, not the generated client.",
  "public.": "Unauthenticated public web-surface endpoints, served to the page a surface renders.",
  "surface.webhook.": "Inbound platform webhooks; the platforms call them, never a client.",
  "connector.oauth.callback": "OAuth browser callback; the provider redirects to it, never a client.",
  "agent.surface.teams_admin_consent_callback": "Teams admin-consent browser callback, never called by a client.",
  "usage.": "Usage and limits views read by the web app's billing pages; not a pod-app concern.",
  "pod.bundle.": "Pod bundle export/import/publish jobs are driven by the CLI and the import wizard.",
  "mcp_access.":
    "Connected MCP clients are managed on a space's Settings > AI tools page; the clients themselves speak OAuth and MCP.",
  "agent.conversation.message.report":
    "Reporting what a person read is their own judgement, made in the app's report dialog, never by software acting for them.",
  "channel.message.report":
    "Reporting what a person read is their own judgement, made in the app's report dialog, never by software acting for them.",
  "channel.block.":
    "Blocking somebody in a channel is a person's own decision, made in the app's block dialog, never by software acting for them.",
  "org.update": "Owner-only organization name and join-policy edit, done in organization settings.",
  "org.slug_availability": "Organization-creation form helper.",
  "org.suggested": "Onboarding suggestion list for the web app.",
  "connector.skill.get": "Runtime extra pending SDK adoption; the Python SDK leaves it out too.",
  "connector.status.get": "Runtime extra pending SDK adoption; the Python SDK leaves it out too.",
  "agent.tool.": "Agent tools (web search, maintainer feedback) that agents reach through the CLI and the Python SDK; not a pod-app concern.",
  "agent.notice.get": "Platform notice banner read by the web app shell.",
  "machine.preview.open":
    "A browser navigation that redirects a signed-in person to a private preview; a preview's `url` already points at it.",
};

const HTTP_METHODS = ["get", "post", "put", "patch", "delete"] as const;

interface SpecOperation {
  id: string;
  method: string;
  template: string;
  normalized: string;
}

function specOperations(): SpecOperation[] {
  const spec = JSON.parse(readFileSync(path.join(SRC, "openapi_spec.json"), "utf-8")) as {
    paths: Record<string, Record<string, { operationId?: string }>>;
  };
  const ops: SpecOperation[] = [];
  for (const [template, item] of Object.entries(spec.paths)) {
    for (const method of HTTP_METHODS) {
      const id = item[method]?.operationId;
      if (id) ops.push({ id, method: method.toUpperCase(), template, normalized: normalizeTemplate(template) });
    }
  }
  return ops;
}

/** The generated client's name for an operation: its operationId, camelCased. */
function serviceMethodName(operationId: string): string {
  return operationId
    .split(/[^A-Za-z0-9]+/)
    .filter(Boolean)
    .map((word, index) => (index === 0 ? word : word[0].toUpperCase() + word.slice(1)))
    .join("");
}

function normalizeTemplate(template: string): string {
  return template.replace(/\{[^}]+\}/g, "{}");
}

function handWrittenSources(dir = SRC): Array<{ file: string; text: string }> {
  const out: Array<{ file: string; text: string }> = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (!SKIPPED_DIRS.has(entry.name)) out.push(...handWrittenSources(full));
    } else if (/\.tsx?$/.test(entry.name) && !entry.name.endsWith(".d.ts")) {
      out.push({ file: path.relative(SRC, full), text: withoutComments(readFileSync(full, "utf-8")) });
    }
  }
  return out;
}

/**
 * Source with its comments removed, so a service method or route named only in
 * a comment does not count as reached. Block comments, and line comments not
 * preceded by `:` (which would be a URL's `https://`).
 */
export function withoutComments(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:\\])\/\/.*$/gm, "$1");
}

function generatedServiceMethods(): Set<string> {
  const names = new Set<string>();
  for (const file of readdirSync(SERVICES_DIR)) {
    const text = readFileSync(path.join(SERVICES_DIR, file), "utf-8");
    for (const match of text.matchAll(/public static (\w+)\(/g)) names.add(match[1]);
  }
  return names;
}

/**
 * Path-building helpers whose call stands for a fixed path prefix. A raw call
 * built on a helper not listed here reads as a route the spec lacks, so a new
 * helper fails loudly until it is taught here.
 */
const PATH_HELPERS: Array<[RegExp, string]> = [
  [/^contentPath\(/, "/machines/{}/files:content"],
  [/^processPath\(/, "/machines/{}/processes/{}"],
  [/^machinePath\(/, "/machines/{}"],
  [/^this\.podMachines\(/, "/pods/{}/machines"],
];

function helperPrefix(expression: string): string | null {
  const trimmed = expression.trim();
  for (const [pattern, prefix] of PATH_HELPERS) {
    if (pattern.test(trimmed)) return prefix;
  }
  return null;
}

/** Read the template literal that opens at `start`; returns it normalized and where it ends. */
function readTemplate(text: string, start: number): { value: string; end: number } {
  let value = "";
  let i = start + 1;
  while (i < text.length && text[i] !== "`") {
    if (text[i] === "\\") {
      value += text[i + 1];
      i += 2;
      continue;
    }
    if (text[i] === "$" && text[i + 1] === "{") {
      let depth = 1;
      let j = i + 2;
      while (j < text.length && depth > 0) {
        if (text[j] === "`") {
          j = readTemplate(text, j).end;
          continue;
        }
        if (text[j] === "{") depth += 1;
        if (text[j] === "}") depth -= 1;
        j += 1;
      }
      const expression = text.slice(i + 2, j - 1);
      value += helperPrefix(expression) ?? "{}";
      i = j;
      continue;
    }
    value += text[i];
    i += 1;
  }
  return { value, end: i + 1 };
}

interface RawCall {
  file: string;
  method: string;
  path: string;
}

/**
 * Raw HTTP calls: `"METHOD", <path>` where the path is a string literal, a
 * template literal or a path helper; and `stream(<path>, { method: "X" })`.
 */
function rawCalls(sources: Array<{ file: string; text: string }>): RawCall[] {
  const calls: RawCall[] = [];
  for (const { file, text } of sources) {
    for (const match of text.matchAll(/"(GET|POST|PUT|PATCH|DELETE)"\s*,\s*/g)) {
      const at = match.index + match[0].length;
      const value = readPathArgument(text, at);
      if (value !== null) calls.push({ file, method: match[1], path: value });
    }
    for (const match of text.matchAll(/\.bytes\(\s*/g)) {
      const value = readPathArgument(text, match.index + match[0].length);
      if (value !== null) calls.push({ file, method: "GET", path: value });
    }
    for (const match of text.matchAll(/\.stream(?:Response)?\(\s*/g)) {
      const at = match.index + match[0].length;
      const value = readPathArgument(text, at);
      if (value === null) continue;
      const rest = text.slice(at, at + 400);
      const method = /method:\s*"(GET|POST|PUT|PATCH|DELETE)"/.exec(rest.split(/\);/)[0])?.[1] ?? "GET";
      calls.push({ file, method, path: value });
    }
  }
  return calls;
}

/** A path argument: literals and template literals joined by `+`, or a path helper's call. */
function readPathArgument(text: string, at: number): string | null {
  let value = "";
  let i = at;
  for (;;) {
    if (text[i] === "`") {
      const template = readTemplate(text, i);
      value += template.value;
      i = template.end;
    } else if (text[i] === '"') {
      const end = text.indexOf('"', i + 1);
      value += text.slice(i + 1, end);
      i = end + 1;
    } else if (!value) {
      return helperPrefix(text.slice(i, i + 40));
    } else {
      break;
    }
    const joined = /^\s*\+\s*/.exec(text.slice(i));
    if (!joined) break;
    i += joined[0].length;
  }
  if (!value.startsWith("/")) return null;
  return value.split("?")[0];
}

/** Path shapes a raw call's path can stand for: a glued `{}` is an optional suffix. */
function candidatePaths(raw: string): string[] {
  const glued = /([^/:{])\{\}$/;
  if (!glued.test(raw)) return [raw];
  const bare = raw.replace(/\{\}$/, "");
  return [bare, `${bare}/{}`];
}

/**
 * Raw calls to routes outside the client spec, each with its reason. A route
 * listed here that the source no longer calls fails the test.
 */
// `POST /apps/access/tickets` is off-spec too, but its one caller -- the
// private-app sign-in page's own script, `app-access.ts` -- calls it with plain
// `fetch` so that it loads none of the client, and this scan reads client calls.
const RAW_ROUTES_OUTSIDE_SPEC: Record<string, string> = {};

describe("SDK coverage of the OpenAPI spec", () => {
  const ops = specOperations();
  const sources = handWrittenSources();
  const generated = generatedServiceMethods();
  const opsByServiceName = new Map(ops.map((op) => [serviceMethodName(op.id), op]));

  const serviceCalls = new Map<string, string[]>();
  for (const { file, text } of sources) {
    for (const match of text.matchAll(/\b[A-Z]\w*Service\.(\w+)\b(?!["'])/g)) {
      const files = serviceCalls.get(match[1]) ?? [];
      files.push(file);
      serviceCalls.set(match[1], files);
    }
  }
  const raw = rawCalls(sources);

  const reachedByRaw = new Set<string>();
  const unmatchedRaw: string[] = [];
  const outsideSpecSeen = new Set<string>();
  for (const call of raw) {
    const candidates = candidatePaths(call.path);
    const hits = ops.filter((op) => op.method === call.method && candidates.includes(op.normalized));
    if (hits.length) {
      for (const hit of hits) reachedByRaw.add(hit.id);
      continue;
    }
    const key = `${call.method} ${call.path}`;
    if (key in RAW_ROUTES_OUTSIDE_SPEC) outsideSpecSeen.add(key);
    else unmatchedRaw.push(`${call.file}: ${key}`);
  }

  const reached = new Set<string>(reachedByRaw);
  for (const name of serviceCalls.keys()) {
    const op = opsByServiceName.get(name);
    if (op) reached.add(op.id);
  }

  it("does not count a method or route named only in a comment", () => {
    const text = withoutComments(
      [
        "/** Calls FooService.fooBar for you. */",
        'const url = "https://api.test/x"; // see GET `/pods/${id}/things`',
        "/* request(\"POST\", `/pods/${id}/other`) */",
        "OrganizationsService.orgGet(id);",
      ].join("\n"),
    );
    expect(text).not.toContain("fooBar");
    expect(text).not.toContain("things");
    expect(text).not.toContain("other");
    expect(text).toContain("https://api.test/x");
    expect(text).toContain("OrganizationsService.orgGet(id)");
  });

  it("names every generated service method after a spec operation", () => {
    const orphans = [...generated].filter((name) => !opsByServiceName.has(name));
    expect(orphans, "generated client is out of date with openapi_spec.json; run npm run generate:client").toEqual([]);
  });

  it("calls no generated service method the spec no longer has", () => {
    const stale = [...serviceCalls.entries()]
      .filter(([name]) => !opsByServiceName.has(name))
      .map(([name, files]) => `${name} (${[...new Set(files)].join(", ")})`);
    expect(stale, "hand-written code calls removed operations").toEqual([]);
  });

  it("makes no raw call to a route the spec no longer has", () => {
    expect(
      unmatchedRaw,
      "raw http calls to routes missing from openapi_spec.json (or built on a path helper PATH_HELPERS does not know)",
    ).toEqual([]);
  });

  it("lists only raw off-spec routes the source still calls", () => {
    const unused = Object.keys(RAW_ROUTES_OUTSIDE_SPEC).filter((key) => !outsideSpecSeen.has(key));
    expect(unused, "remove these from RAW_ROUTES_OUTSIDE_SPEC").toEqual([]);
  });

  it("reaches every spec operation, or says why not", () => {
    const prefixes = Object.keys(KNOWN_UNEXPOSED);
    const unreached = ops
      .map((op) => op.id)
      .filter((id) => !reached.has(id) && !prefixes.some((prefix) => id.startsWith(prefix)))
      .sort();
    expect(
      unreached,
      "operations no hand-written SDK code reaches: wrap them in src/namespaces or add them to KNOWN_UNEXPOSED with a reason",
    ).toEqual([]);
  });

  it("keeps no allowlist entry for an operation the SDK now reaches", () => {
    const stale = Object.keys(KNOWN_UNEXPOSED).filter(
      (prefix) => !ops.some((op) => op.id.startsWith(prefix) && !reached.has(op.id)),
    );
    expect(stale, "remove these from KNOWN_UNEXPOSED").toEqual([]);
  });
});
