"use client";

import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { source } from "@/data";
import { chatModelGroups, defaultModelLabel, shortModel, type Choice } from "@/data/runtimes";
import { useRunsOn } from "@/shell/runs-on";

/* The save of a conversation's model, by a key the pane can watch: a first
   message sent while it is still in the air would start a run on the model
   the conversation had before. */
const SAVING_MODEL = ["conversation-runtime", "save"];

/** Whether a model change is still being saved, so the pane can hold the
 *  send until the conversation runs on what was picked. */
export function useSavingModel(): boolean {
    return useIsMutating({ mutationKey: SAVING_MODEL }) > 0;
}

/** The model this conversation answers on, beside the paperclip.
 *
 *  One row per model the conversation could run on -- every provider key's,
 *  grouped by provider, when the teammate runs on a key -- and a first row that
 *  says what "nothing chosen" currently means — a picker whose default is an
 *  unnamed grey option makes people choose a model just to find out what they
 *  already had. Choosing the first row sends no override at all, so the
 *  conversation runs exactly as it did before this existed.
 *
 *  The choice is the conversation's, not the teammate's: a long thread about
 *  one hard question can want the bigger model without moving every other
 *  conversation in the pod onto it. It stays a picker after the conversation
 *  has answered: what was said already ran on the model it ran on, and a
 *  change applies from the next message on -- each run copies the
 *  conversation's choice when it starts. */
export function ModelPicker({
    podId,
    orgId,
    conversationId,
    picked,
    onPicked,
}: {
    podId: string;
    orgId: string;
    /** Null while the conversation is still only a draft: the choice is then
     *  held by the pane and sent with the conversation it creates. */
    conversationId: string | null;
    /** The choice made before the conversation existed. */
    picked: Choice | null;
    onPicked: (choice: Choice | null) => void;
}) {
    const queryClient = useQueryClient();
    const { live, choice, inherited, runtimes } = useRunsOn(podId, orgId);

    /* The conversation's own pin, when it has one. Read rather than kept in
       state, because it is the field a run copies and it can be set on another
       device. */
    const pin = useQuery({
        queryKey: ["conversation-runtime", conversationId],
        queryFn: () => source.getConversationRuntime(podId, conversationId as string),
        enabled: Boolean(conversationId),
    });

    const set = useMutation({
        mutationKey: SAVING_MODEL,
        mutationFn: (next: Choice | null) =>
            source.setConversationRuntime(podId, conversationId as string, next),
        onSuccess: (_answer, next) => {
            queryClient.setQueryData(["conversation-runtime", conversationId], next);
            void queryClient.invalidateQueries({ queryKey: ["conversation-runtime", conversationId] });
        },
    });

    /* What it runs on when nothing is chosen: the teammate's own pick if it has
       one, otherwise the organization's. Its models name the default; the
       others on offer are every provider key's (see `chatModelGroups`). */
    const fallback = choice ?? inherited.data ?? null;
    const runtime = fallback ? live.find((one) => one.id === fallback.runtimeId) : undefined;
    const models = runtime?.models ?? [];
    const groups = chatModelGroups(live, runtime);
    const offered = groups.flatMap((group) => group.models.map((model) => ({ runtime: group.runtime, model })));
    /* The model the default resolves to, by the name the options beside it use:
       a runtime that pins nothing runs the model its profile names, and a
       conversation that overrides nothing runs what the teammate runs. Naming
       the runtime here instead ("Claude Code · Opus") read as a second thing
       being chosen and, on a phone, cut the model's own name off the end of the
       one row that explains the default. */
    const resolved = fallback?.model || runtime?.defaultModel || "";
    const resolvedLabel = models.find((model) => model.name === resolved)?.label || shortModel(resolved);
    const defaultLabel = defaultModelLabel(resolvedLabel, runtime);

    const chosen = conversationId ? pin.data ?? null : picked;
    /* Runtime and model both: the same model name can be offered by two keys. */
    const value = chosen?.model ? valueOf(chosen.runtimeId, chosen.model) : "";
    const chosenLabel = chosen
        ? offered.find((one) => one.runtime.id === chosen.runtimeId && one.model.name === chosen.model)?.model.label
            ?? chosen.model
        : "";

    /* A pin to a model no longer on offer -- its provider archived, the model
       dropped -- is still what every later turn copies, so it stays a row of
       its own and the default row beside it can still clear it. */
    const stale = Boolean(chosen?.model)
        && !offered.some((one) => valueOf(one.runtime.id, one.model.name) === value);
    /* Nothing to choose between: one model, or none at all. A saved pin
       on offer is still named, because it is what every later turn of this conversation
       copies; otherwise the row would be a control that changes nothing, and
       the missing-model case is already said, louder, by the run that fails. */
    if (offered.length < 2 && !stale) {
        return chosen ? (
            <span className="modelpick modelpick--set" title={"This conversation runs on " + chosenLabel}>{chosenLabel}</span>
        ) : null;
    }

    const choose = (picked: string) => {
        if (stale && picked === value) return;
        const one = offered.find((option) => valueOf(option.runtime.id, option.model.name) === picked);
        const next = one ? { runtimeId: one.runtime.id, model: one.model.name } : null;
        if (conversationId) set.mutate(next);
        else onPicked(next);
    };
    const option = (one: (typeof offered)[number]) => (
        <option key={valueOf(one.runtime.id, one.model.name)} value={valueOf(one.runtime.id, one.model.name)}>
            {one.model.label}
        </option>
    );

    return (
        <label className="modelpick" title="Which model this conversation answers on">
            <select
                className="modelpick__select"
                value={value}
                disabled={set.isPending || runtimes.isPending}
                aria-label="Model for this conversation"
                onChange={(event) => choose(event.target.value)}
            >
                <option value="">{defaultLabel}</option>
                {stale ? <option value={value}>{chosenLabel}</option> : null}
                {groups.length > 1
                    ? groups.map((group) => (
                        <optgroup key={group.runtime.id} label={group.runtime.name}>
                            {offered.filter((one) => one.runtime.id === group.runtime.id).map(option)}
                        </optgroup>
                    ))
                    : offered.map(option)}
            </select>
            {/* The select snaps back to what was saved, which on its own reads
                as the click not having landed. Cleared by the next choice,
                which starts a fresh save. */}
            {set.isError ? (
                <span className="modelpick__error" role="alert" title={set.error instanceof Error ? set.error.message : undefined}>
                    Not saved
                </span>
            ) : null}
        </label>
    );
}

function valueOf(runtimeId: string, model: string): string {
    return runtimeId + "\n" + model;
}
