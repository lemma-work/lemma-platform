"use client";

import { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { lemma } from "@/session/client";
import { nameAskedKey, settledKey } from "@/session/first-profile";
import { localTimezone, timezones } from "@/session/profile-edit";

/** "What should we call you?" -- asked by Lemma itself, first, before
 *  anything is made, so the Lemma can say hello by name on the next step.
 *
 *  The time zone is read off the browser and said once here, with a way to
 *  change it. Saved, the profile is settled: nothing asks the name or the
 *  time zone again over the Lemma they land in. */
/** `firstName` is the name the profile already has; `offered`, one given
 *  somewhere else that is not saved yet -- shown filled in, and saved. */
export function NameStep({ firstName, offered, onDone, onType }: { firstName: string; offered?: string; onDone: (name: string) => void; onType?: () => void }) {
    const queryClient = useQueryClient();
    const [name, setName] = useState(offered || firstName);
    const zones = useMemo(() => timezones(), []);
    const [zone, setZone] = useState(() => localTimezone());
    const [changingZone, setChangingZone] = useState(false);
    const [leaving, setLeaving] = useState(false);

    /* The save is not waited for. It took a couple of seconds on the way in
       -- the request shares the server with the one making their Lemma, which
       starts the moment this step shows -- and nothing on the next step needs
       it: the hello uses the name handed on here. Saved, the profile is
       settled; if it fails, nothing is marked settled, and the profile
       question over the Lemma asks once more. */
    function go() {
        if (leaving) return;
        setLeaving(true);
        const named = name.trim();
        const profile = {
            ...(named && named !== firstName.trim() ? { first_name: named } : {}),
            ...(zone ? { timezone: zone } : {}),
        };
        if (Object.keys(profile).length > 0) {
            void lemma().users.upsertProfile(profile)
                .then((next) => {
                    queryClient.setQueryData(["current-user"], next);
                    settle((next as { id?: string } | null)?.id);
                })
                .catch(() => { /* asked again over the Lemma */ });
        } else {
            settle((queryClient.getQueryData(["current-user"]) as { id?: string } | undefined)?.id);
        }
        onDone(named);
    }

    return (
        <form
            className="ar__form"
            onSubmit={(event) => {
                event.preventDefault();
                go();
            }}
        >
            <h1 className="ar__t">Welcome to Lemma. What should we call you?</h1>
            <label className="ar__big">
                <span className="ar__hidden">Your first name</span>
                <input value={name} autoFocus autoComplete="given-name" placeholder="Your first name" readOnly={leaving} onChange={(event) => { setName(event.target.value); onType?.(); }} />
            </label>
            <p className="ar__zone">
                {changingZone ? (
                    <label className="ar__zone-pick">
                        <span>Time zone</span>
                        <select value={zone} autoFocus onChange={(event) => setZone(event.target.value)}>
                            {zone && !zones.includes(zone) && <option value={zone}>{zone}</option>}
                            {zones.map((one) => <option key={one} value={one}>{one}</option>)}
                        </select>
                    </label>
                ) : (
                    <>
                        <span>Time zone: {zone || "not set"}, from your browser</span>
                        <button type="button" className="ar__quiet" onClick={() => setChangingZone(true)}>Change</button>
                    </>
                )}
            </p>
            <div className="ar__acts">
                <span className="ar__sum"><kbd>↵</kbd> to continue</span>
                <button type="submit" className="ar__btn ar__btn--primary" disabled={leaving} aria-busy={leaving}>
                    {leaving ? "Continuing…" : name.trim() ? "Continue" : "Skip"}
                </button>
            </div>
        </form>
    );
}

/** Marks the profile as answered, so nothing over the Lemma asks it again. */
function settle(id: string | undefined): void {
    if (!id) return;
    try {
        localStorage.setItem(nameAskedKey(id), "1");
        localStorage.setItem(settledKey(id), "1");
    } catch { /* asked once more, in the dialog */ }
}
