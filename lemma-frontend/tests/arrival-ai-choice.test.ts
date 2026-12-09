import test from "node:test";
import assert from "node:assert/strict";
import {
    KEYED_PRESETS, automaticPick, draftForPreset, draftForServer, draftWithModels, keyProblem, presetChoice, presetForKey, rereadSettings, samePick,
    type AiPick,
} from "../src/arrival/ai-choice.ts";
import type { Computer, LocalAgent } from "../src/data/runtimes.ts";
import type { DetectedServer } from "../src/desktop/this-mac.ts";

/** "Which AI should I work with?" asks one field for a key: the provider is
 *  read off the key, and its models off the provider. */

test("a key says which provider it is from", () => {
    assert.equal(presetForKey("sk-ant-api03-abc")?.id, "anthropic");
    assert.equal(presetForKey("  sk-or-v1-abc ")?.id, "openrouter");
    assert.equal(presetForKey("sk-proj-abc")?.id, "openai");
    assert.equal(presetForKey("sk-abc")?.id, "openai");
    // A key that does not say is asked about, not guessed.
    assert.equal(presetForKey("AIzaSyabc"), null);
    assert.equal(presetForKey(""), null);
});

test("only providers that take a key are offered for one", () => {
    assert.ok(KEYED_PRESETS.length > 0);
    for (const preset of KEYED_PRESETS) assert.ok(preset.keyUrl, preset.id);
    assert.ok(!KEYED_PRESETS.some((preset) => preset.id === "ollama" || preset.id === "lmstudio"));
});

test("a key is tried only once it can be", () => {
    const openai = presetForKey("sk-abc");
    assert.equal(keyProblem("", openai), "Paste a key.");
    assert.match(keyProblem("sk-abc def", openai) ?? "", /space/);
    assert.equal(keyProblem("AIzaSyabc", null), "Choose who the key is from.");
    assert.equal(keyProblem("sk-abc", openai), null);
});

test("a provider's draft starts empty and takes the first listed model", () => {
    const anthropic = presetForKey("sk-ant-x")!;
    const draft = draftForPreset(anthropic);
    assert.equal(draft.protocol, "anthropic_compat");
    assert.equal(draft.baseUrl, anthropic.baseUrl);
    assert.deepEqual(draft.models, []);
    const listed = draftWithModels(draft, ["claude-a", "claude-b"]);
    assert.equal(listed.defaultModel, "claude-a");
    assert.deepEqual(listed.models, ["claude-a", "claude-b"]);
});

test("a model server found on this Mac is ready to save as it is", () => {
    const draft = draftForServer({ id: "ollama", name: "Ollama", baseUrl: "http://127.0.0.1:11434/v1", models: ["qwen3", "llama3"] });
    assert.equal(draft.protocol, "openai_compat");
    assert.equal(draft.baseUrl, "http://127.0.0.1:11434/v1");
    assert.equal(draft.defaultModel, "qwen3");
});

test("after a stale save, saving waits for the settings to be read again, and a failed read says so", async () => {
    // A slow read: nothing is settled until it answers.
    let answer!: (value: { isError: boolean; data?: unknown }) => void;
    let settled = false;
    const pending = rereadSettings(() => new Promise((resolve) => { answer = resolve; })).then((outcome) => {
        settled = true;
        return outcome;
    });
    await new Promise((resolve) => setTimeout(resolve, 10));
    assert.equal(settled, false, "no save is offered while the read is still going");
    answer({ isError: false, data: { config: { revision: 8 } } });
    assert.deepEqual((await pending).ok, true);

    // A read that fails, as an error answer or a throw, keeps saving off.
    const failed = await rereadSettings(async () => ({ isError: true, data: { config: { revision: 7 } } }));
    assert.equal(failed.ok, false);
    assert.match(failed.said, /couldn’t read them again/);
    assert.equal((await rereadSettings(async () => { throw new Error("down"); })).ok, false);
});

/* ── what is picked for them ───────────────────────────────────────── */

const computer = (id: string) => ({ id, name: id, online: true, status: "", release: "", lastSeen: "", agents: [], pairedAt: "" }) as Computer;
const agent = (id: string) => ({ id, harness: id, name: id, ready: true }) as unknown as LocalAgent;
const ollama = { id: "ollama", name: "Ollama", baseUrl: "http://127.0.0.1:11434/v1", models: ["qwen3"] } as unknown as DetectedServer;
const claude = { agent: agent("claude-code"), computer: computer("mac") };

test("a server picked while agents are still being found gives way to a ready agent", () => {
    // The servers answer first: one is picked so there is one press to go on.
    const first = automaticPick(null, { byHand: false, alreadySet: false, firstReady: null, servers: [ollama] });
    assert.equal(first?.kind, "server");
    // Then an agent turns ready, and takes its place.
    const then = automaticPick(first, { byHand: false, alreadySet: false, firstReady: claude, servers: [ollama] });
    assert.equal(then?.kind, "agent");
    // And stays: nothing changes once an agent is picked.
    assert.equal(automaticPick(then, { byHand: false, alreadySet: false, firstReady: claude, servers: [ollama] }), then);
});

test("a pick made by hand is never changed for them", () => {
    const server: AiPick = { kind: "server", server: ollama };
    assert.equal(automaticPick(server, { byHand: true, alreadySet: false, firstReady: claude, servers: [ollama] }), server);
    const key: AiPick = { kind: "key" };
    assert.equal(automaticPick(key, { byHand: true, alreadySet: false, firstReady: claude, servers: [] }), key);
});

test("nothing is picked for a Mac that already has an AI, or with nothing to pick", () => {
    assert.equal(automaticPick(null, { byHand: false, alreadySet: true, firstReady: claude, servers: [ollama] }), null);
    assert.equal(automaticPick(null, { byHand: false, alreadySet: false, firstReady: null, servers: [] }), null);
});

test("the same agent on two computers is two choices", () => {
    const here: AiPick = { kind: "agent", agent: agent("claude-code"), computer: computer("mac") };
    const there: AiPick = { kind: "agent", agent: agent("claude-code"), computer: computer("studio") };
    assert.equal(samePick(here, here), true);
    assert.equal(samePick(here, there), false);
    assert.equal(samePick(null, here), false);
    assert.equal(samePick({ kind: "server", server: ollama }, { kind: "server", server: ollama }), true);
});

test("the provider chosen for a key beats the prefix's guess", () => {
    // Plenty of OpenAI-compatible providers issue "sk-" keys too.
    assert.equal(presetChoice("sk-abc", null)?.id, "openai");
    assert.equal(presetChoice("sk-abc", "openrouter")?.id, "openrouter");
    assert.equal(presetChoice("AIzaSyabc", null), null);
    assert.equal(presetChoice("AIzaSyabc", "anthropic")?.id, "anthropic");
});
