"use client";

import { useEffect, useRef, useState } from "react";
import { Screen } from "@/auth/frame";
import { landing } from "@/auth/redirects";
import { SignInUp } from "@/auth/screens";
import { LoadingIndicator } from "@/ui/loading";
import { ownerSignedOutOnPurpose, signInAsOwner } from "./owner-sign-in";

/** The sign-in screen inside the app on a local install.
 *
 *  Nothing to fill in: the app opens as this Mac's owner on its own
 *  (`owner-sign-in.ts`). After somebody signed out on purpose it waits to be
 *  asked, so signing out is not undone by the next screen. Either way an email
 *  sign-in stays one click away -- for somebody the owner invited who is using
 *  this Mac, or an install whose owner account was removed. */
export function OwnerSignIn({ mode }: { mode: "in" | "up" }) {
    const [asked, setAsked] = useState(() => !ownerSignedOutOnPurpose());
    const [withEmail, setWithEmail] = useState(false);
    const [said, setSaid] = useState<string | null>(null);
    const started = useRef(false);

    useEffect(() => {
        if (!asked || withEmail || started.current) return;
        started.current = true;
        void signInAsOwner()
            .then(() => window.location.replace(landing(window.location.search)))
            .catch((problem: unknown) => {
                started.current = false;
                setAsked(false);
                setSaid(problem instanceof Error ? problem.message : "Lemma couldn’t open on this Mac.");
            });
    }, [asked, withEmail]);

    if (withEmail) return <SignInUp mode={mode} />;

    const another = (
        <button type="button" className="btn" onClick={() => setWithEmail(true)}>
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
        </Screen>
    );
}
