"use client";

import { useId, useState } from "react";
import { ORG } from "@/copy";
import { lemma } from "@/session/client";
import { useSession } from "@/session/session";
import { Modal } from "@/shell/modal";
import {
    confirmationFor,
    confirmsAccount,
    DELETED_PATH,
    DELETION_CONSEQUENCES,
    deletionRefusal,
    noteDeletionConfirmed,
    type DeletionRefusal,
} from "@/session/account-deletion";

/** Deleting your own account: what it does, said plainly, then the address
 *  typed back as the confirmation.
 *
 *  One form for every way in — the Account settings dialog and the public
 *  deletion page — so what a person is told before the button is the same
 *  wherever they found it. On success the session is already over on the
 *  server; signing out here only clears what this browser remembers, and
 *  lands on the public page saying the account is gone. */
export function DeleteAccountForm({ email, onCancel, onBusyChange }: {
    email: string;
    onCancel?: () => void;
    /** Told when a deletion starts and when a refusal ends it, so whatever
     *  holds the form can stay open until the answer has somewhere to land. */
    onBusyChange?: (busy: boolean) => void;
}) {
    const session = useSession();
    const inputId = useId();
    const [typed, setTyped] = useState("");
    const [busy, setBusyHere] = useState(false);
    const [refusal, setRefusal] = useState<DeletionRefusal | null>(null);
    const confirmed = confirmsAccount(typed, email);
    const asked = confirmationFor(email);

    function setBusy(value: boolean) {
        setBusyHere(value);
        onBusyChange?.(value);
    }

    async function remove() {
        setBusy(true);
        setRefusal(null);
        try {
            /* The API still wants the address. For a Mac's owner it is the
               stand-in they were never shown, so it is sent for them once they
               have typed the phrase instead. */
            await lemma().users.deleteAccount({ confirm_email: asked === email ? typed.trim() : email });
        } catch (problem) {
            setRefusal(deletionRefusal(problem));
            setBusy(false);
            return;
        }
        /* The account is gone: write that down for the page this lands on,
           then forget the person in this browser whatever the server says
           about a session it has already ended. */
        noteDeletionConfirmed(() => window.sessionStorage);
        await session.leave(DELETED_PATH);
    }

    return (
        <form
            className="delete-account"
            onSubmit={(event) => { event.preventDefault(); if (confirmed && !busy) void remove(); }}
        >
            <ul className="delete-account__what">
                {DELETION_CONSEQUENCES.map((line) => <li key={line}>{line}</li>)}
            </ul>
            <label className="field" htmlFor={inputId}>
                <span>Type <span className="delete-account__email">{asked}</span> to confirm</span>
                <input
                    id={inputId}
                    value={typed}
                    onChange={(event) => setTyped(event.target.value)}
                    autoComplete="off"
                    autoCapitalize="off"
                    spellCheck={false}
                    inputMode={asked === email ? "email" : "text"}
                    placeholder={asked}
                    disabled={busy}
                />
            </label>
            {refusal && (
                <div className="delete-account__refused" role="alert">
                    <p>{refusal.message}</p>
                    {refusal.organizations.length > 0 && (
                        <p>Change who owns each under People, in its settings.</p>
                    )}
                </div>
            )}
            <div className="delete-account__actions">
                {onCancel && <button type="button" className="btn" onClick={onCancel} disabled={busy}>Keep my account</button>}
                <button type="submit" className="btn btn--danger" disabled={!confirmed || busy}>
                    {busy ? "Deleting…" : "Delete my account"}
                </button>
            </div>
        </form>
    );
}

/** The last thing in Account settings, apart from Signing out so neither is
 *  mistaken for the other: a red-inked button and what it does, said once.
 *  The dialog it opens has the screen to itself, because the explanation is
 *  the point. */
export function DeleteAccountEntry({ email }: { email: string }) {
    const [open, setOpen] = useState(false);
    /* Sticky while the request is out: closing the dialog then would unmount
       the form, and a refusal — another owner needed, a plan to cancel —
       would have nowhere to be read. */
    const [busy, setBusy] = useState(false);
    return (
        <div className="kset-stack">
            <div className="kset-acts">
                <button type="button" className="b b--s b--secondary b--red" onClick={() => setOpen(true)}>Delete my account</button>
            </div>
            <p className="kset-note">
                Erases your profile and takes you out of every {ORG}. What you shared stays with the people you shared it with.
            </p>
            {open && (
                <Modal title="Delete your account" subtitle="This cannot be undone." narrow sticky={busy} onClose={() => setOpen(false)}>
                    <DeleteAccountForm email={email} onCancel={() => setOpen(false)} onBusyChange={setBusy} />
                </Modal>
            )}
        </div>
    );
}
