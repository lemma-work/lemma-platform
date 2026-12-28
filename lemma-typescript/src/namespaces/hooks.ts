import type { GeneratedClientAdapter } from "../generated.js";
import type { HookResponse } from "../openapi_client/models/HookResponse.js";
import type { HooksResponse } from "../openapi_client/models/HooksResponse.js";
import type { IssuedHookResponse } from "../openapi_client/models/IssuedHookResponse.js";
import type { UpdateHookRequest } from "../openapi_client/models/UpdateHookRequest.js";
import { HooksService } from "../openapi_client/services/HooksService.js";

export type { HookResponse, HooksResponse, IssuedHookResponse };

/**
 * Addresses a service outside the pod posts JSON to.
 *
 * Each delivery becomes one row in the hook's table, written as the member who
 * made the hook and marked as from outside the pod. With no `fields` the whole
 * body goes to the table's `payload` JSON column; `fields` maps columns to
 * dotted paths into the body (`$` is the whole body). `create` and `rotate`
 * return the secret and the address once.
 */
export class HooksNamespace {
  constructor(
    private readonly client: GeneratedClientAdapter,
    private readonly podId: () => string,
  ) {}

  list(): Promise<HooksResponse> {
    return this.client.request(() => HooksService.hookList(this.podId()));
  }

  get(name: string): Promise<HookResponse> {
    return this.client.request(() => HooksService.hookGet(this.podId(), name));
  }

  create(name: string, table: string, options: { fields?: Record<string, string> } = {}): Promise<IssuedHookResponse> {
    return this.client.request(() =>
      HooksService.hookCreate(this.podId(), {
        name,
        table,
        ...(options.fields !== undefined ? { fields: options.fields } : {}),
      }),
    );
  }

  /**
   * Switch a hook on or off, or change its mapping. `fields: null` goes back
   * to keeping the whole body in `payload`; leaving `fields` out keeps it.
   */
  update(name: string, changes: { enabled?: boolean; fields?: Record<string, string> | null }): Promise<HookResponse> {
    const body: UpdateHookRequest = {};
    if (changes.enabled !== undefined) body.enabled = changes.enabled;
    if (changes.fields !== undefined) body.fields = changes.fields;
    return this.client.request(() => HooksService.hookUpdate(this.podId(), name, body));
  }

  /** A new secret and address; the old address stops working at once. */
  rotate(name: string): Promise<IssuedHookResponse> {
    return this.client.request(() => HooksService.hookRotate(this.podId(), name));
  }

  delete(name: string): Promise<void> {
    return this.client.request(() => HooksService.hookDelete(this.podId(), name));
  }
}
