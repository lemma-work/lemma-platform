// Framework-agnostic agent conversation controller.
//
// This is the state machine extracted from the `useAssistantSession` React hook:
// streaming SSE consumption, tool-token parsing, reconnect-with-backoff,
// create/load/send/resume/stop, and conversation status tracking — with NO React
// and NO DOM. It exposes an observable store (`subscribe`/`getState`) so it can
// drive the React hooks today and vanilla/web-component surfaces next, from one
// implementation. The React hook is now a thin adapter over this class.
import type { LemmaClient } from "../../client.js";
import { parseSSEJson, readSSE, type SseRawEvent } from "../../streams.js";
import type {
  AgentRuntimeConfig,
  Conversation,
  ConversationMessage,
  ConversationModel,
  CursorPage,
} from "../../types.js";
import { parseAssistantStreamEvent, upsertConversationMessage } from "../../assistant-events.js";
import {
  conversationMessageText,
  getLatestAssistantMessage,
  isConversationRunningStatus,
  normalizeConversationStatus,
} from "./messages.js";
import { STREAM_RECONNECT_MAX_MS, StreamProgress, conversationIsClosed } from "./stream-progress.js";

export interface ConversationScope {
  podId?: string | null;
  agentName?: string | null;
  /** @deprecated Use agentName instead. */
  assistantName?: string | null;
  /** @deprecated Use agentName instead. */
  assistantId?: string | null;
  organizationId?: string | null;
}

export interface CreateConversationInput {
  title?: string | null;
  instructions?: string | null;
  metadata?: Record<string, unknown> | null;
  model?: ConversationModel | null;
  agentRuntime?: AgentRuntimeConfig | null;
  podId?: string | null;
  agentName?: string | null;
  /** Parent conversation id for sub-agent (child) conversations. */
  parentId?: string | null;
  /** @deprecated Use agentName instead. */
  assistantName?: string | null;
  /** @deprecated Use agentName instead. */
  assistantId?: string | null;
  organizationId?: string | null;
  setActive?: boolean;
}

export interface SendAssistantMessageOptions {
  conversationId?: string | null;
  metadata?: Record<string, unknown> | null;
  syncOnTurnEnd?: boolean;
}

export interface ResumeAssistantOptions {
  conversationId?: string | null;
  /** When true, skips resume unless conversation status is currently RUNNING. */
  onlyIfRunning?: boolean;
  syncOnTurnEnd?: boolean;
}

export interface AssistantStreamingTool {
  toolCallId?: string;
  toolName: string;
  args?: Record<string, unknown>;
  state: "call" | "result";
  result?: Record<string, unknown>;
}

/** Observable, render-agnostic snapshot of a single agent conversation. */
export interface AgentSessionState {
  conversationId: string | null;
  conversation: Conversation | null;
  status?: string;
  messages: ConversationMessage[];
  streamingText: string;
  streamingThinking: string;
  streamingTool: AssistantStreamingTool | null;
  isStreaming: boolean;
  error: Error | null;
}

export interface AgentControllerOptions {
  client: LemmaClient;
  /** Default pod/agent scope applied when a call doesn't override it. */
  scope?: ConversationScope;
  instructions?: string | null;
  syncOnTurnEnd?: boolean;
  /** Conversation to start attached to (mirrors the hook's `conversationId` prop). */
  initialConversationId?: string | null;
  onEvent?: (event: SseRawEvent, payload: unknown | null) => void;
  onStatus?: (status: string) => void;
  onMessage?: (message: ConversationMessage) => void;
  /** The conversation was renamed mid-stream by the server's title generator. */
  onTitle?: (title: string, conversationId: string | null) => void;
  onError?: (error: unknown) => void;
  /**
   * Something the runtime wants the person to read, which is not an error and
   * not a run status: a model the harness no longer offers, a provider session
   * that was lost and restarted, an image that could not be saved.
   *
   * A host writes these with a human sentence in them and the backend forwards
   * them; nothing consumed them, so they were written and dropped. Delivered
   * separately from `onError` because the run is fine -- a consumer should show
   * these and carry on.
   */
  onNotice?: (notice: string, kind: string | undefined) => void;
}

/** Derived, render-ready outputs computed from a session snapshot. */
export interface AgentOutputs {
  latestAssistantMessage: ConversationMessage | null;
  output: ConversationMessage | null;
  outputText: string;
  finalOutput: ConversationMessage | null;
  finalOutputText: string;
}

// --- pure helpers (ported verbatim from the hook) ---------------------------

function normalizeError(error: unknown, fallback: string): Error {
  if (error instanceof Error) return error;
  if (typeof error === "string" && error.trim()) return new Error(error.trim());
  return new Error(fallback);
}

function applyPodScope(client: LemmaClient, podId?: string | null): LemmaClient {
  const resolvedPodId = podId ?? client.podId;
  if (resolvedPodId && resolvedPodId !== client.podId) {
    return client.withPod(resolvedPodId);
  }
  return client;
}

function requireConversationId(conversationId?: string | null): string {
  if (!conversationId) {
    throw new Error("conversationId is required.");
  }
  return conversationId;
}

function waitForStreamReconnect(attempt: number, signal: AbortSignal): Promise<boolean> {
  if (signal.aborted) return Promise.resolve(false);

  const delayMs = Math.min(2 ** Math.min(Math.max(attempt - 1, 0), 4) * 1000, STREAM_RECONNECT_MAX_MS);
  return new Promise((resolve) => {
    let timeoutId: ReturnType<typeof setTimeout>;
    const handleAbort = () => {
      clearTimeout(timeoutId);
      resolve(false);
    };
    timeoutId = setTimeout(() => {
      signal.removeEventListener("abort", handleAbort);
      resolve(true);
    }, delayMs);
    signal.addEventListener("abort", handleAbort, { once: true });
  });
}

function normalizeScope(
  client: LemmaClient,
  defaults: ConversationScope,
  override?: ConversationScope,
): ConversationScope {
  const resolvedAgentName = override?.agentName
    ?? override?.assistantName
    ?? override?.assistantId
    ?? defaults.agentName
    ?? defaults.assistantName
    ?? defaults.assistantId
    ?? null;

  return {
    podId: override?.podId ?? defaults.podId ?? client.podId ?? null,
    agentName: resolvedAgentName,
    assistantName: override?.assistantName ?? defaults.assistantName ?? null,
    assistantId: override?.assistantId ?? defaults.assistantId ?? null,
    organizationId: override?.organizationId ?? defaults.organizationId ?? null,
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

function parseMaybeJsonValue(value: unknown): unknown {
  if (typeof value !== "string") return value;
  const trimmed = value.trim();
  if (!trimmed) return value;
  try {
    return JSON.parse(trimmed);
  } catch {
    return value;
  }
}

function parseMaybeJsonObject(value: unknown): Record<string, unknown> {
  const parsed = parseMaybeJsonValue(value);
  return isRecord(parsed) ? parsed : {};
}

function normalizeToolResult(value: unknown): Record<string, unknown> {
  const parsed = parseMaybeJsonValue(value);
  if (isRecord(parsed)) return parsed;
  if (Array.isArray(parsed)) return { output: parsed };
  if (typeof parsed === "undefined" || parsed === null) return {};
  return { output: parsed };
}

function parseStreamingToolToken(token: string): AssistantStreamingTool | null {
  const parsed = parseMaybeJsonValue(token);
  if (!isRecord(parsed)) return null;

  const toolName = [parsed.tool_name, parsed.toolName, parsed.name]
    .find((value) => typeof value === "string" && value.trim().length > 0);
  if (typeof toolName !== "string") return null;

  const rawToolCallId = [parsed.tool_call_id, parsed.toolCallId, parsed.call_id, parsed.id]
    .find((value) => typeof value === "string" && value.trim().length > 0);
  const rawArgs = parsed.tool_args ?? parsed.tool_input ?? parsed.args ?? parsed.arguments ?? parsed.input;
  const rawResult = parsed.tool_result ?? parsed.tool_output ?? parsed.result ?? parsed.output;
  const hasResult = typeof rawResult !== "undefined";

  return {
    ...(typeof rawToolCallId === "string" ? { toolCallId: rawToolCallId } : {}),
    toolName,
    args: parseMaybeJsonObject(rawArgs),
    state: hasResult ? "result" : "call",
    ...(hasResult ? { result: normalizeToolResult(rawResult) } : {}),
  };
}

function parsePartialStreamingToolToken(token: string): AssistantStreamingTool | null {
  const toolNameMatch = /"(?:tool_name|toolName|name)"\s*:\s*"((?:\\.|[^"\\])*)"/.exec(token);
  if (!toolNameMatch?.[1]) return null;

  const idMatch = /"(?:tool_call_id|toolCallId|call_id|id)"\s*:\s*"((?:\\.|[^"\\])*)"/.exec(token);
  const unescapeJsonString = (value: string): string => {
    try {
      return JSON.parse(`"${value}"`) as string;
    } catch {
      return value;
    }
  };

  return {
    ...(idMatch?.[1] ? { toolCallId: unescapeJsonString(idMatch[1]) } : {}),
    toolName: unescapeJsonString(toolNameMatch[1]),
    args: {},
    state: "call",
  };
}

function resolveResumeInput(
  input?: string | null | ResumeAssistantOptions,
): ResumeAssistantOptions {
  if (typeof input === "string" || input === null) {
    return { conversationId: input };
  }
  return input ?? {};
}

/**
 * Compute the render-ready outputs (latest assistant message, streaming/settled
 * text, final answer) from a session snapshot. Pure — shared by every surface so
 * "what is the answer" is identical in a hook, a web component, or the product.
 */
export function selectAgentOutputs(state: AgentSessionState): AgentOutputs {
  const latestAssistantMessage = getLatestAssistantMessage(state.messages);
  const output = latestAssistantMessage ?? null;
  const latestAssistantText = conversationMessageText(latestAssistantMessage);
  const settled = !state.isStreaming && !isConversationRunningStatus(state.status);
  return {
    latestAssistantMessage,
    output,
    outputText: state.streamingText.trim() || latestAssistantText,
    finalOutput: settled ? output : null,
    finalOutputText: settled ? latestAssistantText : "",
  };
}

// --- the controller ---------------------------------------------------------

export class AgentController {
  private options: AgentControllerOptions;
  private state: AgentSessionState;
  private readonly listeners = new Set<() => void>();

  private abort: AbortController | null = null;
  /** The owner has gone, so what was being read then is not to open a stream.
   *  Until it is back: React runs the same controller again after a remount. */
  private gone = false;
  private streamingBuffer = "";
  private streamingThinkingBuffer = "";
  private streamingToolToken = "";
  private autoResumedKey: string | null = null;
  private streamReconnectCount = 0;
  private readonly streamProgress = new StreamProgress();
  private pendingFlush: ReturnType<typeof setTimeout> | null = null;
  private pendingThinkingFlush: ReturnType<typeof setTimeout> | null = null;

  constructor(options: AgentControllerOptions) {
    this.options = options;
    this.state = {
      conversationId: options.initialConversationId ?? null,
      conversation: null,
      status: undefined,
      messages: [],
      streamingText: "",
      streamingThinking: "",
      streamingTool: null,
      isStreaming: false,
      error: null,
    };
  }

  // -- store ------------------------------------------------------------------

  subscribe = (listener: () => void): (() => void) => {
    this.gone = false;
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  /** Stable snapshot for `useSyncExternalStore`: identity changes only on patch. */
  getState = (): AgentSessionState => this.state;

  /** Replace the live options (client/scope/callbacks); does not emit. */
  setOptions = (options: AgentControllerOptions): void => {
    this.options = options;
  };

  private emit(): void {
    for (const listener of this.listeners) listener();
  }

  private patch(partial: Partial<AgentSessionState>): void {
    this.state = { ...this.state, ...partial };
    this.emit();
  }

  private get client(): LemmaClient {
    return this.options.client;
  }

  private get scopeDefaults(): ConversationScope {
    return this.options.scope ?? {};
  }

  private setConversationStatus(nextStatus?: string): void {
    const normalized = normalizeConversationStatus(nextStatus);
    this.patch({ status: normalized });
    if (normalized) {
      this.options.onStatus?.(normalized);
    }
  }

  /** Apply a rename that arrived on the stream to the record we already hold. */
  private setConversationTitle(title: string, conversationId: string | null): void {
    const conversation = this.state.conversation;
    if (conversation && (!conversationId || conversation.id === conversationId)) {
      this.patch({ conversation: { ...conversation, title } });
    }
    this.options.onTitle?.(title, conversationId);
  }

  // -- streaming text buffering ----------------------------------------------

  private appendStreamingToken(token: string): void {
    if (!token) return;
    this.streamingBuffer += token;
    if (!this.pendingFlush) {
      this.pendingFlush = setTimeout(() => {
        this.pendingFlush = null;
        this.patch({ streamingText: this.streamingBuffer });
      }, 0);
    }
  }

  private clearStreamingText(): void {
    if (this.pendingFlush) {
      clearTimeout(this.pendingFlush);
      this.pendingFlush = null;
    }
    this.streamingBuffer = "";
    this.patch({ streamingText: "" });
  }

  private appendStreamingThinking(token: string): void {
    if (!token) return;
    this.streamingThinkingBuffer += token;
    if (!this.pendingThinkingFlush) {
      this.pendingThinkingFlush = setTimeout(() => {
        this.pendingThinkingFlush = null;
        this.patch({ streamingThinking: this.streamingThinkingBuffer });
      }, 0);
    }
  }

  private clearStreamingThinking(): void {
    if (this.pendingThinkingFlush) {
      clearTimeout(this.pendingThinkingFlush);
      this.pendingThinkingFlush = null;
    }
    this.streamingThinkingBuffer = "";
    this.patch({ streamingThinking: "" });
  }

  private clearStreamingTool(): void {
    this.streamingToolToken = "";
    this.patch({ streamingTool: null });
  }

  // -- lifecycle --------------------------------------------------------------

  cancel = (): void => {
    this.abort?.abort();
    this.abort = null;
  };

  /** The stream `controller` held is over, or never opened. When a newer one
   *  has taken its place, what is on screen is the newer one's to clear. */
  private release(controller: AbortController): void {
    if (this.abort !== null && this.abort !== controller) return;
    this.abort = null;
    this.clearStreamingText();
    this.clearStreamingThinking();
    this.clearStreamingTool();
    this.patch({ isStreaming: false });
  }

  /** Abort any active stream and clear timers. Call when the owner unmounts. */
  destroy = (): void => {
    this.gone = true;
    this.abort?.abort();
    this.abort = null;
    if (this.pendingFlush) {
      clearTimeout(this.pendingFlush);
      this.pendingFlush = null;
    }
    if (this.pendingThinkingFlush) {
      clearTimeout(this.pendingThinkingFlush);
      this.pendingThinkingFlush = null;
    }
    this.listeners.clear();
  };

  setConversationId = (nextConversationId: string | null): void => {
    this.gone = false;
    this.abort?.abort();
    this.abort = null;
    if (this.state.conversationId === nextConversationId) {
      return;
    }
    this.autoResumedKey = null;
    this.streamingBuffer = "";
    this.streamingThinkingBuffer = "";
    this.streamingToolToken = "";
    this.streamReconnectCount = 0;
    if (this.pendingFlush) {
      clearTimeout(this.pendingFlush);
      this.pendingFlush = null;
    }
    if (this.pendingThinkingFlush) {
      clearTimeout(this.pendingThinkingFlush);
      this.pendingThinkingFlush = null;
    }
    this.patch({
      conversationId: nextConversationId,
      conversation: null,
      status: undefined,
      messages: [],
      streamingText: "",
      streamingThinking: "",
      streamingTool: null,
      isStreaming: false,
      error: null,
    });
  };

  clearMessages = (): void => {
    this.patch({ messages: [] });
  };

  // -- reads ------------------------------------------------------------------

  listConversations = async (input: {
    limit?: number;
    pageToken?: string;
    scope?: ConversationScope;
  } = {}): Promise<CursorPage<Conversation>> => {
    this.patch({ error: null });
    try {
      const scope = normalizeScope(this.client, this.scopeDefaults, input.scope);
      const scopedClient = applyPodScope(this.client, scope.podId);

      const response = await scopedClient.conversations.list({
        pod_id: scope.podId ?? undefined,
        agent_name: scope.agentName ?? undefined,
        limit: input.limit,
        page_token: input.pageToken,
      });

      return {
        items: response.items ?? [],
        limit: response.limit ?? input.limit ?? 20,
        next_page_token: response.next_page_token,
        total: (response as { total?: number }).total,
      };
    } catch (listError) {
      const normalized = normalizeError(listError, "Failed to list conversations.");
      this.patch({ error: normalized });
      this.options.onError?.(listError);
      return { items: [], limit: input.limit ?? 20, next_page_token: null };
    }
  };

  createConversation = async (input: CreateConversationInput = {}): Promise<Conversation> => {
    this.patch({ error: null });
    try {
      const scopedClient = applyPodScope(this.client, input.podId ?? this.scopeDefaults.podId ?? null);

      const payload = {
        title: input.title ?? undefined,
        instructions: typeof input.instructions === "undefined"
          ? this.options.instructions ?? undefined
          : input.instructions,
        metadata: input.metadata ?? undefined,
        pod_id: input.podId ?? this.scopeDefaults.podId ?? scopedClient.podId ?? undefined,
        agent_name: input.agentName
          ?? input.assistantName
          ?? input.assistantId
          ?? this.scopeDefaults.agentName
          ?? this.scopeDefaults.assistantName
          ?? this.scopeDefaults.assistantId
          ?? undefined,
        model: typeof input.model === "undefined"
          ? undefined
          : (input.model as unknown as never),
        agent_runtime: typeof input.agentRuntime === "undefined"
          ? undefined
          : input.agentRuntime,
        parent_id: input.parentId ?? undefined,
      };

      const created = await scopedClient.conversations.create(payload);

      if (input.setActive !== false) {
        this.autoResumedKey = null;
        this.streamingBuffer = "";
        this.streamingThinkingBuffer = "";
        if (this.pendingFlush) {
          clearTimeout(this.pendingFlush);
          this.pendingFlush = null;
        }
        if (this.pendingThinkingFlush) {
          clearTimeout(this.pendingThinkingFlush);
          this.pendingThinkingFlush = null;
        }
        this.patch({
          conversationId: created.id,
          conversation: created,
          messages: [],
          streamingText: "",
          streamingThinking: "",
        });
        this.setConversationStatus(created.status ?? undefined);
      }

      return created;
    } catch (createError) {
      const normalized = normalizeError(createError, "Failed to create conversation.");
      this.patch({ error: normalized });
      this.options.onError?.(createError);
      throw normalized;
    }
  };

  refreshConversation = async (explicitConversationId?: string | null): Promise<Conversation | null> => {
    const id = explicitConversationId ?? this.state.conversationId;
    if (!id) return null;
    return (await this.readConversation(id)).conversation;
  };

  /** Reads the record. `closed` is the server saying it is not there to be
   *  read, as against not having answered. */
  private readConversation = async (
    id: string,
  ): Promise<{ conversation: Conversation | null; closed: boolean }> => {
    this.patch({ error: null });
    try {
      const scope = normalizeScope(this.client, this.scopeDefaults);
      const scopedClient = applyPodScope(this.client, scope.podId);

      const nextConversation = await scopedClient.conversations.get(id, {
        pod_id: scope.podId ?? undefined,
      });

      this.patch({ conversation: nextConversation });
      this.setConversationStatus(
        typeof nextConversation.status === "string" ? nextConversation.status : undefined,
      );
      return { conversation: nextConversation, closed: false };
    } catch (refreshError) {
      const normalized = normalizeError(refreshError, "Failed to fetch conversation.");
      this.patch({ error: normalized });
      this.options.onError?.(refreshError);
      return { conversation: null, closed: conversationIsClosed(refreshError) };
    }
  };

  loadMessages = async (input: {
    conversationId?: string | null;
    limit?: number;
    pageToken?: string;
  } = {}): Promise<CursorPage<ConversationMessage>> => {
    const id = input.conversationId ?? this.state.conversationId;
    if (!id) {
      return { items: [], limit: input.limit ?? 20, next_page_token: null };
    }

    this.patch({ error: null });
    try {
      const response = await this.client.conversations.messages.list(id, {
        limit: input.limit,
        page_token: input.pageToken,
      });

      const nextMessages = response.items ?? [];
      if (this.state.conversationId !== id) {
        return {
          items: nextMessages,
          limit: response.limit ?? input.limit ?? 20,
          next_page_token: response.next_page_token,
        };
      }

      this.patch({
        messages: nextMessages.reduce(
          (accumulator, message) => upsertConversationMessage(accumulator, message),
          this.state.messages,
        ),
      });

      return {
        items: nextMessages,
        limit: response.limit ?? input.limit ?? 20,
        next_page_token: response.next_page_token,
      };
    } catch (messageError) {
      const normalized = normalizeError(messageError, "Failed to fetch conversation messages.");
      this.patch({ error: normalized });
      this.options.onError?.(messageError);
      return { items: [], limit: input.limit ?? 20, next_page_token: null };
    }
  };

  // -- streaming --------------------------------------------------------------

  private consume = async ({
    stream,
    controller,
    streamConversationId,
    syncAfterStream,
  }: {
    stream: ReadableStream<Uint8Array>;
    controller: AbortController;
    streamConversationId?: string | null;
    syncAfterStream?: boolean;
  }): Promise<void> => {
    this.patch({ isStreaming: true, error: null });
    this.clearStreamingText();
    this.clearStreamingThinking();
    let sawTerminalStatus = false;
    // Set where the buffer is cleared, read where the turn is reconciled.
    let unclaimedAnswer = false;
    let streamFailure: unknown = null;
    const opened = this.streamProgress.opened();
    const person = this.client.auth?.person;

    try {
      for await (const event of readSSE(stream)) {
        if (controller.signal.aborted) break;

        const payload = parseSSEJson(event);
        this.options.onEvent?.(event, payload);

        const parsed = parseAssistantStreamEvent(payload);
        if (parsed.interrupted) {
          // The transport gave up, not the run. Leaving `sawTerminalStatus`
          // false is what sends this into the catch-up-and-reconnect path
          // below, which is what the server is asking for.
          continue;
        }
        opened.heard(parsed.message?.id);
        if (parsed.notice) {
          this.options.onNotice?.(parsed.notice, parsed.noticeKind);
        }
        if (parsed.error) {
          const streamError = new Error(parsed.error);
          this.patch({ error: streamError });
          this.options.onError?.(streamError);
          this.setConversationStatus(parsed.status ?? "FAILED");
          sawTerminalStatus = true;
          this.clearStreamingText();
          this.clearStreamingThinking();
          this.clearStreamingTool();
          continue;
        }
        if (parsed.tokenKind === "stream_reset") {
          // What streamed so far is withdrawn: a retry starting the answer
          // over, or text the server learned late was reasoning (it follows
          // with the stream again, classified). It carries no text.
          this.clearStreamingText();
          this.clearStreamingThinking();
          continue;
        }
        if (parsed.token) {
          if (parsed.tokenKind === "tool") {
            this.streamingToolToken += parsed.token;
            const tool = parseStreamingToolToken(this.streamingToolToken)
              || parsePartialStreamingToolToken(this.streamingToolToken);
            if (tool?.state === "call") {
              this.patch({ streamingTool: tool });
              if (parseStreamingToolToken(this.streamingToolToken)) {
                this.streamingToolToken = "";
              }
            } else if (tool?.state === "result") {
              const current = this.state.streamingTool;
              this.patch({
                streamingTool: current?.toolCallId && current.toolCallId === tool.toolCallId
                  ? { ...current, ...tool }
                  : current,
              });
              this.streamingToolToken = "";
            }
          } else if (!parsed.tokenKind || parsed.tokenKind === "text") {
            this.appendStreamingToken(parsed.token);
          } else if (parsed.tokenKind === "thinking") {
            this.appendStreamingThinking(parsed.token);
          }
        }
        if (parsed.message) {
          this.patch({ messages: upsertConversationMessage(this.state.messages, parsed.message) });
          this.options.onMessage?.(parsed.message);
          const role = typeof parsed.message.role === "string"
            ? parsed.message.role.toLowerCase()
            : "";
          if (role === "assistant" || role === "tool") {
            this.clearStreamingText();
            this.clearStreamingThinking();
            this.clearStreamingTool();
          }
        }
        if (parsed.title) {
          this.setConversationTitle(
            parsed.title,
            parsed.conversationId ?? streamConversationId ?? this.state.conversationId,
          );
        }
        if (parsed.status) {
          this.setConversationStatus(parsed.status);
          if (!isConversationRunningStatus(parsed.status)) {
            sawTerminalStatus = true;
            // Read before the clear below: an answer still in the buffer when
            // the run ends never got its durable message.
            unclaimedAnswer = this.streamingBuffer.trim().length > 0;
            this.clearStreamingText();
            this.clearStreamingThinking();
            this.clearStreamingTool();
          }
        }
      }

    } catch (streamError) {
      if (!(streamError instanceof Error && streamError.name === "AbortError")) {
        streamFailure = streamError;
      }
    }

    try {
      if (!controller.signal.aborted) {
        const syncConversationId = streamConversationId ?? this.state.conversationId;
        if (!sawTerminalStatus && syncConversationId) {
          if (opened.madeProgress()) this.streamReconnectCount = 0;
          // Signed out is final for this loop: every request it makes would
          // answer 401, every ten seconds, for as long as it ran. So is
          // somebody else signed in.
          const isOver = () => (
            this.client.auth?.getState().status === "unauthenticated" || this.client.auth?.person !== person
          );
          while (!controller.signal.aborted) {
            if (isOver()) break;
            const { conversation: latestConversation, closed } = await this.readConversation(syncConversationId);
            if (closed) {
              // Deleted, or shared with somebody else now. The read has said
              // so, and there is no run here to go back to.
              streamFailure = null;
              break;
            }
            if (isOver()) break;
            await this.loadMessages({ conversationId: syncConversationId, limit: 100 });
            if (controller.signal.aborted) break;

            const latestStatus = latestConversation?.status ?? this.state.status;
            if (!isConversationRunningStatus(latestStatus)) {
              this.streamReconnectCount = 0;
              streamFailure = null;
              break;
            }

            this.streamReconnectCount += 1;
            const shouldReconnect = await waitForStreamReconnect(
              this.streamReconnectCount,
              controller.signal,
            );
            if (!shouldReconnect || isOver()) break;

            try {
              const scope = normalizeScope(this.client, this.scopeDefaults);
              const scopedClient = applyPodScope(this.client, scope.podId);
              const newStream = await scopedClient.conversations.resumeStream(syncConversationId, {
                pod_id: scope.podId ?? undefined,
                signal: controller.signal,
              });
              return await this.consume({
                stream: newStream,
                controller,
                streamConversationId: syncConversationId,
                syncAfterStream,
              });
            } catch (reconnectError) {
              if (reconnectError instanceof Error && reconnectError.name === "AbortError") break;
              streamFailure = reconnectError;
            }
          }
        } else if (syncConversationId) {
          // Text streamed as tokens that no durable message ever claimed is a
          // frame that never arrived: every assistant or tool message clears
          // the buffer as it lands, so anything left in it here is missing
          // from the transcript. Publishing is best-effort — it swallows its
          // own failures, and the fan-out drops a subscriber that falls behind
          // — so one list, when we can see something is gone. The buffer and
          // not the patched state: the state trails it by a flush.
          const answerWentMissing = unclaimedAnswer
            || this.streamingBuffer.trim().length > 0;
          if (syncAfterStream ?? this.options.syncOnTurnEnd) {
            await this.refreshConversation(syncConversationId);
            await this.loadMessages({ conversationId: syncConversationId, limit: 100 });
          } else if (answerWentMissing) {
            await this.loadMessages({ conversationId: syncConversationId, limit: 100 });
          }
        }

        if (!controller.signal.aborted && streamFailure) {
          const normalized = normalizeError(streamFailure, "Failed to stream conversation.");
          this.patch({ error: normalized });
          this.options.onError?.(streamFailure);
        }
      }
    } finally {
      if (controller.signal.aborted) this.streamReconnectCount = 0;
      this.release(controller);
    }
  };

  private async ensureConversation(overrideConversationId?: string | null): Promise<Conversation> {
    const existingId = overrideConversationId ?? this.state.conversationId;
    if (existingId) {
      // Avoid a network roundtrip on every send when we already hold it in state.
      if (this.state.conversation?.id === existingId) {
        return this.state.conversation;
      }
      const existing = await this.refreshConversation(existingId);
      if (existing) return existing;
      throw new Error("Failed to resolve existing conversation.");
    }
    throw new Error("conversationId is required. Create a conversation before sending a message.");
  }

  sendMessage = async (
    content: string,
    input: SendAssistantMessageOptions = {},
  ): Promise<Conversation> => {
    this.patch({ error: null });
    let opening: AbortController | null = null;
    try {
      const resolvedConversation = await this.ensureConversation(input.conversationId);
      const resolvedConversationId = requireConversationId(resolvedConversation.id);

      this.cancel();
      const controller = new AbortController();
      opening = controller;
      this.abort = controller;

      const scope = normalizeScope(this.client, this.scopeDefaults);
      const scopedClient = applyPodScope(this.client, scope.podId);

      const stream = await scopedClient.conversations.sendMessageStream(
        resolvedConversationId,
        { content, metadata: input.metadata ?? undefined },
        { pod_id: scope.podId ?? undefined, signal: controller.signal },
      );
      if (this.gone) {
        // The owner went while the conversation was being made or found. The
        // message is sent, and nobody is left to follow the run it started.
        controller.abort();
        this.release(controller);
        void stream.cancel().catch(() => undefined);
        return resolvedConversation;
      }

      this.setConversationStatus("RUNNING");
      await this.consume({
        stream,
        controller,
        streamConversationId: resolvedConversationId,
        syncAfterStream: input.syncOnTurnEnd,
      });
      return resolvedConversation;
    } catch (sendError) {
      if (opening) this.release(opening);
      const normalized = normalizeError(sendError, "Failed to send agent message.");
      this.patch({ error: normalized });
      this.options.onError?.(sendError);
      throw normalized;
    }
  };

  /**
   * Send a follow-up into a run that is already working.
   *
   * `sendMessage` is the wrong call for this. It cancels the stream in flight
   * and opens a second subscription for the same run, so the events between the
   * two are simply lost — the person sees their turn stop mid-answer. This
   * persists the message instead (joining the active run where the harness can
   * steer, queued for the next one where it cannot) and reattaches whatever
   * stream should be watching, which is what makes the answer arrive.
   */
  appendMessage = async (
    content: string,
    input: SendAssistantMessageOptions = {},
  ): Promise<void> => {
    this.patch({ error: null });
    try {
      const id = requireConversationId(input.conversationId ?? this.state.conversationId);
      const scope = normalizeScope(this.client, this.scopeDefaults);
      const scopedClient = applyPodScope(this.client, scope.podId);

      await scopedClient.conversations.appendMessage(
        id,
        { content, metadata: input.metadata ?? undefined },
        { pod_id: scope.podId ?? undefined },
      );
      // Forget the dedup key first: a steer never changes the conversation's
      // status, so a run whose stream had died looks identical to one still
      // being watched. `resumeIfRunning` still returns early while streaming,
      // so a live stream is left alone.
      this.autoResumedKey = null;
      void this.resumeIfRunning(id).catch(() => {});
    } catch (appendError) {
      const normalized = normalizeError(appendError, "Failed to send agent message.");
      this.patch({ error: normalized });
      this.options.onError?.(appendError);
      throw normalized;
    }
  };

  resume = async (input?: string | null | ResumeAssistantOptions): Promise<void> => {
    this.patch({ error: null });
    let opening: AbortController | null = null;
    try {
      const resumeInput = resolveResumeInput(input);
      const id = requireConversationId(resumeInput.conversationId ?? this.state.conversationId);

      if (resumeInput.onlyIfRunning && !isConversationRunningStatus(this.state.status)) {
        return;
      }

      this.cancel();
      const controller = new AbortController();
      opening = controller;
      this.abort = controller;

      const scope = normalizeScope(this.client, this.scopeDefaults);
      const scopedClient = applyPodScope(this.client, scope.podId);

      const stream = await scopedClient.conversations.resumeStream(id, {
        pod_id: scope.podId ?? undefined,
        signal: controller.signal,
      });

      this.setConversationStatus("RUNNING");
      await this.consume({
        stream,
        controller,
        streamConversationId: id,
        syncAfterStream: resumeInput.syncOnTurnEnd,
      });
    } catch (resumeError) {
      if (opening) this.release(opening);
      const normalized = normalizeError(resumeError, "Failed to resume conversation.");
      // Called off, by a newer stream or by leaving: nothing went wrong.
      if (opening?.signal.aborted) throw normalized;
      this.patch({ error: normalized });
      this.options.onError?.(resumeError);
      throw normalized;
    }
  };

  resumeIfRunning = async (explicitConversationId?: string | null): Promise<boolean> => {
    const id = explicitConversationId ?? this.state.conversationId;
    if (!id) return false;
    if (this.state.isStreaming) return false;

    const statusKey = normalizeConversationStatus(this.state.status);
    const resumeKey = `${id}:${statusKey ?? "UNKNOWN"}`;
    if (this.autoResumedKey === resumeKey) {
      return false;
    }

    const knownRunning = isConversationRunningStatus(this.state.status);
    if (!knownRunning) {
      const latestConversation = await this.refreshConversation(id);
      if (this.gone) return false;
      if (!latestConversation || !isConversationRunningStatus(latestConversation.status)) {
        return false;
      }
    }

    const previousResumeKey = this.autoResumedKey;
    this.autoResumedKey = resumeKey;
    try {
      await this.resume({ conversationId: id, onlyIfRunning: true });
      return true;
    } catch (error) {
      if (this.autoResumedKey === resumeKey) {
        this.autoResumedKey = previousResumeKey;
      }
      throw error;
    }
  };

  stop = async (explicitConversationId?: string | null): Promise<void> => {
    this.patch({ error: null });
    try {
      const id = requireConversationId(explicitConversationId ?? this.state.conversationId);

      const scope = normalizeScope(this.client, this.scopeDefaults);
      const scopedClient = applyPodScope(this.client, scope.podId);

      const stopped = await scopedClient.conversations.stopRun(id, { pod_id: scope.podId ?? undefined });
      this.setConversationStatus(normalizeConversationStatus(stopped.status) ?? "STOP_REQUESTED");
    } catch (stopError) {
      const normalized = normalizeError(stopError, "Failed to stop conversation.");
      this.patch({ error: normalized });
      this.options.onError?.(stopError);
      throw normalized;
    }
  };
}
