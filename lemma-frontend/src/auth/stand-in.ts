/** The address a Mac's owner has until they give a real one.
 *
 *  The owner of a local install signs in with no email
 *  (`desktop/owner-sign-in.ts`), but every account carries an address, so the
 *  backend gives theirs a stand-in on a domain that receives no mail
 *  (`lemma-backend/app/core/email/undeliverable.py`). It is never shown as an
 *  address: a person reading "owner@this-mac.example.com" would think it was
 *  theirs, or a mistake. */
export const MAC_OWNER_EMAIL_DOMAIN = "this-mac.example.com";

/** What the owner is called where a name would go and they have not given
 *  one: by the people they share the Mac's Lemma with as much as by
 *  themselves, so it says whose Mac rather than "you". */
export const MAC_OWNER_NAME = "This Mac’s owner";

export function isStandInEmail(email: string | null | undefined): boolean {
    return (email ?? "").trim().toLowerCase().endsWith("@" + MAC_OWNER_EMAIL_DOMAIN);
}

/** The address to show for `email`, or words in its place that also read
 *  after "Signed in as". */
export function shownEmail(email: string): string {
    return isStandInEmail(email) ? "this Mac’s owner" : email;
}

/** `email` where it is an address somebody could write to, "" for the
 *  stand-in. For the places an address is a detail beside a name, where words
 *  in its place would only repeat the name. */
export function realEmail(email: string | null | undefined): string {
    const said = email ?? "";
    return isStandInEmail(said) ? "" : said;
}

/** A name read off an address, the part before the "@", for somebody who has
 *  given no other -- except the stand-in, whose "owner" is no name of theirs. */
export function nameFromEmail(email: string | null | undefined): string {
    const said = (email ?? "").trim();
    if (!said) return "";
    return isStandInEmail(said) ? MAC_OWNER_NAME : said.split("@")[0];
}
