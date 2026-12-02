import test from "node:test";
import assert from "node:assert/strict";
import { KEYED_PRESETS, draftForPreset, draftForServer, draftWithModels, keyProblem, presetForKey, rereadSettings } from "../src/arrival/ai-choice.ts";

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
