import type { HttpClient } from "../http.js";
import type { ApprovalDecisionResponse } from "../openapi_client/models/ApprovalDecisionResponse.js";
import type { AgentRuntimeConfig } from "../openapi_client/models/AgentRuntimeConfig.js";
import type { AgentRuntimeProfileListResponse } from "../openapi_client/models/AgentRuntimeProfileListResponse.js";
import type { AgentRuntimeProfileResponse } from "../openapi_client/models/AgentRuntimeProfileResponse.js";
import type { AgentRunResponse } from "../openapi_client/models/AgentRunResponse.js";
import type { AgentRunStartResponse } from "../openapi_client/models/AgentRunStartResponse.js";
import type { ConversationChangesResponse } from "../openapi_client/models/ConversationChangesResponse.js";
import type { ConversationListResponse } from "../openapi_client/models/ConversationListResponse.js";
import type { ConversationRepositoryListResponse } from "../openapi_client/models/ConversationRepositoryListResponse.js";
import type { ConversationStatus } from "../openapi_client/models/ConversationStatus.js";
import type { ConversationType } from "../openapi_client/models/ConversationType.js";
import type { ConversationUsageResponse } from "../openapi_client/models/ConversationUsageResponse.js";
import type { CreateConversationRequest } from "../openapi_client/models/CreateConversationRequest.js";
import type { HarnessKind } from "../openapi_client/models/HarnessKind.js";
import type { PendingInteractionListResponse } from "../openapi_client/models/PendingInteractionListResponse.js";
import type { ResolveUserApprovalRequest } from "../openapi_client/models/ResolveUserApprovalRequest.js";
import type { SendMessageRequest } from "../openapi_client/models/SendMessageRequest.js";
import type { UpdateConversationRequest } from "../openapi_client/models/UpdateConversationRequest.js";
import type { UserApprovalListResponse } from "../openapi_client/models/UserApprovalListResponse.js";
import type {
  AvailableModelInfo,
  Conversation,
  ConversationMessage,
  ConversationModel,
  CursorPage,
} from "../types.js";

export const POD_DEFAULT_AGENT_SELECTOR = "POD_DEFAULT" as const;

type ConversationCreateInput = CreateConversationRequest & {
  agent_runtime?: AgentRuntimeConfig | null;
  agent_name?: string | null;
  harness_kind?: HarnessKind | null;
  model?: ConversationModel | null;
  model_name?: ConversationModel | null;
  pod_id?: string | null;
  profile_id?: string | null;
};

type ConversationUpdateInput = UpdateConversationRequest & {
  agent_runtime?: AgentRuntimeConfig | null;
  harness_kind?: HarnessKind | null;
  model?: ConversationModel | null;
  model_name?: ConversationModel | null;
  profile_id?: string | null;
};

/** A message to send, and the id that makes sending it again safe.
 *
 *  `client_message_id` names this send: the server stores a message once per
 *  id per conversation, and answers a repeat with the first send's run and
 *  `deduplicated: true`. Reuse it when retrying the same message; leave it out
 *  and one is made for each call. An id already in the metadata -- where the
 *  web app first carried it -- is used as is. */
export type SendMessageInput = SendMessageRequest & { client_message_id?: string | null };

function newClientMessageId(): string {
  const crypto = globalThis.crypto;
  if (crypto && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  return `msg-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

/** The payload with its client message id settled, once, before it is sent. */
export function withClientMessageId(payload: SendMessageInput): SendMessageInput {
  if (payload.client_message_id) return payload;
  const carried = payload.metadata?.client_message_id;
  return {
    ...payload,
    client_message_id: typeof carried === "string" && carried ? carried : newClientMessageId(),
  };
}

type UserApprovalDecision = ResolveUserApprovalRequest["decision"] | "APPROVE_ONCE" | "APPROVE_FOR_SESSION" | "DENY";

type ResolveUserApprovalInput = Omit<ResolveUserApprovalRequest, "decision"> & {
  decision: UserApprovalDecision;
};

function normalizeConversation<T extends Conversation | null>(conversation: T): T {
  if (!conversation) return conversation;
  const record = conversation as Conversation & { model_name?: ConversationModel | null };
  return {
    ...record,
    model: record.model ?? record.agent_runtime?.model_name ?? record.model_name ?? null,
    status: record.status ?? "waiting",
  } as T;
}

function normalizeConversationList(response: ConversationListResponse): CursorPage<Conversation> & ConversationListResponse {
  const items = (response.items ?? []).map((conversation) => normalizeConversation(conversation as Conversation));
  return {
    ...response,
    items,
  };
}

function normalizeMessage(message: ConversationMessage): ConversationMessage {
  return message;
}

export class ConversationsNamespace {
  private profileCatalogPromises = new Map<string, Promise<AgentRuntimeProfileListResponse>>();

  constructor(
    private readonly http: HttpClient,
    private readonly podId: () => string,
  ) {}

  private resolvePodId(explicitPodId?: string | null): string | undefined {
    if (typeof explicitPodId === "string") {
      return explicitPodId;
    }

    try {
      return this.podId();
    } catch {
      return undefined;
    }
  }

  private requirePodId(explicitPodId?: string | null): string {
    const podId = this.resolvePodId(explicitPodId);
    if (!podId) {
      throw new Error("pod_id is required for this conversation operation.");
    }
    return podId;
  }

  private listProfileCatalog(orgId: string): Promise<AgentRuntimeProfileListResponse> {
    const key = orgId.trim();
    const existing = this.profileCatalogPromises.get(key);
    if (existing) return existing;

    const request = this.http.request<AgentRuntimeProfileListResponse>(
      "GET",
      `/organizations/${encodeURIComponent(key)}/agent-runtime/profiles`,
    );
    this.profileCatalogPromises.set(key, request);
    return request;
  }

  private modelOptionsFromProfiles(catalog: AgentRuntimeProfileListResponse): AvailableModelInfo[] {
    return catalog.items.flatMap((profile) => {
      const catalogEntries = profile.model_catalog ?? [];
      const entries = catalogEntries.length > 0
        ? catalogEntries
        : profile.default_model_name
          ? [{
              name: profile.default_model_name,
              display_name: null,
              provider_model_name: profile.default_model_name,
              capabilities: [],
              default_model_settings: {},
              metadata: {},
            }]
          : [];

      return entries.map((model) => ({
        id: model.name as ConversationModel,
        name: model.display_name ?? model.name,
        agentRuntime: profile,
        agentRuntimeId: profile.id,
        profile,
        profile_id: profile.id,
        harness_kind: profile.derived_harness_kind,
        description: profile.name,
        runtime: {
          profile_id: profile.id,
          model_name: model.name,
        },
      }));
    });
  }

  private async resolveAgentRuntime(
    agentRuntime: AgentRuntimeConfig | null | undefined,
    model: ConversationModel | null | undefined,
    harnessKind: HarnessKind | null | undefined,
    profileId: string | null | undefined,
  ): Promise<AgentRuntimeConfig | null | undefined> {
    if (agentRuntime || !model) {
      return agentRuntime;
    }

    if (profileId) {
      return {
        profile_id: profileId,
        model_name: model,
      };
    }

    void harnessKind;
    return undefined;
  }

  list(options: {
    agent_name?: string | null;
    pod_id?: string | null;
    // Root conversations only by default; pass parent_id to fetch a
    // conversation's children (sub-agents or conversations pinned under a
    // PROJECT). `type` filters by CHAT / TASK / PROJECT and composes with it.
    parent_id?: string | null;
    type?: ConversationType | null;
    // Only conversations in this lifecycle state, e.g. WAITING for the ones
    // paused on somebody. Mirrors the Python SDK's `status`.
    status?: ConversationStatus | `${ConversationStatus}` | null;
    // The archive is a separate list, not a tail on this one: omit for the
    // history, pass true for what has been put away.
    archived?: boolean | null;
    // Titles containing this, case-insensitively; paged like the rest.
    search?: string | null;
    // false: only conversations of no channel (the chats list); true: only
    // those in a channel. Omitted: both.
    in_channel?: boolean | null;
    limit?: number;
    page_token?: string | null;
  } = {}): Promise<ConversationListResponse> {
    const podId = this.requirePodId(options.pod_id);
    return this.http.request<ConversationListResponse>("GET", `/pods/${podId}/conversations`, {
      params: {
        agent_name: options.agent_name === null
          ? POD_DEFAULT_AGENT_SELECTOR
          : options.agent_name,
        parent_id: options.parent_id,
        type: options.type,
        status: options.status,
        archived: options.archived,
        search: options.search,
        in_channel: options.in_channel,
        limit: options.limit ?? 20,
        page_token: options.page_token,
      },
    }).then(normalizeConversationList);
  }

  listByAgent(
    agentName: string,
    options: {
      pod_id?: string | null;
      limit?: number;
      page_token?: string | null;
    } = {},
  ): Promise<ConversationListResponse> {
    return this.list({ ...options, agent_name: agentName });
  }

  listDefault(
    options: {
      pod_id?: string | null;
      search?: string | null;
      in_channel?: boolean | null;
      limit?: number;
      page_token?: string | null;
    } = {},
  ): Promise<ConversationListResponse> {
    return this.list({ ...options, agent_name: POD_DEFAULT_AGENT_SELECTOR });
  }

  async listModels(options: { orgId?: string | null } = {}): Promise<{ items: AvailableModelInfo[]; limit: number; next_page_token: null }> {
    const orgId = options.orgId?.trim();
    if (orgId) {
      const catalog = await this.listProfileCatalog(orgId);
      const items = this.modelOptionsFromProfiles(catalog);
      return {
        items,
        limit: items.length,
        next_page_token: null,
      };
    }

    // Models are org-scoped: they come from runtime profiles, including the
    // harness profiles that replaced the local daemon's global catalog.
    return { items: [], limit: 0, next_page_token: null };
  }

  async create(payload: ConversationCreateInput = {}): Promise<Conversation> {
    const podId = this.requirePodId(payload.pod_id);
    const { agent_name, harness_kind, model, model_name, pod_id, profile_id, ...requestBody } = payload;
    const agentRuntime = await this.resolveAgentRuntime(
      requestBody.agent_runtime,
      model_name ?? model,
      harness_kind,
      profile_id,
    );
    const body: CreateConversationRequest = {
      ...requestBody,
      agent_name: agent_name ?? undefined,
      agent_runtime: agentRuntime,
    };

    void pod_id;

    return this.http.request<Conversation>("POST", `/pods/${podId}/conversations`, {
      body,
    }).then(normalizeConversation);
  }

  createForAgent(
    agentName: string,
    payload: Omit<ConversationCreateInput, "agent_name"> = {},
  ): Promise<Conversation> {
    return this.create({
      ...payload,
      agent_name: agentName,
    });
  }

  /** The GitHub repositories a conversation can be opened in, in this pod:
   *  what `create({ repository })` accepts. `complete` is false when the
   *  installation covers more than are listed; create still takes those. */
  repositories(options: { pod_id?: string | null } = {}): Promise<ConversationRepositoryListResponse> {
    const podId = this.requirePodId(options.pod_id);
    return this.http.request<ConversationRepositoryListResponse>("GET", `/pods/${podId}/conversations/repositories`);
  }

  get(conversationId: string, options: { pod_id?: string | null } = {}): Promise<Conversation> {
    const podId = this.requirePodId(options.pod_id);
    return this.http.request<Conversation>("GET", `/pods/${podId}/conversations/${conversationId}`)
      .then(normalizeConversation);
  }

  /** What a conversation opened with `repository` has changed in its checkout:
   *  every file that differs from where its branch left the start point --
   *  commits not yet pushed, edits not yet committed -- and its untracked
   *  files, with line counts. `patch: true` adds the unified diff, cut at
   *  `max_patch_bytes` (`truncated` says so).
   *
   *  `state` is `ready` when it was read. Otherwise it says why not:
   *  `no_repository`, `not_checked_out` (the machine answered and holds no
   *  checkout), `machine_unavailable` (the machine is not running and is not
   *  started to answer -- so too before the conversation's first run) or
   *  `elsewhere` (its last run worked on the person's own Mac). A read that
   *  outlives its ceiling is a 504. Only the conversation's owner may read it. */
  changes(
    conversationId: string,
    options: { patch?: boolean; max_patch_bytes?: number | null; pod_id?: string | null } = {},
  ): Promise<ConversationChangesResponse> {
    const podId = this.requirePodId(options.pod_id);
    return this.http.request<ConversationChangesResponse>(
      "GET",
      `/pods/${podId}/conversations/${conversationId}/changes`,
      {
        params: {
          patch: options.patch ? true : undefined,
          max_patch_bytes: options.max_patch_bytes ?? undefined,
        },
      },
    );
  }

  /** What a conversation has cost its owner so far, in US dollars and model
   *  tokens: `totals` over every run, and `runs` (newest first) each with its
   *  own `usage`. A run with `usage: null` reported nothing -- an Agent Host
   *  harness that sends no usage, or a turn not finished yet -- and is counted
   *  in `unreported_run_count`; show the total as incomplete then, not as $0.
   *  Sub-agent conversations are not included: read each one's own. */
  usage(conversationId: string, options: { pod_id?: string | null } = {}): Promise<ConversationUsageResponse> {
    const podId = this.requirePodId(options.pod_id);
    return this.http.request<ConversationUsageResponse>("GET", `/pods/${podId}/conversations/${conversationId}/usage`);
  }

  /** One run of a conversation: its status, output, error and token usage. The
   *  latest run is `last_run_id` on the conversation; a send's is
   *  `agent_run_id` on its answer. */
  run(conversationId: string, runId: string, options: { pod_id?: string | null } = {}): Promise<AgentRunResponse> {
    const podId = this.requirePodId(options.pod_id);
    return this.http.request<AgentRunResponse>("GET", `/pods/${podId}/conversations/${conversationId}/runs/${runId}`);
  }

  async update(
    conversationId: string,
    payload: ConversationUpdateInput,
    options: { pod_id?: string | null } = {},
  ): Promise<Conversation> {
    const podId = this.requirePodId(options.pod_id);
    const { harness_kind, model, model_name, profile_id, ...requestBody } = payload;
    const agentRuntime = await this.resolveAgentRuntime(
      requestBody.agent_runtime,
      model_name ?? model,
      harness_kind,
      profile_id,
    );
    const body: UpdateConversationRequest = {
      ...requestBody,
      agent_runtime: agentRuntime,
    };

    return this.http.request<Conversation>("PATCH", `/pods/${podId}/conversations/${conversationId}`, {
      body,
    }).then(normalizeConversation);
  }

  sendMessageStream(
    conversationId: string,
    payload: SendMessageInput,
    options: { pod_id?: string | null; signal?: AbortSignal } = {},
  ) {
    const podId = this.requirePodId(options.pod_id);
    return this.http.stream(`/pods/${podId}/conversations/${conversationId}/messages`, {
      method: "POST",
      body: withClientMessageId(payload),
      signal: options.signal,
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
    });
  }

  appendMessage(
    conversationId: string,
    payload: SendMessageInput,
    options: { pod_id?: string | null; signal?: AbortSignal } = {},
  ): Promise<AgentRunStartResponse> {
    const podId = this.requirePodId(options.pod_id);
    return this.http.request<AgentRunStartResponse>(
      "POST",
      `/pods/${podId}/conversations/${conversationId}/messages/append`,
      {
        body: withClientMessageId(payload),
        signal: options.signal,
      },
    );
  }

  /**
   * Take back a message sent while a run was working, before the agent has seen
   * it. Rejects with a 409 once a run has read it, or once it is on its way to
   * an Agent Host turn.
   */
  withdrawMessage(
    conversationId: string,
    messageId: string,
    options: { pod_id?: string | null; signal?: AbortSignal } = {},
  ): Promise<void> {
    const podId = this.requirePodId(options.pod_id);
    return this.http.request<void>(
      "DELETE",
      `/pods/${podId}/conversations/${conversationId}/messages/${messageId}`,
      { signal: options.signal },
    );
  }

  retryFailedRun(
    conversationId: string,
    options: { pod_id?: string | null; signal?: AbortSignal } = {},
  ): Promise<AgentRunStartResponse> {
    const podId = this.requirePodId(options.pod_id);
    return this.http.request<AgentRunStartResponse>(
      "POST",
      `/pods/${podId}/conversations/${conversationId}/retry`,
      {
        signal: options.signal,
      },
    );
  }

  resumeStream(
    conversationId: string,
    options: {
      pod_id?: string | null;
      signal?: AbortSignal;
      agent_run_id?: string | null;
    } = {},
  ) {
    const podId = this.requirePodId(options.pod_id);
    return this.http.stream(`/pods/${podId}/conversations/${conversationId}/stream`, {
      signal: options.signal,
      params: { agent_run_id: options.agent_run_id },
      headers: {
        Accept: "text/event-stream",
      },
    });
  }

  stopRun(conversationId: string, options: { pod_id?: string | null } = {}): Promise<Conversation> {
    const podId = this.requirePodId(options.pod_id);
    return this.http.request<Conversation>("POST", `/pods/${podId}/conversations/${conversationId}/stop`, {
      body: {},
    }).then(normalizeConversation);
  }

  readonly messages = {
    list: (
      conversationId: string,
      options: {
        limit?: number;
        page_token?: string | null;
        before_sequence?: number | null;
        after_sequence?: number | null;
        pod_id?: string | null;
      } = {},
    ): Promise<CursorPage<ConversationMessage>> => {
      const podId = this.requirePodId(options.pod_id);
      return this.http.request<CursorPage<ConversationMessage>>(
        "GET",
        `/pods/${podId}/conversations/${conversationId}/messages`,
        {
          params: {
            page_token: options.page_token,
            before_sequence: options.before_sequence,
            after_sequence: options.after_sequence,
            limit: options.limit ?? 100,
          },
        },
      ).then((response) => ({
        ...response,
        items: (response.items ?? []).map(normalizeMessage),
      }));
    },

    send: (
      conversationId: string,
      payload: SendMessageInput,
      options: { pod_id?: string | null } = {},
    ): Promise<unknown> => {
      const podId = this.requirePodId(options.pod_id);
      return this.http.request<unknown>("POST", `/pods/${podId}/conversations/${conversationId}/messages`, {
        body: withClientMessageId(payload),
      });
    },
  };

  /**
   * Questions, approvals and Agent Host permission requests waiting on the
   * caller, across their own conversations in the pod, longest-waiting first.
   * Answer one with `approvals.resolve`, passing its `tool_call_id` as the
   * approval id. Mirrors the Python SDK's `pending_interactions`.
   */
  pendingInteractions(options: {
    pod_id?: string | null;
    limit?: number;
    page_token?: string | null;
  } = {}): Promise<PendingInteractionListResponse> {
    const podId = this.requirePodId(options.pod_id);
    return this.http.request<PendingInteractionListResponse>(
      "GET",
      `/pods/${podId}/conversations/pending-interactions`,
      { params: { limit: options.limit ?? 50, page_token: options.page_token } },
    );
  }

  readonly approvals = {
    list: (
      conversationId: string,
      options: { pod_id?: string | null } = {},
    ): Promise<UserApprovalListResponse> => {
      const podId = this.requirePodId(options.pod_id);
      return this.http.request<UserApprovalListResponse>(
        "GET",
        `/pods/${podId}/conversations/${conversationId}/approvals`,
      );
    },

    resolve: (
      conversationId: string,
      approvalId: string,
      payload: ResolveUserApprovalInput,
      options: { pod_id?: string | null } = {},
    ): Promise<ApprovalDecisionResponse> => {
      const podId = this.requirePodId(options.pod_id);
      const body: ResolveUserApprovalRequest = {
        ...payload,
        decision: payload.decision as ResolveUserApprovalRequest["decision"],
      };

      return this.http.request<ApprovalDecisionResponse>(
        "POST",
        `/pods/${podId}/conversations/${conversationId}/approvals/${approvalId}/decision`,
        { body },
      );
    },
  };
}
