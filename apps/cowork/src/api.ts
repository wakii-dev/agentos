/**
 * The wire: `POST /chat` requests (plan §2.1) and the AI-SDK UI message stream
 * that comes back (plan §2.2).
 *
 * **One parser, two transports.** The host holds the bearer, so on the desktop
 * it opens the stream and relays raw text to us; in the plain-web bundle (the
 * Playwright lane, plan AD-3) this module reads the stream itself. Both end up
 * in [`parseFrames`], so there is exactly one place that knows the frame
 * grammar — a second copy in the Rust host is the pair that would drift.
 *
 * The transports differ in one visible way, and it is a security property rather
 * than an implementation detail: on the desktop a decision is taken in a
 * host-owned window ([`Transport.decisionMode`] = `native_window`, B-P0-5), so
 * `decide()` is not available at all; in the browser bundle there is no such
 * window and the decision is an ordinary authenticated request.
 *
 * No token is ever persisted. The web transport keeps the bearer in a module
 * variable that dies with the page; nothing here writes to browser storage.
 */
import { ApiError, problemError } from "./apiError";
import { type DecisionStatus, isPortalPath } from "./cards";
import {
  type ConversationsTransport,
  desktopConversations,
  webConversations,
} from "./conversationsTransport";
import type { FormValues } from "./form";
import {
  approvalsList,
  approvalsReview,
  chatSend,
  isDesktopHost,
  onStreamChunk,
  onStreamEnd,
  portalOpen,
  runsSubscribe,
  type StreamChunk,
  type StreamEnd,
  type StreamHandle,
} from "./ipc";
import { desktopWriteConfirm, webWriteConfirm } from "./writeConfirmTransport";

/** Surface name this client always sends; the host asserts it too. */
export const SURFACE = "cowork";

/** Path prefix of the core through the dev/preview proxy (see vite.config.ts). */
export const WEB_BASE = "/api";

/** The AI-SDK stream terminator. */
export const DONE_PAYLOAD = "[DONE]";

/** Frame type that carries a `chat_card`. */
export const CARD_FRAME_TYPE = "data-chat_card";

/** One parsed frame. `type` is open-ended: `data-<name>` parts are extensible. */
export interface UiFrame {
  readonly type: string;
  readonly [key: string]: unknown;
}

/** What one `POST /chat` turn may carry (plan §2.1 discriminated union). */
export type ChatMessage =
  | { readonly kind: "text"; readonly text: string }
  | { readonly kind: "chip"; readonly of_turn: string; readonly chip_id: string }
  | {
      readonly kind: "form";
      readonly of_turn: string;
      readonly form_id: string;
      readonly values: FormValues;
    }
  | {
      readonly kind: "confirm";
      readonly of_turn: string;
      readonly plan_hash: string;
      readonly decision: "approve" | "cancel";
    }
  | {
      /** H8: a spreadsheet the host already uploaded into this conversation. */
      readonly kind: "attachment";
      readonly attachment_id: string;
      readonly text?: string;
    };

export interface ChatRequest {
  readonly surface: typeof SURFACE;
  readonly conversation_id: string;
  readonly turn_id: string | null;
  readonly message: ChatMessage;
}

/** Builds the request body. `turn_id` is left to the server (plan §2.1). */
export function chatRequest(conversationId: string, message: ChatMessage): ChatRequest {
  return {
    surface: SURFACE,
    conversation_id: conversationId,
    turn_id: null,
    message,
  };
}

/** Client-generated conversation id: `conv_` + 12 hex, well inside 64 ASCII. */
export function newConversationId(): string {
  const raw = new Uint8Array(6);
  crypto.getRandomValues(raw);
  const hex = Array.from(raw, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `conv_${hex}`;
}

/**
 * Idempotency key for a confirm turn.
 *
 * Derived from the conversation and the plan hash rather than random, so a
 * double click — or a retry after a dropped response — reuses the same key and
 * the server consumes the confirmation once (plan §2.5).
 */
export function idempotencyKey(conversationId: string, planHash: string): string {
  return `${conversationId}.${planHash}`.replace(/[^A-Za-z0-9._:-]/g, "-").slice(0, 128);
}

/** `text-delta` text, or `null` when the frame is something else. */
export function textDeltaOf(frame: UiFrame): string | null {
  if (frame.type !== "text-delta") return null;
  return typeof frame.delta === "string" ? frame.delta : null;
}

/** The `chat_card` payload of a card frame, or `null`. */
export function cardOf(frame: UiFrame): unknown | null {
  if (frame.type !== CARD_FRAME_TYPE) return null;
  const data = frame.data;
  return data === undefined ? null : data;
}

/** The message of an `error` frame, or `null`. */
export function errorOf(frame: UiFrame): string | null {
  if (frame.type !== "error") return null;
  return typeof frame.errorText === "string" ? frame.errorText : "unknown";
}

/** Result of parsing whatever bytes have arrived so far. */
export interface ParsedFrames {
  readonly frames: UiFrame[];
  /** Bytes after the last complete frame; feed them back in next time. */
  readonly rest: string;
  /** `true` once the `[DONE]` terminator was seen. */
  readonly done: boolean;
}

/** Index and length of the next frame boundary (`\n\n` or `\r\n\r\n`). */
function nextBoundary(buffer: string): { at: number; len: number } | null {
  const lf = buffer.indexOf("\n\n");
  const crlf = buffer.indexOf("\r\n\r\n");
  if (lf === -1 && crlf === -1) return null;
  if (crlf !== -1 && (lf === -1 || crlf < lf)) return { at: crlf, len: 4 };
  return { at: lf, len: 2 };
}

/**
 * Parses one SSE block into a frame.
 *
 * Returns `"done"` for the terminator and `null` for a block that carries no
 * data (a comment or keep-alive). Multiple `data:` lines are joined with `\n`
 * per the SSE spec; `id:` is the sequence number and is not needed here.
 */
function parseBlock(block: string): UiFrame | "done" | null {
  const dataLines: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (!line || line.startsWith(":")) continue;
    const separator = line.indexOf(":");
    const field = separator === -1 ? line : line.slice(0, separator);
    let value = separator === -1 ? "" : line.slice(separator + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "data") dataLines.push(value);
  }
  if (dataLines.length === 0) return null;
  const payload = dataLines.join("\n");
  if (payload === DONE_PAYLOAD) return "done";
  try {
    const parsed: unknown = JSON.parse(payload);
    if (typeof parsed === "object" && parsed !== null && !Array.isArray(parsed)) {
      const frame = parsed as Record<string, unknown>;
      if (typeof frame.type === "string") return frame as UiFrame;
    }
  } catch {
    // Not JSON, or not a frame object. Dropping it is right — but say so, so a
    // malformed producer is visible instead of silently losing a turn.
    console.warn("cowork: bỏ qua frame không đọc được");
    return null;
  }
  console.warn("cowork: bỏ qua frame thiếu `type`");
  return null;
}

/** Splits a buffer into complete frames, keeping the incomplete tail. */
export function parseFrames(buffer: string): ParsedFrames {
  const frames: UiFrame[] = [];
  let rest = buffer;
  let done = false;
  for (let edge = nextBoundary(rest); edge; edge = nextBoundary(rest)) {
    const block = rest.slice(0, edge.at);
    rest = rest.slice(edge.at + edge.len);
    const frame = parseBlock(block);
    if (frame === "done") {
      done = true;
      break;
    }
    if (frame) frames.push(frame);
  }
  return { frames, rest, done };
}

/** Callback for each frame of a turn. */
export type FrameHandler = (frame: UiFrame) => void;

/** How the client reaches the core (stored conversations: `conversationsTransport.ts`). */
export interface Transport extends ConversationsTransport {
  /** `native_window` ⇒ `decide` is unavailable here, by design (B-P0-5). */
  readonly decisionMode: "native_window" | "direct";
  chat(body: ChatRequest, key: string | undefined, onFrame: FrameHandler): Promise<void>;
  runEvents(runId: string, lastEventId: string | undefined, onFrame: FrameHandler): Promise<void>;
  approvals(status?: string): Promise<unknown>;
  /** Opens the decision surface for one row. */
  review(approvalId: string): Promise<void>;
  /** Sends a decision. Rejects on the desktop transport. */
  decide(approvalId: string, status: DecisionStatus, comment?: string): Promise<unknown>;
  /** Opens a Portal page (a `link` chat option) in the browser. */
  openPortal(path: string): Promise<void>;
  /** Device write confirmations of the signed-in person (`{items}` body, R-13). */
  writeConfirmations(status?: string): Promise<unknown>;
  /** Opens the host's decision window for one write confirmation (web: no-op). */
  reviewWriteConfirmation(confirmationId: string): Promise<void>;
  /** Answers a write confirmation. Rejects on the desktop transport, like `decide`. */
  decideWriteConfirmation(
    confirmationId: string,
    decision: "confirm" | "cancel",
    standing: boolean,
  ): Promise<unknown>;
}

export { ApiError } from "./apiError";

/** Bearer for the web transport. In memory only; never persisted. */
let webBearer: string | null = null;

/** `POST /auth/login` — the dev/E2E login path (plan AD-3). */
export async function devLogin(username: string, password: string): Promise<string> {
  const response = await fetch(`${WEB_BASE}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!response.ok) {
    throw new ApiError(response.status, "Đăng nhập không thành công.");
  }
  const payload: unknown = await response.json();
  const token =
    typeof payload === "object" && payload !== null
      ? (payload as Record<string, unknown>).access_token
      : null;
  if (typeof token !== "string" || token.length === 0) {
    throw new ApiError(500, "Phản hồi đăng nhập thiếu access_token.");
  }
  webBearer = token;
  return token;
}

/** Who is signed in on the web transport, as far as this page knows. */
export function webAuthenticated(): boolean {
  return webBearer !== null;
}

/** Forgets the web bearer (the desktop host holds its own, see `authSignOut`). */
export function webSignOut(): void {
  webBearer = null;
}

function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
  if (!webBearer) throw new ApiError(401, "Chưa đăng nhập.");
  return { Authorization: `Bearer ${webBearer}`, ...extra };
}

async function readStream(response: Response, onFrame: FrameHandler): Promise<void> {
  if (!response.body) throw new ApiError(500, "Phản hồi không có luồng dữ liệu.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      // `stream: true` is what makes a multi-byte character split across two
      // network chunks decode correctly.
      buffer += decoder.decode(value, { stream: true });
      const parsed = parseFrames(buffer);
      buffer = parsed.rest;
      for (const frame of parsed.frames) onFrame(frame);
      if (parsed.done) return;
    }
    const tail = parseFrames(buffer + decoder.decode());
    for (const frame of tail.frames) onFrame(frame);
  } finally {
    await reader.cancel().catch(() => undefined);
  }
}

/**
 * Runs one host-relayed stream to completion.
 *
 * Listeners are attached BEFORE the stream is started, and chunks that arrive
 * before the handle comes back are queued — otherwise the first frames of a
 * fast turn would be lost in the gap between `invoke` and its resolution.
 */
async function relayStream(
  begin: () => Promise<StreamHandle>,
  onFrame: FrameHandler,
): Promise<void> {
  const state: { id: string | null; buffer: string; end: StreamEnd | null } = {
    id: null,
    buffer: "",
    end: null,
  };
  const queued: StreamChunk[] = [];
  let resolve!: () => void;
  let reject!: (reason: unknown) => void;
  const finished = new Promise<void>((res, rej) => {
    resolve = res;
    reject = rej;
  });

  const handleChunk = (chunk: StreamChunk): void => {
    if (state.id === null) {
      queued.push(chunk);
      return;
    }
    if (chunk.stream_id !== state.id) return;
    state.buffer += chunk.text;
    const parsed = parseFrames(state.buffer);
    state.buffer = parsed.rest;
    for (const frame of parsed.frames) onFrame(frame);
  };

  const handleEnd = (end: StreamEnd): void => {
    if (state.id === null) {
      state.end = end;
      return;
    }
    if (end.stream_id !== state.id) return;
    if (end.error) reject(new ApiError(0, end.error));
    else resolve();
  };

  const unlistenChunk = await onStreamChunk(handleChunk);
  const unlistenEnd = await onStreamEnd(handleEnd);
  try {
    const handle = await begin();
    state.id = handle.stream_id;
    for (const chunk of queued.splice(0)) handleChunk(chunk);
    const pendingEnd = state.end;
    state.end = null;
    if (pendingEnd) handleEnd(pendingEnd);
    await finished;
  } finally {
    unlistenChunk();
    unlistenEnd();
  }
}

/**
 * Desktop transport: the host makes every call, so no bearer exists here.
 *
 * `decide` rejects on purpose. The decision is taken in a host-owned window
 * (B-P0-5); offering it here would be the exact capability this architecture
 * removes, and failing loudly is better than a button that silently does
 * nothing.
 */
export function desktopTransport(): Transport {
  return {
    decisionMode: "native_window",

    async chat(body, key, onFrame) {
      await relayStream(() => chatSend(body, key), onFrame);
    },

    async runEvents(runId, lastEventId, onFrame) {
      await relayStream(() => runsSubscribe(runId, lastEventId), onFrame);
    },

    async approvals(status) {
      return await approvalsList(status);
    },

    async review(approvalId) {
      await approvalsReview(approvalId);
    },

    decide() {
      return Promise.reject(
        new ApiError(403, "Quyết định duyệt chỉ thực hiện trong cửa sổ duyệt của ứng dụng."),
      );
    },

    async openPortal(path) {
      // The webview holds no opener permission: the host validates the path
      // and opens it on the core's own origin.
      await portalOpen(path);
    },

    ...desktopWriteConfirm(),
    ...desktopConversations(),
  };
}

/** Picks the transport for the environment this bundle is running in. */
export function activeTransport(): Transport {
  return isDesktopHost() ? desktopTransport() : webTransport();
}

/**
 * Browser transport: the plain-web bundle and the Playwright lane.
 *
 * Holds the bearer in [`webBearer`] — a module variable that dies with the page.
 * There is no host window here, so `review` is a no-op and the inbox decides in
 * place.
 */
export function webTransport(): Transport {
  return {
    decisionMode: "direct",

    async chat(body, key, onFrame) {
      const headers = authHeaders({
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      });
      if (key) headers["Idempotency-Key"] = key;
      const response = await fetch(`${WEB_BASE}/chat`, {
        method: "POST",
        headers,
        body: JSON.stringify(body),
      });
      if (!response.ok) {
        // A refusal names its own fix (e.g. "sign in with the company SSO") — show it.
        throw await problemError(response, `Lượt chat bị từ chối (${response.status}).`);
      }
      await readStream(response, onFrame);
    },

    async runEvents(runId, lastEventId, onFrame) {
      const headers = authHeaders({ Accept: "text/event-stream" });
      if (lastEventId) headers["Last-Event-ID"] = lastEventId;
      const response = await fetch(`${WEB_BASE}/runs/${encodeURIComponent(runId)}/events`, {
        headers,
      });
      if (!response.ok) {
        throw new ApiError(response.status, `Không theo dõi được ca làm (${response.status}).`);
      }
      await readStream(response, onFrame);
    },

    async approvals(status) {
      const query = status ? `?status=${encodeURIComponent(status)}` : "";
      const response = await fetch(`${WEB_BASE}/approvals${query}`, {
        headers: authHeaders(),
      });
      if (!response.ok) {
        throw new ApiError(response.status, `Không đọc được danh sách duyệt (${response.status}).`);
      }
      return (await response.json()) as unknown;
    },

    async review() {
      // There is no host window in the browser; the inbox decides in place.
    },

    async decide(approvalId, status, comment) {
      const response = await fetch(
        `${WEB_BASE}/approvals/${encodeURIComponent(approvalId)}/decide`,
        {
          method: "POST",
          headers: authHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({ status, comment: comment ?? null }),
        },
      );
      if (!response.ok) {
        throw new ApiError(response.status, `Không ghi được quyết định (${response.status}).`);
      }
      return (await response.json()) as unknown;
    },

    async openPortal(path) {
      // Same origin as this bundle (the ingress serves the Portal too).
      if (!isPortalPath(path)) throw new ApiError(0, "Liên kết không hợp lệ.");
      window.open(path, "_blank", "noopener,noreferrer");
    },

    ...webWriteConfirm(WEB_BASE, authHeaders),
    ...webConversations(WEB_BASE, authHeaders),
  };
}
