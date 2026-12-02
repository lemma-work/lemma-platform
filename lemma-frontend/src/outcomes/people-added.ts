/** What "Add people" says once it has worked.
 *
 *  It used to close on success and say nothing. On the People page the new
 *  row was the confirmation; from a Lemma's own page there is no row to see,
 *  so the invite looked like it had gone nowhere. Pure, for its tests. */

export interface PeopleAdded {
    title: string;
    said: string;
}

export function peopleAdded(
    done: { kind: "added"; name: string; role: string } | { kind: "invited"; email: string },
    lemmaName: string,
): PeopleAdded {
    if (done.kind === "added") {
        return { title: `${done.name} is in ${lemmaName}`, said: `They can open it now, as ${done.role}.` };
    }
    return { title: `Invite sent to ${done.email}`, said: `They’ll land in ${lemmaName} once they accept.` };
}
