import { rememberOwnerSignedOut } from "@/desktop/owner-sign-in";

/** Leaving on purpose -- signing out, using another account -- in the order
 *  that keeps it left.
 *
 *  In the app on this Mac the next screen opens as its owner by itself, so
 *  leaving is noted first (`rememberOwnerSignedOut`). A note refused by a full
 *  store is made again after the clean-up, which may have freed the very
 *  space it needed, and before the page goes: the load that follows must find
 *  it, or it signs the owner straight back in. */
export async function leaveOnPurpose(destination: string, {
    forget,
    go,
    note = rememberOwnerSignedOut,
}: {
    /** Everything this page forgets of the person, waited for. */
    forget: () => Promise<void>;
    /** A full document load. */
    go: (destination: string) => void;
    note?: () => void;
}): Promise<void> {
    note();
    await forget();
    note();
    go(destination);
}
