/**
 * An app opened as a Telegram Mini App, from its pod's bot.
 *
 * Telegram's own browser holds no Lemma session, and signing in from inside it
 * mostly dead-ends. But Telegram tells the page who opened it, in a signed
 * `initData`: the app host trades that for its access cookie and a token the
 * page calls the API with -- for a member who proved that Telegram account is
 * theirs (lemma-backend/app/modules/apps/api/controllers/app_access_controller.py).
 *
 * Telegram hands `initData` to the page in its address, as `#tgWebAppData=…`,
 * and to its own script as `Telegram.WebApp.initData`. An app routes away from
 * the address it opened at, so once the access page has traded it, it is kept
 * for the tab's life.
 */

export const TELEGRAM_ACCESS_PATH = "/_lemma/app-access/telegram";

const REMEMBERED_KEY = "lemma:telegram-launch";
const TOKEN_KEY = "lemma:telegram-token";
/** Ask for the next token this long before the current one stops working. */
const RENEW_BEFORE_MS = 60_000;
const EXCHANGE_TIMEOUT_MS = 10_000;

interface TelegramGlobal {
  Telegram?: { WebApp?: { initData?: unknown } };
}

/** The `initData` Telegram opened this page with, if it was. */
export function telegramLaunch(): string | null {
  if (typeof window === "undefined") return null;
  const fromScript = (window as unknown as TelegramGlobal).Telegram?.WebApp?.initData;
  if (typeof fromScript === "string" && fromScript) return fromScript;
  try {
    const fromAddress = new URLSearchParams(window.location.hash.replace(/^#/, "")).get("tgWebAppData");
    return fromAddress || null;
  } catch {
    return null;
  }
}

/**
 * Keep a launch the app host accepted, for the rest of this tab, and the token
 * it gave: the app the page reloads into starts with it rather than trading
 * the launch again for a second one.
 */
export function rememberTelegramLaunch(initData: string, access?: TelegramAccess): void {
  try {
    window.sessionStorage.setItem(REMEMBERED_KEY, initData);
    // The token is kept with the launch it was traded for: only that launch
    // may start with it.
    if (access) window.sessionStorage.setItem(TOKEN_KEY, JSON.stringify({ ...access, launch: initData }));
  } catch {
    // Storage refused: the app reads the launch from Telegram again and
    // trades it for its own token, which also works.
  }
}

/** Stop using a launch the app host no longer takes. */
export function forgetTelegramLaunch(): void {
  try {
    window.sessionStorage.removeItem(REMEMBERED_KEY);
    window.sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    // Nothing was kept.
  }
}

/** The token the access page was given for `initData`, once, if it is still good. */
function takeHandedOverToken(initData: string): TelegramAccess | null {
  try {
    const raw = window.sessionStorage.getItem(TOKEN_KEY);
    window.sessionStorage.removeItem(TOKEN_KEY);
    const access = raw ? (JSON.parse(raw) as Partial<TelegramAccess> & { launch?: unknown }) : null;
    // A token traded for another launch speaks for whoever opened that one.
    if (access?.launch !== initData) return null;
    if (typeof access.accessToken !== "string" || typeof access.expiresAt !== "number") return null;
    return access.expiresAt - Date.now() > RENEW_BEFORE_MS
      ? { accessToken: access.accessToken, expiresAt: access.expiresAt }
      : null;
  } catch {
    return null;
  }
}

/** A launch the access page traded in this tab, if any. */
export function rememberedTelegramLaunch(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem(REMEMBERED_KEY);
  } catch {
    return null;
  }
}

/** Telegram vouched for the launch, but nobody proved the account is theirs. */
export class TelegramAccountNotLinkedError extends Error {}

/** The app host would not take the launch: not signed by Telegram, too old, or
 *  not from a bot that offers this app. */
export class TelegramLaunchRefusedError extends Error {
  readonly status: number;

  constructor(status: number) {
    super(`The app host refused the Telegram launch (${status})`);
    this.status = status;
  }
}

/**
 * Whether the app host said no to the launch itself -- not Telegram's, too old,
 * not a bot of this app, or an account nobody linked -- rather than failing to
 * answer. Only a refusal is a reason to stop using the launch; a timeout, a
 * rate limit or a server error is asked again.
 */
export function isLaunchRefusal(error: unknown): boolean {
  if (error instanceof TelegramAccountNotLinkedError) return true;
  return error instanceof TelegramLaunchRefusedError
    && error.status >= 400 && error.status < 500
    && error.status !== 408 && error.status !== 429;
}

export interface TelegramAccess {
  accessToken: string;
  /** When the token stops working, if the host said. */
  expiresAt: number;
}

/**
 * Trade a launch for this host's access cookie and an API token.
 *
 * `framed` is Telegram Web, which shows the app in a frame on its own site,
 * where only a cookie made for a frame is sent.
 */
export async function exchangeTelegramLaunch(initData: string, framed: boolean): Promise<TelegramAccess> {
  const response = await fetch(TELEGRAM_ACCESS_PATH, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(framed ? { init_data: initData, embedded: true } : { init_data: initData }),
    credentials: "same-origin",
    cache: "no-store",
    signal: AbortSignal.timeout(EXCHANGE_TIMEOUT_MS),
  });
  const body = (await response.json().catch(() => null)) as Record<string, unknown> | null;
  if (response.status === 403 && body?.code === "TELEGRAM_ACCOUNT_NOT_LINKED") {
    throw new TelegramAccountNotLinkedError("This Telegram account isn't linked to Lemma");
  }
  if (!response.ok) throw new TelegramLaunchRefusedError(response.status);
  if (typeof body?.access_token !== "string" || !body.access_token) {
    throw new Error("The app host sent no token");
  }
  return {
    accessToken: body.access_token,
    expiresAt: typeof body.expires_at === "string" ? Date.parse(body.expires_at) : Number.NaN,
  };
}

/** The token a Telegram Mini App's requests carry, renewed from its launch. */
export class TelegramCredentials {
  private token: string | null = null;
  private expiresAt = Number.NaN;
  private renewing: Promise<string> | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;

  constructor(private readonly initData: string) {
    const handedOver = takeHandedOverToken(initData);
    if (handedOver) {
      this.token = handedOver.accessToken;
      this.expiresAt = handedOver.expiresAt;
      this.renewBeforeExpiry();
    }
  }

  current(): string | null {
    return this.token;
  }

  /**
   * The token, asking the app host for one when there is none or it has run
   * out -- a renewal before expiry that failed is asked again here, and a
   * failure to answer reaches the caller rather than a dead token.
   */
  ready(): Promise<string> {
    const live = this.token && !(this.expiresAt <= Date.now());
    return live ? Promise.resolve(this.token as string) : this.renew();
  }

  /** A fresh token. Callers asking at once share one question. */
  renew(): Promise<string> {
    if (!this.renewing) {
      const framed = typeof window !== "undefined" && window.parent !== window;
      this.renewing = exchangeTelegramLaunch(this.initData, framed)
        .then(({ accessToken, expiresAt }) => {
          // Kept for the tab, as the access page keeps one: the app may route
          // away from the address Telegram put it in.
          rememberTelegramLaunch(this.initData);
          this.token = accessToken;
          this.expiresAt = expiresAt;
          this.renewBeforeExpiry();
          return accessToken;
        })
        .finally(() => {
          this.renewing = null;
        });
    }
    return this.renewing;
  }

  private renewBeforeExpiry(): void {
    clearTimeout(this.timer);
    if (!Number.isFinite(this.expiresAt)) return;
    const wait = Math.max(0, this.expiresAt - Date.now() - RENEW_BEFORE_MS);
    this.timer = setTimeout(() => {
      // A miss here is retried by the next request's 401.
      this.renew().catch(() => undefined);
    }, wait);
  }
}
