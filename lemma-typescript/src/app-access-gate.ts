/**
 * Entry for `public/lemma-app-access.js`: the private-app sign-in page's whole
 * script, inlined by the server into that page (`app_access_page.py`). Kept to
 * `app-access.ts` and what it imports, so a first visit to an app downloads a
 * few kilobytes, not the SDK.
 */
export { startAppAccess } from "./app-access.js";
