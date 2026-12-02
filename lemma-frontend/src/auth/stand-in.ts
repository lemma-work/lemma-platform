/** The address a Mac's owner has until they give a real one.
 *
 *  The owner of a local install signs in with no email
 *  (`desktop/owner-sign-in.ts`), but every account carries an address, so the
 *  backend gives theirs a stand-in on a domain that receives no mail
 *  (`lemma-backend/app/core/email/undeliverable.py`). It is never shown as an
 *  address: a person reading "owner@this-mac.example.com" would think it was
 *  theirs, or a mistake. */
export const MAC_OWNER_EMAIL_DOMAIN = "this-mac.example.com";

export function isStandInEmail(email: string | null | undefined): boolean {
    return (email ?? "").trim().toLowerCase().endsWith("@" + MAC_OWNER_EMAIL_DOMAIN);
}

/** The address to show for `email`, or words in its place that also read
 *  after "Signed in as". */
export function shownEmail(email: string): string {
    return isStandInEmail(email) ? "this Mac’s owner" : email;
}
