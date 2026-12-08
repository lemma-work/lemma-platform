"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { botFromTestDetail } from "@/desktop/telegram-bot";
import { asOneChange, formSpec, friendlyError, sectionPayloads, thisMac } from "@/desktop/this-mac";
import { testFailure } from "@/desktop/server-setup";

/** Telegram, set up where it is asked for: in the way in, on Lemma Desktop's
 *  own install.
 *
 *  A Mac has no shared bot of Lemma's to lend, so Telegram here is the
 *  person's own bot -- which needs no public address, because the server
 *  polls for it. It used to be a card in a server checklist, and the way in
 *  said "Whoever runs your Lemma can switch it on" to the person running it.
 *  Now the token goes in right here: tried first, then saved, and the row
 *  above turns into the usual "Turn on". Saving restarts this Mac's server,
 *  which the save waits out. */
export function TelegramOnThisMac({ onSaved }: { onSaved: () => void }) {
    const [token, setToken] = useState("");
    const [said, setSaid] = useState<string | null>(null);
    const hint = formSpec("telegram").hint;
    const save = useMutation({
        mutationFn: async () => {
            const value = token.trim();
            if (!value) throw new Error("Paste the token @BotFather gave you.");
            let bot: string | null = null;
            try {
                bot = botFromTestDetail((await thisMac.testSetup({ service: "telegram", credential: value }))?.detail);
            } catch (failure) {
                throw new Error(testFailure(failure));
            }
            const snapshot = await thisMac.snapshot();
            const change = asOneChange(sectionPayloads(snapshot, "telegram", {}, { "surfaces.telegram_bot_token": { action: "replace", value } }));
            if (change) await thisMac.applySection(change);
            return bot;
        },
        onSuccess: onSaved,
        onError: (failure) => setSaid(friendlyError(failure)),
    });
    return (
        <form
            className="arp__body"
            onSubmit={(event) => {
                event.preventDefault();
                if (!save.isPending) save.mutate();
            }}
        >
            <span className="ar__note">
                {hint?.steps ?? "Message @BotFather in Telegram, send /newbot, and paste the token it gives you."}{" "}
                {hint && <a className="ar__quiet" href={hint.url} target="_blank" rel="noreferrer">{hint.label}</a>}
            </span>
            <label className="ar__field">
                <span>Token from @BotFather</span>
                <input
                    type="password"
                    value={token}
                    autoFocus
                    autoComplete="off"
                    spellCheck={false}
                    placeholder="123456:ABC…"
                    onChange={(event) => { setSaid(null); setToken(event.target.value); }}
                />
            </label>
            {said && <p className="ar__problem" role="alert">{said}</p>}
            <span className="arp__acts">
                <button type="submit" className="ar__btn ar__btn--small" disabled={save.isPending || !token.trim()}>
                    {save.isPending ? "Setting up…" : "Set up Telegram"}
                </button>
            </span>
        </form>
    );
}
