/** The longest a reconnect waits, and how long a stream has to last to count
 *  as one that worked. */
export const STREAM_RECONNECT_MAX_MS = 10_000;

/** Whether the server said this conversation is not there to be read: deleted,
 *  or no longer this person's to open. Asking again gets the same answer. */
export function conversationIsClosed(error: unknown): boolean {
  const status = (error as { statusCode?: unknown } | null | undefined)?.statusCode;
  return status === 403 || status === 404 || status === 410;
}

/** One stream of a run, from when it opened. */
export interface OpenedStream {
  /** It said something; `messageId` when that was a message. */
  heard(messageId?: string): void;
  /** Whether it got the run anywhere. */
  madeProgress(): boolean;
}

/**
 * Whether the streams carrying a run are getting anywhere, which is what
 * resets the reconnect backoff.
 *
 * Opening is not progress, and neither is saying something: a stream that
 * opens, sends one frame and ends would then be re-opened every second, with
 * the conversation read again each time, for as long as it read RUNNING. A
 * message nobody had seen is progress, and so is having lasted as long as the
 * longest wait.
 */
export class StreamProgress {
  private readonly messages = new Set<string>();

  opened(): OpenedStream {
    const openedAt = Date.now();
    let spoke = false;
    let news = false;
    return {
      heard: (messageId) => {
        spoke = true;
        if (messageId === undefined || this.messages.has(messageId)) return;
        this.messages.add(messageId);
        news = true;
      },
      madeProgress: () => news || (spoke && Date.now() - openedAt >= STREAM_RECONNECT_MAX_MS),
    };
  }
}
