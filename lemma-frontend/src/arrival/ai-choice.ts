/** "Which AI should I work with?" -- the choices, as data.
 *
 *  Asked on Lemma Desktop's own install only, in place of the server
 *  checklist that used to open after sign-up. Three kinds of answer:
 *
 *  - a coding agent this Mac already has (Claude Code, Codex, …), found by
 *    the Agent Host and made the Lemma's own AI with one press;
 *  - a model server answering here (Ollama, LM Studio), which becomes this
 *    Mac's AI setting with no key;
 *  - a key, pasted. Which provider it belongs to is read off the key itself,
 *    and its models off the provider, so the one field is the whole form.
 *
 *  Kept apart from the step so the decisions are testable without a page. */

import { AI_PRESETS, suggestModels, type AiDraft, type AiPreset } from "@/desktop/server-setup";
import type { DetectedServer } from "@/desktop/this-mac";

/** The provider a pasted key belongs to, read off its prefix, or null when
 *  the key does not say. Longest prefix first: an Anthropic key also starts
 *  with "sk-". */
export function presetForKey(key: string): AiPreset | null {
    const trimmed = key.trim();
    const byId = (id: string) => AI_PRESETS.find((one) => one.id === id) ?? null;
    if (trimmed.startsWith("sk-ant-")) return byId("anthropic");
    if (trimmed.startsWith("sk-or-")) return byId("openrouter");
    if (trimmed.startsWith("sk-")) return byId("openai");
    return null;
}

/** The presets a key can be for, when its prefix does not say. */
export const KEYED_PRESETS: AiPreset[] = AI_PRESETS.filter((one) => one.keyUrl !== null);

function emptyDraft(preset: Pick<AiPreset, "protocol" | "baseUrl">): AiDraft {
    return {
        protocol: preset.protocol,
        baseUrl: preset.baseUrl,
        models: [],
        defaultModel: "",
        imageModel: "",
        fastModel: "",
        visionModels: [],
        allowPrivateNetwork: false,
    };
}

/** The draft for a keyed provider, before its models are listed. */
export function draftForPreset(preset: AiPreset): AiDraft {
    return emptyDraft(preset);
}

/** The draft for a model server found on this Mac, ready to save: it listed
 *  its models already, and the first is as good a default as any. */
export function draftForServer(server: DetectedServer): AiDraft {
    return suggestModels(emptyDraft({ protocol: "openai_compat", baseUrl: server.baseUrl }), server.models);
}

/** The draft once the provider has listed its models. */
export function draftWithModels(draft: AiDraft, models: string[]): AiDraft {
    return suggestModels(draft, models);
}

/** Why a typed key cannot be tried yet, or null when it can. */
export function keyProblem(key: string, preset: AiPreset | null): string | null {
    if (!key.trim()) return "Paste a key.";
    if (/\s/.test(key.trim())) return "That has a space in it. Paste the key on its own.";
    if (!preset) return "Choose who the key is from.";
    return null;
}

/** What reading this Mac's settings again, after a save refused as stale,
 *  came to. `ok` only once they were read: until then the step takes no
 *  save, because the next one would carry the same stale revision. */
export async function rereadSettings(
    refetch: () => Promise<{ isError: boolean; data?: unknown }>,
): Promise<{ ok: boolean; said: string }> {
    try {
        const result = await refetch();
        if (!result.isError && result.data) {
            return {
                ok: true,
                said: "This Mac’s settings changed while you were choosing. I’ve read them again: check your choice and press it once more.",
            };
        }
    } catch {
        /* Said below, the same as an error answer. */
    }
    return {
        ok: false,
        said: "This Mac’s settings changed while you were choosing, and I couldn’t read them again.",
    };
}
