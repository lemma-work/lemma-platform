import type { GeneratedClientAdapter } from "../generated.js";
import type { UserProfileRequest } from "../openapi_client/models/UserProfileRequest.js";
import type { AccountDeletionRequest } from "../openapi_client/models/AccountDeletionRequest.js";
import type { FirstWorkspaceRequest } from "../openapi_client/models/FirstWorkspaceRequest.js";
import type { WorkAnswerRequest } from "../openapi_client/models/WorkAnswerRequest.js";
import type { UserResponse } from "../openapi_client/models/UserResponse.js";
import { UsersService } from "../openapi_client/services/UsersService.js";
import type { AuthState } from "../auth.js";

/** The part of the auth manager whose answers a user read must not outlive. */
export interface UserReadAuth {
  subscribe(listener: (state: AuthState) => void): () => void;
  forgetRecentUser(): void;
}

export class UsersNamespace {
  private inflight: Promise<UserResponse> | null = null;
  private signedInAs: string | null = null;

  constructor(
    private readonly client: GeneratedClientAdapter,
    private readonly auth?: UserReadAuth,
  ) {
    // A read begun as one person is never the answer for the next.
    auth?.subscribe((state) => {
      const who = `${state.status}:${state.user?.id ?? ""}`;
      if (who !== this.signedInAs) this.inflight = null;
      this.signedInAs = who;
    });
  }

  /** The signed-in user. Calls made while one is in flight share its answer:
   *  components mounting together each asked, one round trip apiece. */
  current() {
    if (this.inflight) return this.inflight;
    const request = this.client.request(() => UsersService.userCurrentGet()).finally(() => {
      if (this.inflight === request) this.inflight = null;
    });
    this.inflight = request;
    return request;
  }

  ensureFirstWorkspace(payload: FirstWorkspaceRequest = {}) {
    return this.client.request(() => UsersService.usersEnsureFirstWorkspace(payload));
  }

  /** Keep what the signed-in person does, replacing any earlier answer, and
   *  answer with the whole user. `{ jobs: [] }` records that they skipped the
   *  question, so it is not asked again. */
  setWork(payload: WorkAnswerRequest) {
    return this.changed(this.client.request(() => UsersService.usersWorkSet(payload)));
  }

  /** Whether this local installation can send email. 404 on a server. */
  emailDelivery() {
    return this.client.request(() => UsersService.userEmailDeliveryGet());
  }

  /** Send a test email to the signed-in user's own address. Local installations
   *  only; answers `{ ok, message }`, where `message` is fit to show. */
  sendTestEmail() {
    return this.client.request(() => UsersService.userEmailDeliveryTest());
  }

  getProfile() {
    return this.client.request(() => UsersService.userProfileGet());
  }

  upsertProfile(payload: UserProfileRequest) {
    return this.changed(this.client.request(() => UsersService.userProfileUpsert(payload)));
  }

  /** After a write, a read that started before it, or the auth check's
   *  copy, would answer with the user as they were. */
  private async changed<T>(write: Promise<T>): Promise<T> {
    const result = await write;
    this.inflight = null;
    this.auth?.forgetRecentUser();
    return result;
  }

  /** Delete the signed-in person's account for good. `confirm_email` is the
   *  account's own address, typed by the person. Every session ends, this one
   *  included; refusals (409 `ACCOUNT_DELETION_SOLE_OWNER`, a billing code,
   *  400 `ACCOUNT_DELETION_CONFIRMATION_MISMATCH`) change nothing. */
  deleteAccount(payload: AccountDeletionRequest) {
    return this.client.request(() => UsersService.userCurrentDelete(payload));
  }
}
