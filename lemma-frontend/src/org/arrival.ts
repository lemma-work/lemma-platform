import { MAC_OWNER_EMAIL_DOMAIN } from "@/auth/stand-in";

/** The first morning, before there is anywhere to stand.
 *
 *  Somebody signing in for the first time is in one of three situations, and
 *  the backend can tell them apart — the app simply never asked. They were
 *  invited and the invitation is sitting there unread; or their company is
 *  already on Lemma and their email domain is allowed in; or they are the
 *  first person here and something has to be made.
 *
 *  Only the last one is a decision, and it is the one this file is mostly
 *  about: a workspace for one person, or one for a company. Getting it wrong
 *  is expensive in both directions. A personal workspace for somebody whose
 *  colleagues are already here fragments the organization into one org per
 *  head; a company workspace opened to a domain nobody owns is worse, because
 *  `EMAIL_DOMAIN` on `gmail.com` means every Gmail address on earth may let
 *  itself in.
 *
 *  So the domain is a *guard and a default*, never the decision. The person is
 *  asked, the answer they are most likely to want is preselected, and the one
 *  answer that could open their workspace to the public is not offered at all
 *  where it would be unsafe. */

/** Mailbox providers anybody can sign up to.
 *
 *  The same list as the server's `PUBLIC_EMAIL_PROVIDER_DOMAINS`
 *  (`identity/domain/email_domains.py`), which is the authority: a test holds
 *  the two equal, because a domain on one list and not the other is a
 *  workspace the web names after a mail provider, or one the server refuses
 *  to open that the web said it would.
 *
 *  Deliberately not a classifier. It cannot tell you that `alice@alice.design`
 *  is a personal address, and it is not asked to — the person answers that.
 *  Its one job is to refuse to hand a shared mailbox domain the keys, which is
 *  a question with a short and stable answer. */
export const OPEN_TO_ANYONE: ReadonlySet<string> = new Set([
    "gmail.com", "googlemail.com",
    "outlook.com", "hotmail.com", "hotmail.co.uk", "live.com", "msn.com",
    "yahoo.com", "yahoo.co.uk", "yahoo.co.in", "ymail.com", "rocketmail.com",
    "icloud.com", "me.com", "mac.com",
    "aol.com", "gmx.com", "gmx.net", "mail.com", "mail.ru",
    "proton.me", "protonmail.com", "pm.me", "tutanota.com", "tuta.io",
    "zoho.com", "yandex.com", "yandex.ru", "fastmail.com", "hey.com",
    "qq.com", "163.com", "126.com", "sina.com", "naver.com", "daum.net",
    "rediffmail.com", "duck.com", "hushmail.com", "inbox.com",
    /* The stand-in a Mac's owner has until they give a real address
       (`lemma-backend/app/core/email/undeliverable.py`): it names a person.
       The test that holds this list to the server's compares values, so the
       constant is checked against the server's literal there as well. */
    MAC_OWNER_EMAIL_DOMAIN,
]);

/** The domain half of an address, lowercased. Empty for anything that is not
 *  one — this reads a field a person typed somewhere else, and a screen that
 *  throws because an email came back malformed is a worse answer than a screen
 *  that treats it as unknown. */
export function domainOf(email: string | null | undefined): string {
    const said = (email ?? "").trim().toLowerCase();
    const at = said.lastIndexOf("@");
    /* A local part is required, not just an `@`: "@acme.com" carries a domain
       and is not an address, and trusting it would hand acme.com's keys to a
       string nobody could receive mail at. */
    if (at < 1) return "";
    const domain = said.slice(at + 1);
    return /^[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$/.test(domain) ? domain : "";
}

/** Whether a workspace on this domain may be left open to it.
 *
 *  False for a shared mailbox provider, and false for a domain that could not
 *  be read — an unknown domain is not a domain somebody owns. */
export function canOpenToDomain(email: string | null | undefined): boolean {
    const domain = domainOf(email);
    return Boolean(domain) && !OPEN_TO_ANYONE.has(domain);
}

/** A first guess at what the company is called, for a field they can edit.
 *
 *  The first label and nothing cleverer. `ibm.com` comes out as "Ibm", which
 *  is wrong and is *fine*: this is a prefill in an editable box, not a name
 *  being written on anything. Title-casing every word to fix Ibm would break
 *  a longer name in a different way, and both are corrected by the person in
 *  the same keystroke. */
export function teamNameFor(email: string | null | undefined): string {
    const domain = domainOf(email);
    /* Nothing at all for a shared mailbox provider. The first label of
       `gmail.com` is "Gmail", and prefilling a company name box with the name
       of somebody's email provider is worse than leaving it empty: it is a
       suggestion that is confidently wrong, and it was offering to call a
       workspace Gmail. */
    if (!domain || OPEN_TO_ANYONE.has(domain)) return "";
    const words = companyLabel(domain).replace(/[-_]+/g, " ").trim();
    return words.slice(0, 1).toUpperCase() + words.slice(1);
}

/** Country-code domains whose second label is a registry, not the company:
 *  `acme.co.uk` is Acme, not Co. The server's `_REGISTRY_SECOND_LEVEL_LABELS`. */
const REGISTRY_LABELS = new Set(["ac", "co", "com", "edu", "gov", "net", "org"]);

/** The label of a domain that names the company, the way the server reads
 *  it (`organization_name_from_work_domain`): the one before the suffix, so
 *  `eng.acme.com` is Acme and not Eng, and `acme.co.uk` is Acme too. */
function companyLabel(domain: string): string {
    const labels = domain.split(".").filter(Boolean);
    if (labels.length < 2) return labels[0] ?? "";
    const top = labels[labels.length - 1];
    const second = labels[labels.length - 2];
    const registry = labels.length >= 3 && top.length === 2 && REGISTRY_LABELS.has(second);
    return registry ? labels[labels.length - 3] : second;
}

/** The same guess, unless it names an organization this person is already
 *  in — where it would be a second "Acme" beside the first, offered to the
 *  one person who already knows that name is taken. */
export function freshTeamNameFor(email: string | null | undefined, taken: readonly string[]): string {
    const named = teamNameFor(email);
    const key = named.trim().toLowerCase();
    return taken.some((one) => one.trim().toLowerCase() === key) ? "" : named;
}

/** What a workspace belonging to one person is called: theirs, by name.
 *
 *  "Anukul's workspace", the same shape the backend gives a personal workspace
 *  it makes (`personal_organization_name`). It used to be "Personal" whenever
 *  no name was known, and the server numbered the clash — production grew a
 *  workspace called "Personal 5", a counter that says nothing about whose it
 *  is. Now the server keeps the name and moves only the handle, and the name
 *  says whose it is. */
export function personalNameFor(name: string | null | undefined, email?: string | null): string {
    /* The first name, and only a real one. A mailbox is not a name — this
       screen once offered somebody "ada0196+99's Personal" — so an
       address is used only when its first word reads as one: letters, and
       nothing else, before any `+tag`, dot or dash. */
    const who = (name ?? "").trim().split(/\s+/)[0] || nameFromAddress(email);
    return who ? who + "'s workspace" : "My workspace";
}

function nameFromAddress(email: string | null | undefined): string {
    const said = (email ?? "").trim();
    const at = said.lastIndexOf("@");
    if (at < 1) return "";
    const first = said.slice(0, at).split("+")[0].split(/[._-]/)[0] ?? "";
    if (!/^\p{L}{2,}$/u.test(first)) return "";
    return first.charAt(0).toUpperCase() + first.slice(1).toLowerCase();
}

/** Whether a failed create was refused because another organization already
 *  holds the email domain it tried to open to. Read off the code the API
 *  sends, with its sentence as the fallback for a client that drops codes. */
export function isDomainTaken(failure: unknown): boolean {
    if (!failure || typeof failure !== "object") return false;
    const said = failure as { code?: unknown; message?: unknown };
    if (said.code === "ORGANIZATION_DOMAIN_CONFLICT") return true;
    return typeof said.message === "string" && /already uses this email domain|email domain is already taken/i.test(said.message);
}

/** The heading over the arrival rungs.
 *
 *  "You've been invited" only when somebody did invite you. A domain match is
 *  not an invitation — nobody put this person's name down, their company is
 *  simply here already — and telling them they were invited sends them
 *  looking for an email that does not exist. */
export function arrivalHeading(invitations: number, matches: number): string {
    if (invitations > 0) return "You’ve been invited";
    if (matches > 0) return "Your team is already here";
    return "Who will you be working with?";
}

/** Which kind of organization is preselected.
 *
 *  On a local install nobody else can reach this server until Sharing is
 *  turned on, so "my team" would be a team of one for now — "just me" is the
 *  honest default there, whatever the domain says. Elsewhere a company
 *  address is a reason to expect colleagues and a shared mailbox is not. */
export function defaultOrgKind(email: string | null | undefined, local: boolean): "personal" | "team" {
    if (local) return "personal";
    return canOpenToDomain(email) ? "team" : "personal";
}
