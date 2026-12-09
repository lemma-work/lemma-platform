/** Making a coding agent on this computer a Lemma's AI, in one press.
 *
 *  Shared by "Which AI should I work with?" on arrival and by the "Use
 *  Claude Code" offer beside a run that had no model: both add the agent if
 *  it is not there yet and point the Lemma at it. Added for the whole
 *  organization -- a personal agent answers nobody's Lemma while the
 *  workspace has no model of its own -- and an agent added before is used
 *  as it is rather than added twice. */

import { NEW_CONVERSATION, source } from "@/data";
import type { LocalAgent, Runtime } from "@/data/runtimes";

/** The runtime already standing for `agent`, an organization-wide one
 *  first: that is the one every teammate's run can use. */
export function existingAgentRuntime(runtimes: readonly Runtime[], agent: Pick<LocalAgent, "id">): Runtime | null {
    const mine = runtimes.filter((one) => one.kind === "agent" && one.harnessId === agent.id && !one.archived);
    return mine.find((one) => one.scope === "org") ?? mine[0] ?? null;
}

export async function makeAgentTheAi(
    { orgId, podId, agent, conversationId }: {
        orgId: string;
        podId: string;
        agent: Pick<LocalAgent, "id" | "name">;
        /** The chat this was chosen from. One pinned to a model of its own
         *  -- one that just failed for having none -- is handed back to the
         *  Lemma's AI, or the choice would not reach the next message. */
        conversationId?: string | null;
    },
): Promise<void> {
    const find = async () => existingAgentRuntime(await source.listRuntimes(orgId), agent);
    let runtime = await find();
    if (!runtime) {
        await source.addLocalAgent(orgId, agent.id, { name: agent.name, model: "", selections: {}, shared: true });
        runtime = await find();
    }
    if (!runtime) throw new Error(`${agent.name} was added, but Lemma couldn’t find it again. Pick it in Settings › Models.`);
    await source.setPodRuntime(podId, { runtimeId: runtime.id, model: "" });
    if (conversationId && conversationId !== NEW_CONVERSATION) {
        const pinned = await source.getConversationRuntime(podId, conversationId);
        if (pinned && pinned.runtimeId !== runtime.id) await source.setConversationRuntime(podId, conversationId, null);
    }
}
