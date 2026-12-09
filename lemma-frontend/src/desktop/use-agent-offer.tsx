"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { source } from "@/data";
import { agentLabel } from "@/data/runtimes";
import { makeAgentTheAi } from "./agent-as-ai";
import { useThisHostId } from "./this-computer-card";
import { useThisMacAvailability } from "./this-mac-settings";

/** "Use Claude Code", beside a run that had no model, for each coding agent
 *  ready on this computer.
 *
 *  Somebody who skipped "Which AI should I work with?" while their agents
 *  were still being found, or added one in Settings only for themselves,
 *  lands here with the fix one press away instead of a form for an API key.
 *  Only on this installation's own window, where "this computer" means the
 *  one the reader is at. */
export function UseAgentOffer({ podId, conversationId }: { podId: string; conversationId?: string | null }) {
    const queryClient = useQueryClient();
    const shown = useThisMacAvailability() === "shown";
    const hostId = useThisHostId();
    /* Asked again every few seconds until an agent here is ready: the one
       still installing is the one this offer is for, and nothing else on a
       chat refreshes this list. */
    const computers = useQuery({
        queryKey: ["computers"],
        queryFn: () => source.listComputers(),
        enabled: shown,
        staleTime: 15_000,
        refetchInterval: (query) => {
            const here = (query.state.data ?? []).find((computer) => computer.id === hostId && computer.online);
            return here?.agents.some((agent) => agent.ready) ? false : 5_000;
        },
    });
    const pod = useQuery({ queryKey: ["pod", podId], queryFn: () => source.getPod(podId), enabled: shown, staleTime: 60_000 });
    const use = useMutation({
        mutationFn: (agent: { id: string; name: string; harness: string }) => {
            const orgId = pod.data?.orgId;
            if (!orgId) throw new Error("This Lemma isn’t loaded yet. Try again in a moment.");
            return makeAgentTheAi({ orgId, podId, agent, conversationId });
        },
        onSuccess: () => void queryClient.invalidateQueries(),
    });
    if (!shown || !hostId) return null;
    const here = (computers.data ?? []).find((computer) => computer.id === hostId && computer.online);
    const ready = (here?.agents ?? []).filter((agent) => agent.ready).slice(0, 2);
    if (ready.length === 0) return null;
    if (use.isSuccess) {
        return <span role="status">Done. {agentLabel(use.variables.harness) || use.variables.name} answers from now on: send your message again.</span>;
    }
    return (
        <>
            {ready.map((agent) => (
                <button
                    key={agent.id}
                    type="button"
                    className="btn"
                    disabled={use.isPending || !pod.data}
                    onClick={() => use.mutate({ id: agent.id, name: agent.name, harness: agent.harness })}
                >
                    {use.isPending && use.variables?.id === agent.id ? "Setting up…" : `Use ${agentLabel(agent.harness) || agent.name}`}
                </button>
            ))}
            {use.error && <span role="alert">{use.error instanceof Error ? use.error.message : "That didn’t work."}</span>}
        </>
    );
}
