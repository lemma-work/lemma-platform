"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { source } from "@/data";
import { agentFix, agentLabel, agentLogo, onlineAgentsFound, type Computer } from "@/data/runtimes";
import { agentHost } from "@/desktop/agent-host";
import { makeAgentTheAi } from "@/desktop/agent-as-ai";
import { desktopInfo } from "@/desktop/bridge";
import { aiProfile, aiReady, aiSectionPayload, testFailure } from "@/desktop/server-setup";
import { useThisComputer } from "@/desktop/this-computer";
import { useCheckAgain, useThisHostId } from "@/desktop/this-computer-card";
import { detectLocalServers, friendlyError, isConfigConflict, operatorProvider, thisMac } from "@/desktop/this-mac";
import {
    KEYED_PRESETS, automaticPick, draftForPreset, draftForServer, draftWithModels, keyProblem, presetChoice, presetForKey, rereadSettings, samePick,
    type AiPick,
} from "./ai-choice";

/** "Which AI should I work with?" -- Lemma Desktop's own install only.
 *
 *  What used to be the first card of a server checklist, asked as one
 *  question in the way in: a coding agent this Mac has, a model server
 *  answering here, or a key. `ai-choice.ts` has the decisions; this is the
 *  screen. Saving a key or a server restarts this Mac's server, which is why
 *  this comes before the step where the picked apps start going in. */

/** How long to keep looking for coding agents: pairing this Mac and scanning
 *  for agents both happen on their own after sign-in, and take a moment. */
const LOOK_FOR_MS = 45_000;

/** How long to keep reading while an agent is still being set up. The first
 *  run installs each agent's adapter before it can be asked anything, which
 *  took Codex about twenty seconds; stopping at the first agent found left it
 *  saying "Setting up" long after it was ready. */
const SETTLE_FOR_MS = 3 * 60_000;

/** How long to keep reading after "Check again": the host looks again in the
 *  background and says what it found only once it has. */
const RECHECK_FOR_MS = 30_000;

function stillSettingUp(computers: readonly Computer[]): boolean {
    return computers.some((computer) => computer.online && computer.agents.some((agent) => agent.health === "INSTALLING"));
}

export function AiStep({ name, orgId, podId, onDone }: {
    name: string;
    orgId: string | null;
    podId: string | null;
    onDone: () => void;
}) {
    const queryClient = useQueryClient();
    const [since] = useState(() => Date.now());
    const [recheckUntil, setRecheckUntil] = useState(0);
    const snapshot = useQuery({ queryKey: ["this-mac"], queryFn: () => thisMac.snapshot(), staleTime: 30_000, retry: 0 });
    const servers = useQuery({ queryKey: ["this-mac-model-servers"], queryFn: () => detectLocalServers(), staleTime: 60_000, retry: 0 });
    const computers = useQuery({
        queryKey: ["computers"],
        queryFn: () => source.listComputers(),
        refetchInterval: (query) => {
            const list = query.state.data ?? [];
            const now = Date.now();
            if (now < recheckUntil) return 3_000;
            /* Online only, as the list below draws them: an offline computer's
               agents are not on screen, and must not end the looking. */
            if (!onlineAgentsFound(list)) return now - since < LOOK_FOR_MS ? 3_000 : false;
            return stillSettingUp(list) && now - since < SETTLE_FOR_MS ? 3_000 : false;
        },
    });
    const agents = (computers.data ?? [])
        .filter((computer) => computer.online)
        .flatMap((computer) => computer.agents.map((agent) => ({ agent, computer })));
    /* Polling stops when the look does, and nothing else would draw the
       screen again to take "Looking…" away: a timer ends it. */
    const [lookOver, setLookOver] = useState(false);
    useEffect(() => {
        const timer = setTimeout(() => setLookOver(true), Math.max(0, since + LOOK_FOR_MS - Date.now()));
        return () => clearTimeout(timer);
    }, [since]);
    const looking = !computers.isError && agents.length === 0 && !lookOver;
    /* Found but not yet asked what they offer: the first run installs each
       one's adapter, which takes most of a minute. */
    const settingUp = agents.some(({ agent }) => agent.health === "INSTALLING");

    /* Which of the computers is this one, so its agents are said to be "on
       this Mac" -- with the command to type here -- rather than on "that
       computer", as if somebody else had to go and fix them. */
    const noun = useThisComputer();
    const thisHostId = useThisHostId();
    const hereFor = (computer: Computer) => (thisHostId && computer.id === thisHostId ? noun : null);
    const recheck = useCheckAgain();
    const fixableHere = agents.filter(({ agent, computer }) => !agent.ready && agent.health !== "INSTALLING" && hereFor(computer));
    const couldNotStart = fixableHere.some(({ agent }) => agent.health === "PROBE_FAILED");

    const [pick, setPick] = useState<AiPick | null>(null);
    /* Picked by them, rather than for them: only a pick made for them gives
       way to an agent that turns ready later. */
    const [byHand, setByHand] = useState(false);
    const [key, setKey] = useState("");
    const [chosenPreset, setChosenPreset] = useState<string | null>(null);
    const [said, setSaid] = useState<string | null>(null);
    /* After a save refused as stale: saving waits until the settings are read
       again, and stays off if they could not be. */
    const [stale, setStale] = useState<"rereading" | "failed" | null>(null);
    const reread = async () => {
        setStale("rereading");
        const outcome = await rereadSettings(() => snapshot.refetch());
        setStale(outcome.ok ? null : "failed");
        setSaid(outcome.said);
    };

    /* Something is picked for them until they pick themselves
       (`automaticPick`). */
    const alreadySet = Boolean(snapshot.data && aiReady(snapshot.data));
    /* Keyed on the ready agent, not on how many there are: an agent that was
       still being set up turns ready without the list growing. */
    const firstReady = agents.find((one) => one.agent.ready) ?? null;
    useEffect(() => {
        const next = automaticPick(pick, { byHand, alreadySet, firstReady, servers: servers.data ?? [] });
        if (next !== pick) setPick(next);
    }, [pick, byHand, alreadySet, firstReady, servers.data]);

    const preset = presetChoice(key, chosenPreset);
    const guessed = presetForKey(key);

    const use = useMutation({
        mutationFn: async (chosen: AiPick) => {
            if (chosen.kind === "agent") {
                if (!orgId || !podId) throw new Error("Your Lemma isn’t ready yet. Try again in a moment.");
                await makeAgentTheAi({ orgId, podId, agent: chosen.agent });
                return;
            }
            const current = snapshot.data ?? await thisMac.snapshot();
            if (chosen.kind === "server") {
                await thisMac.applySection(aiSectionPayload(current, draftForServer(chosen.server), undefined));
                return;
            }
            const problem = keyProblem(key, preset);
            if (problem || !preset) throw new Error(problem ?? "Choose who the key is from.");
            const draft = draftForPreset(preset);
            let listed: unknown;
            try {
                listed = await thisMac.discoverModels({ ai: aiProfile(draft, null), api_key: key.trim() });
            } catch (failure) {
                throw new Error(testFailure(failure));
            }
            const models = Array.isArray(listed) ? listed.filter((one): one is string => typeof one === "string") : [];
            if (models.length === 0) throw new Error(`${preset.name} listed no models for that key.`);
            await thisMac.applySection(aiSectionPayload(current, draftWithModels(draft, models), { action: "replace", value: key.trim() }));
        },
        onSuccess: () => {
            /* A key or a server restarted this Mac's server under every open
               query; read everything again rather than show what the old one
               said. */
            void queryClient.invalidateQueries();
            onDone();
        },
        onError: (failure) => {
            if (isConfigConflict(failure)) {
                /* Saved over since this screen read them. Read them again and
                   let the person look before pressing again: the next save
                   carries the new revision, and nothing re-sends by itself. */
                void reread();
                return;
            }
            setSaid(friendlyError(failure));
        },
    });

    const who = name.trim() ? `, ${name.trim()}` : "";
    const configured = snapshot.data && aiReady(snapshot.data) ? operatorProvider(snapshot.data) : null;
    const chose = (next: AiPick) => { setSaid(null); setByHand(true); setPick(next); };
    const on = (candidate: AiPick) => samePick(pick, candidate);

    if (configured && !pick) {
        return (
            <>
                <h1 className="ar__t">I already have an AI to work with{who}.</h1>
                <p className="ar__model">This Mac is set to use {configured.name}. You can change it any time in Settings.</p>
                <div className="ar__acts">
                    <span className="ar__sum" />
                    <button type="button" className="ar__btn ar__btn--primary" onClick={onDone}>Continue</button>
                </div>
            </>
        );
    }

    const label = !pick
        ? looking || settingUp ? "Waiting for your agents…" : "Pick one to continue"
        : pick.kind === "agent" ? `Use ${pick.agent.name}`
            : pick.kind === "server" ? `Use ${pick.server.name}`
                : preset ? `Use ${preset.name}` : "Use this key";

    return (
        <form
            className="ar__form"
            onSubmit={(event) => {
                event.preventDefault();
                if (pick && !use.isPending) use.mutate(pick);
            }}
        >
            <h1 className="ar__t">Which AI should I work with{who}?</h1>
            <p className="ar__model">
                {agents.length > 0 || (servers.data?.length ?? 0) > 0
                    ? "I found these on this Mac. The one you pick does the work you ask for, on the plan you already pay for."
                    : "Pick what does the work you ask for: a coding agent on this Mac, a model server here, or a key."}
            </p>

            <fieldset className="arx__list arx__choices" disabled={use.isPending}>
                <legend className="ar__hidden">The AI that does the work</legend>
                {agents.map(({ agent, computer }) => {
                    const candidate: AiPick = { kind: "agent", agent, computer };
                    const here = hereFor(computer);
                    const fix = agent.ready ? "" : agentFix(agent, here);
                    return (
                        <label key={computer.id + " " + agent.id} className="arx__opt" data-on={on(candidate) ? "yes" : undefined}>
                            <span className="arx__row">
                                <AgentMark harness={agent.harness} busy={agent.health === "INSTALLING"} />
                                <span className="ar__said">
                                    <span className="ar__name">{agentLabel(agent.harness) || agent.name}</span>
                                    <span className="ar__line">{agent.ready ? `Ready on ${here ?? computer.name}` : agent.state}</span>
                                    {fix && <span className="arx__needs">{withCode(fix)}</span>}
                                </span>
                                <input type="radio" name="ai" checked={on(candidate)} disabled={!agent.ready} onChange={() => chose(candidate)} />
                            </span>
                        </label>
                    );
                })}
                {looking && (
                    <div className="arx__opt arx__opt--looking" role="status">
                        <span className="arx__row">
                            <span className="ar__glyph arx__spin" style={{ width: 44, height: 44 }} aria-hidden="true" />
                            <span className="ar__said">
                                <span className="ar__name">Looking for coding agents on this Mac</span>
                                <span className="ar__line">Claude Code, Codex, OpenCode… The first look takes up to a minute.</span>
                            </span>
                        </span>
                    </div>
                )}
                {(servers.data ?? []).map((server) => {
                    const candidate: AiPick = { kind: "server", server };
                    return (
                        <label key={server.id} className="arx__opt" data-on={on(candidate) ? "yes" : undefined}>
                            <span className="arx__row">
                                <ServerMark />
                                <span className="ar__said">
                                    <span className="ar__name">{server.name}</span>
                                    <span className="ar__line">On this Mac · {server.models.length === 1 ? "1 model" : `${server.models.length} models`}</span>
                                </span>
                                <input type="radio" name="ai" checked={on(candidate)} onChange={() => chose(candidate)} />
                            </span>
                        </label>
                    );
                })}
                <label className="arx__opt" data-on={pick?.kind === "key" ? "yes" : undefined}>
                    <span className="arx__row">
                        <KeyMark />
                        <span className="ar__said">
                            <span className="ar__name">Your own API key</span>
                            <span className="ar__line">Anthropic, OpenAI or OpenRouter · you pay them as you go</span>
                        </span>
                        <input type="radio" name="ai" checked={pick?.kind === "key"} onChange={() => chose({ kind: "key" })} />
                    </span>
                </label>
            </fieldset>

            {pick?.kind === "key" && (
                <>
                    <label className="ar__field">
                        <span>Your API key</span>
                        <input
                            type="password"
                            value={key}
                            autoFocus
                            autoComplete="off"
                            spellCheck={false}
                            placeholder="Paste it here"
                            onChange={(event) => {
                                setSaid(null);
                                /* A choice made for one key is not one for the
                                   next: a key whose prefix says otherwise is
                                   tried as what it says. */
                                if (presetForKey(event.target.value)?.id !== guessed?.id) setChosenPreset(null);
                                setKey(event.target.value);
                            }}
                        />
                    </label>
                    {/* Shown with the guess already chosen, since a prefix
                        can be wrong. */}
                    {key.trim() && (
                        <div className="ar__chips" role="group" aria-label="Who the key is from">
                            {KEYED_PRESETS.map((one) => (
                                <button key={one.id} type="button" className="ar__chip" aria-pressed={preset?.id === one.id} onClick={() => setChosenPreset(one.id)}>
                                    {one.name}
                                </button>
                            ))}
                        </div>
                    )}
                    <p className="ar__note">
                        {preset?.keyUrl
                            ? <>It stays on this Mac. <a className="ar__quiet" href={preset.keyUrl} target="_blank" rel="noreferrer">Get a {preset.name} key</a></>
                            : "It stays on this Mac."}
                        {" "}A key from another provider goes in Settings › This Mac, which takes its address.
                    </p>
                </>
            )}

            {fixableHere.length > 0 && (
                <p className="ar__note">
                    <button
                        type="button"
                        className="ar__quiet"
                        disabled={recheck.checking}
                        onClick={() => {
                            setRecheckUntil(Date.now() + RECHECK_FOR_MS);
                            void recheck.check();
                        }}
                    >
                        {recheck.checking ? "Checking…" : "Check again"}
                    </button>
                    {couldNotStart && (
                        <>
                            {" · "}
                            <button type="button" className="ar__quiet" onClick={() => void agentHost.openLog().catch(() => undefined)}>Open the log</button>
                        </>
                    )}
                    {recheck.problem && <span role="alert"> {recheck.problem}</span>}
                </p>
            )}
            {(servers.data?.length ?? 0) === 0 && (
                <p className="ar__note">
                    Run models on this Mac with Ollama or LM Studio? Start one and{" "}
                    <button type="button" className="ar__quiet" onClick={() => void servers.refetch()}>check again</button>.
                </p>
            )}
            {/* Where its commands run, said before it is chosen: with the
                Linux sandbox off by default, that is this Mac. Only macOS can
                confine commands this way; elsewhere they run in the VM. */}
            {pick?.kind === "agent" && (desktopInfo()?.platform ?? "macos") === "macos" && (
                <p className="ar__note">
                    It runs on this Mac, in a sandbox: it can read most files and writes only to each conversation’s folder. Change this in Settings › This Mac.
                </p>
            )}
            {pick?.kind === "agent" && !configured && (
                <p className="ar__note">
                    Small jobs I do on my own, like naming chats, need a key or a model server too. Until you add one in Settings, they stay off.
                </p>
            )}

            {said && <p className="ar__problem" role="alert">{said}</p>}
            {/* On its own, not inside what was said: changing a choice clears
                that, and saving stays off until a read succeeds, so the way to
                read again must outlast it. */}
            {stale === "failed" && (
                <p className="ar__note">
                    Saving waits until I can read this Mac’s settings again.{" "}
                    <button type="button" className="ar__quiet" onClick={() => void reread()}>Read them again</button>
                </p>
            )}
            <div className="ar__acts">
                <span className="ar__sum">
                    {configured
                        ? "You can change this any time in Settings."
                        : "Without one I can’t answer yet. You can add it later in Settings."}
                </span>
                <button type="button" className="ar__quiet" disabled={use.isPending} onClick={onDone}>Not now</button>
                <button type="submit" className="ar__btn ar__btn--primary" disabled={!pick || use.isPending || stale !== null}>
                    {use.isPending ? (pick?.kind === "agent" ? "Adding…" : "Setting up…") : label}
                </button>
            </div>
        </form>
    );
}

/** A fix's `command` as code, the way the Models page draws the same words. */
function withCode(text: string): ReactNode {
    const parts = text.split("`");
    if (parts.length < 3) return text;
    return parts.map((part, index) => (index % 2 === 1 ? <code key={index}>{part}</code> : part));
}

function AgentMark({ harness, busy = false }: { harness: string; busy?: boolean }) {
    const logo = agentLogo(harness);
    return (
        <span className={busy ? "ar__glyph arx__spin" : "ar__glyph"} style={{ width: 44, height: 44 }} aria-hidden="true">
            {logo ? <img src={logo} alt="" width={26} height={26} /> : <ServerIcon />}
        </span>
    );
}

function ServerMark() {
    return <span className="ar__glyph" style={{ width: 44, height: 44 }} aria-hidden="true"><ServerIcon /></span>;
}

function KeyMark() {
    return (
        <span className="ar__glyph" style={{ width: 44, height: 44 }} aria-hidden="true">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="8" cy="15" r="4" />
                <path d="M10.8 12.2L20 3M16 7l3 3M14 9l2 2" />
            </svg>
        </span>
    );
}

function ServerIcon() {
    return (
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
            <rect x="4" y="4" width="16" height="7" rx="1.5" />
            <rect x="4" y="13" width="16" height="7" rx="1.5" />
            <path d="M8 7.5h.01M8 16.5h.01" />
        </svg>
    );
}
