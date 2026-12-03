"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { Screen } from "@/auth/frame";
import { landing } from "@/auth/redirects";
import { LoadingIndicator } from "@/ui/loading";
import { ShellLacksOwnerSignIn, ownerSignedOutOnPurpose, signInAsOwner } from "./owner-sign-in";

/** The sign-in screen inside the app on a local install.
 *
 *  Nothing to fill in: the app opens as this Mac's owner on its own
 *  (`owner-sign-in.ts`). After somebody signed out on purpose it waits to be
 *  asked, so signing out is not undone by the next screen. Either way an email
 *  sign-in stays one click away -- for somebody the owner invited who is using
 *  this Mac, or an install whose owner account was removed. */
export function OwnerSignIn({
    emailSignIn,
    signIn = signInAsOwner,
    asksFirst = ownerSignedOutOnPurpose,
    land = () => window.location.replace(landing(window.location.search)),
}: {
    /** The email sign-in, from the portal, which has it. */
    emailSignIn: ReactNode;
    /* The three below are the page's own; a test passes its stand-ins. */
    signIn?: () => Promise<void>;
    asksFirst?: () => boolean;
    land?: () => void;
}) {
    const [asked, setAsked] = useState(() => !asksFirst());
    const [withEmail, setWithEmail] = useState(false);
    const [said, setSaid] = useState<string | null>(null);
    const started = useRef(false);
    /* Chose the email sign-in while opening was still under way: what that
       comes to no longer moves this page. */
    const tookEmail = useRef(false);
    const withAnEmail = () => {
        tookEmail.current = true;
        setWithEmail(true);
    };

    useEffect(() => {
        if (!asked || withEmail || started.current) return;
        started.current = true;
        void signIn()
            .then(() => {
                if (!tookEmail.current) land();
            })
            .catch((problem: unknown) => {
                started.current = false;
                if (tookEmail.current) return;
                /* A shell older than this page has no owner sign-in, and would
                   say so on every launch: the email sign-in is the way in. */
                if (problem instanceof ShellLacksOwnerSignIn) {
                    setWithEmail(true);
                    return;
                }
                setAsked(false);
                setSaid(problem instanceof Error ? problem.message : "Lemma couldn’t open on this Mac.");
            });
    }, [asked, withEmail, signIn, land]);

    if (withEmail) return emailSignIn;

    const another = (
        <button type="button" className="btn" onClick={withAnEmail}>
            Sign in with an email instead
        </button>
    );

    if (said) {
        return (
            <Screen title="Lemma didn’t open" lead={said}>
                <div className="screen__actions">
                    <button type="button" className="btn btn--primary" onClick={() => { setSaid(null); setAsked(true); }}>
                        Try again
                    </button>
                    {another}
                </div>
            </Screen>
        );
    }

    if (!asked) {
        return (
            <Screen title="Welcome back" lead="Lemma on this Mac is yours. Open it, or sign in as somebody else.">
                <div className="screen__actions">
                    <button type="button" className="btn btn--primary" onClick={() => setAsked(true)}>
                        Open Lemma
                    </button>
                    {another}
                </div>
            </Screen>
        );
    }

    return (
        <Screen title="Opening Lemma" lead="It’s yours, so there’s nothing to sign in with.">
            <p className="auth__note" role="status">
                <LoadingIndicator inline label="Opening Lemma on this Mac" />
            </p>
            {/* Opening can wait on this Mac's server for a minute or two; the
                other way in stays open meanwhile. */}
            <div className="screen__actions">{another}</div>
        </Screen>
    );
}
