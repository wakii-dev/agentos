/**
 * "Cho phép Cowork đọc <trang>?" — the site-read-grant half of the host door
 * (spec cowork-sheet-row-enrich Q1, H9). Same split as approvals (B-P0-5):
 *
 * - the chat window may only ASK the host to open its decision window for one
 *   site ([`siteGrantReview`]) and LISTEN for the answer ([`onSiteGrantDecided`]);
 * - only the host-owned decision window hears the question
 *   ([`onSiteGrantReviewPayload`]) and sends the answer
 *   ([`siteGrantDecisionFromHostWindow`]); the host then stores the grant
 *   itself (`POST /devices/site-grants`) and tells the chat window.
 *
 * The command names are listed in `IPC_COMMANDS` (`ipc.ts`).
 */
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

/** Host → decision window: the site to ask about. */
export const SITE_GRANT_REVIEW_EVENT = "cowork://review-site-grant";
/** Host → chat window: what the person answered. */
export const SITE_GRANT_DECIDED_EVENT = "cowork://site-grant-decided";

/** The question the decision window shows (host-validated origin). */
export interface SiteGrantPrompt {
  requestId: string;
  origin: string;
}

/** The answer the chat window hears. */
export interface SiteGrantDecided extends SiteGrantPrompt {
  granted: boolean;
}

/**
 * Asks the host to open its decision window on one site. The host validates
 * `origin` (http/https, no path) and shows what it validated.
 */
export async function siteGrantReview(input: { requestId: string; origin: string }): Promise<void> {
  await invoke<null>("site_grant_review", { requestId: input.requestId, origin: input.origin });
}

/** Chat window: the person's answer. Anything not of that shape is dropped. */
export async function onSiteGrantDecided(
  cb: (e: { requestId: string; origin: string; granted: boolean }) => void,
): Promise<() => void> {
  return await listen<unknown>(SITE_GRANT_DECIDED_EVENT, (event) => {
    const decided = toDecided(event.payload);
    if (decided) cb(decided);
  });
}

/** Decision window: the host-validated question, or `null` when unreadable. */
export async function onSiteGrantReviewPayload(
  handler: (prompt: SiteGrantPrompt | null) => void,
): Promise<() => void> {
  return await listen<unknown>(SITE_GRANT_REVIEW_EVENT, (event) => handler(toPrompt(event.payload)));
}

/**
 * Sends the answer. Callable **only** from the host-owned decision window: the
 * chat window holds no capability for it and the host rejects it there too.
 */
export async function siteGrantDecisionFromHostWindow(
  prompt: SiteGrantPrompt,
  allow: boolean,
): Promise<SiteGrantDecided> {
  return await invoke<SiteGrantDecided>("site_grant_decide_native", {
    requestId: prompt.requestId,
    origin: prompt.origin,
    allow,
  });
}

export function toPrompt(raw: unknown): SiteGrantPrompt | null {
  if (typeof raw !== "object" || raw === null) return null;
  const { requestId, origin } = raw as Record<string, unknown>;
  if (typeof requestId !== "string" || !requestId || typeof origin !== "string" || !/^https?:\/\/[^/\s]+$/.test(origin)) {
    return null;
  }
  return { requestId, origin };
}

export function toDecided(raw: unknown): SiteGrantDecided | null {
  const prompt = toPrompt(raw);
  const granted = (raw as { granted?: unknown } | null)?.granted;
  return prompt && typeof granted === "boolean" ? { ...prompt, granted } : null;
}

// ── "Máy này": the person's own read grants, and taking one back (R-5) ──────
// Revoking only REDUCES what Cowork may do, so it is not a decision: the main
// window calls it directly and the host makes the call with its own bearer.

/** One live read grant, as the host lists it. */
export interface SiteGrant {
  grantId: string;
  /** `scheme://host[:port]` (server-normalised). */
  origin: string;
  /** The server's timestamp, or `null` when it sent none. */
  grantedAt: string | null;
}

/** A host failure with a plain-Vietnamese message for the person. */
export class SiteGrantError extends Error {
  readonly code: string;
  constructor(code: string, message: string) {
    super(message);
    this.name = "SiteGrantError";
    this.code = code;
  }
}

/** Host errors are `code:detail` strings; the person sees the message only. */
export function toSiteGrantError(raw: unknown, action: "list" | "revoke"): SiteGrantError {
  const text = typeof raw === "string" ? raw : raw instanceof Error ? raw.message : String(raw);
  const code = text.split(":", 1)[0] || "unknown";
  if (code === "not_authenticated") {
    return new SiteGrantError(code, "Anh chị cần đăng nhập lại để xem các trang đã cho phép.");
  }
  if (code === "status_404" && action === "revoke") {
    return new SiteGrantError(code, "Quyền này đã được thu hồi trước đó.");
  }
  if (code === "transport" || code === "insecure_transport") {
    return new SiteGrantError(code, "Không kết nối được tới hệ thống. Anh chị thử lại sau ít phút.");
  }
  return new SiteGrantError(
    code,
    action === "list"
      ? "Chưa tải được danh sách trang web. Anh chị thử lại sau."
      : "Chưa thu hồi được. Anh chị thử lại sau.",
  );
}

/** The person's live site read grants (oldest first, as the server sends them). */
export async function siteGrantsList(): Promise<SiteGrant[]> {
  try {
    return await invoke<SiteGrant[]>("site_grants_list");
  } catch (e: unknown) {
    throw toSiteGrantError(e, "list");
  }
}

/** Takes one grant back; Cowork asks again next time a job needs the site. */
export async function siteGrantRevoke(grantId: string): Promise<void> {
  try {
    await invoke<null>("site_grant_revoke", { grantId });
  } catch (e: unknown) {
    throw toSiteGrantError(e, "revoke");
  }
}

/** `https://www.facebook.com` → `www.facebook.com` (port kept when not default). */
export function siteHost(origin: string): string {
  try {
    return new URL(origin).host || origin;
  } catch {
    return origin;
  }
}

/** `2026-10-20T08:00:00Z` → `20/10/2026`; empty when unknown or unreadable. */
export function grantedDate(at: string | null): string {
  if (!at) return "";
  const date = new Date(at);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" }).format(date);
}

/**
 * Whether this window runs inside the desktop host (same test as
 * `ipc.ts::isDesktopHost`; repeated here so the "Máy này" section does not
 * reach through the `ipc` module for it).
 */
export function inDesktopHost(): boolean {
  return typeof window !== "undefined" && "isTauri" in window;
}
