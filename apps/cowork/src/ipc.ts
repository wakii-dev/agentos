/**
 * The only module in the webview that talks to the host.
 *
 * Why a single door: the webview renders text from the knowledge base, the
 * notebook, A2A and MCP, so any `invoke` reachable from page scripts is part of
 * the attack surface (B-P0-5). Keeping every call here makes the surface
 * reviewable in one file — and keeps it obvious which commands the chat window
 * holds and which it does not.
 *
 * `window.__TAURI__` is not available (`withGlobalTauri = false` in
 * tauri.conf.json); the only way in is this bundled import.
 *
 * **The chat window cannot decide anything.** `approvals_decide_native` is
 * granted only to the host-owned `approval` window (capabilities/approval.json)
 * and the host re-checks the calling window's label, so it is exported here as
 * [`decisionFromHostWindow`] — reachable from the decision view only, and it
 * fails with `not_permitted` anywhere else. Nothing on the chat surface sends a
 * decision; the chat surface can only ask the host to OPEN that window
 * ([`approvalsReview`]).
 *
 * No token ever crosses this boundary: [`authStatus`] returns facts about the
 * session, never the bearer (asserted host-side by
 * `auth_status_payload_never_carries_a_token`).
 */
import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";

import type { DecisionStatus } from "./cards";

/** Mirror of `cowork::ipc::DeviceStatus` (snake_case over the IPC boundary). */
export type DeviceStatus = {
  readonly linked: boolean;
  readonly policy_version: number | null;
  readonly local_runtime: boolean;
};

/** Mirror of `cowork::keychain::AuthStatus` — session facts, never a token. */
export type AuthStatus = {
  readonly authenticated: boolean;
  readonly username: string | null;
  readonly expires_in_s: number | null;
  readonly flow: "pkce" | "none";
};

/**
 * Mirror of `cowork::AuthEvent` — a session change the webview did not ask for.
 *
 * `error` is set when the change was a LOSS (a refresh the realm refused), which
 * is what makes an expired session visible instead of the UI going quiet.
 */
export type AuthEvent = {
  readonly status: AuthStatus;
  readonly error: string | null;
};

/** Mirror of `cowork::updater::UpdateStatus`. Carries no URL and no signature. */
export type UpdateStatus = {
  readonly stage: "idle" | "checking" | "available" | "installing" | "ready" | "error";
  readonly current_version: string;
  readonly available_version: string | null;
  readonly notes: string | null;
  readonly detail: string | null;
  readonly checked: boolean;
};

/** Handle returned when a stream opens; correlates the events below. */
export type StreamHandle = { readonly stream_id: string };

/** One piece of stream text, in order. */
export type StreamChunk = { readonly stream_id: string; readonly text: string };

/** End of a stream; `error` is a `code:detail` string when it failed. */
export type StreamEnd = { readonly stream_id: string; readonly error: string | null };

/** Event names the host emits. */
export const STREAM_CHUNK_EVENT = "cowork://stream-chunk";
export const STREAM_END_EVENT = "cowork://stream-end";
/** Host → decision window: the row fetched by the host, for display. */
export const REVIEW_EVENT = "cowork://review";
/** Host → main window: a session renewed or lost in the background. */
export const AUTH_EVENT = "cowork://auth";
/** Host → main window: update stage changed. */
export const UPDATE_EVENT = "cowork://update";

/**
 * Commands this webview bundle may call.
 *
 * `approvals_decide_native` is in the list because the decision VIEW is part of
 * this bundle, but it is unreachable from the chat window: the capability is not
 * granted there and the host checks the window label.
 *
 * The three `update_*` commands are the host's own, not the updater plugin's:
 * the webview can ask for the state, ask to install the release the host already
 * found, and ask to restart — it cannot choose an endpoint, a version or a
 * package, and the host verifies the signature before anything is replaced.
 */
export const IPC_COMMANDS = [
  "device_status",
  "auth_login",
  "auth_status",
  "auth_sign_out",
  "chat_send",
  "runs_subscribe",
  "approvals_list",
  "approvals_review",
  "approvals_decide_native",
  "update_status",
  "update_install",
  "update_relaunch",
] as const;

export type IpcCommand = (typeof IPC_COMMANDS)[number];

/** `true` when running inside the host; `false` on the plain web build. */
export function isDesktopHost(): boolean {
  return typeof window !== "undefined" && "isTauri" in window;
}

/**
 * Read-only device link state.
 *
 * Rejects while the host is a skeleton (`not_implemented:T-8`) instead of
 * resolving to a fabricated "not linked" — the UI must be able to tell "no
 * device" apart from "not built yet".
 */
export async function deviceStatus(): Promise<DeviceStatus> {
  return await invoke<DeviceStatus>("device_status");
}

/** Starts the PKCE flow in the system browser. */
export async function authLogin(): Promise<AuthStatus> {
  return await invoke<AuthStatus>("auth_login");
}

export async function authStatus(): Promise<AuthStatus> {
  return await invoke<AuthStatus>("auth_status");
}

export async function authSignOut(): Promise<AuthStatus> {
  return await invoke<AuthStatus>("auth_sign_out");
}

/** Sends one chat turn; frames arrive as [`STREAM_CHUNK_EVENT`] events. */
export async function chatSend(
  body: unknown,
  idempotencyKey?: string,
): Promise<StreamHandle> {
  return await invoke<StreamHandle>("chat_send", {
    body,
    idempotencyKey: idempotencyKey ?? null,
  });
}

/** Re-attaches to a run's event stream, optionally resuming. */
export async function runsSubscribe(
  runId: string,
  lastEventId?: string,
): Promise<StreamHandle> {
  return await invoke<StreamHandle>("runs_subscribe", {
    runId,
    lastEventId: lastEventId ?? null,
  });
}

/** Read-only list of rows awaiting a decision. */
export async function approvalsList(status?: string): Promise<unknown> {
  return await invoke<unknown>("approvals_list", { status: status ?? null });
}

/**
 * Asks the host to open its own decision window for one row.
 *
 * Only an id travels: the host fetches the row itself, so this window cannot
 * choose what the person deciding will read.
 */
export async function approvalsReview(approvalId: string): Promise<void> {
  await invoke<null>("approvals_review", { approvalId });
}

/**
 * Sends the decision. Callable **only** from the host-owned decision window —
 * the chat window has no capability for it and the host rejects the call with
 * `not_permitted:window:main`.
 */
export async function decisionFromHostWindow(
  approvalId: string,
  status: DecisionStatus,
  comment?: string,
): Promise<unknown> {
  return await invoke<unknown>("approvals_decide_native", {
    approvalId,
    status,
    comment: comment ?? null,
  });
}

/** Subscribes to stream text. Returns the unlisten function. */
export async function onStreamChunk(
  handler: (chunk: StreamChunk) => void,
): Promise<UnlistenFn> {
  return await listen<StreamChunk>(STREAM_CHUNK_EVENT, (event) => handler(event.payload));
}

/** Subscribes to stream completion. */
export async function onStreamEnd(
  handler: (end: StreamEnd) => void,
): Promise<UnlistenFn> {
  return await listen<StreamEnd>(STREAM_END_EVENT, (event) => handler(event.payload));
}

/** Decision window: the host-fetched row to display. */
export async function onReviewPayload(
  handler: (row: unknown) => void,
): Promise<UnlistenFn> {
  return await listen<unknown>(REVIEW_EVENT, (event) => handler(event.payload));
}

/** Background session changes: a silent renewal, or a session that ended. */
export async function onAuthEvent(
  handler: (event: AuthEvent) => void,
): Promise<UnlistenFn> {
  return await listen<AuthEvent>(AUTH_EVENT, (event) => handler(event.payload));
}

/** Read-only update state. */
export async function updateStatus(): Promise<UpdateStatus> {
  return await invoke<UpdateStatus>("update_status");
}

/**
 * Downloads and installs the release the host already found.
 *
 * Resolves with the installed version. Does NOT restart — that is
 * [`updateRelaunch`], so an update never interrupts work in progress.
 */
export async function updateInstall(): Promise<string> {
  return await invoke<string>("update_install");
}

/** Restarts into the version just installed. */
export async function updateRelaunch(): Promise<void> {
  await invoke<null>("update_relaunch");
}

/** Update stage changes pushed by the host's 15-minute check. */
export async function onUpdateEvent(
  handler: (status: UpdateStatus) => void,
): Promise<UnlistenFn> {
  return await listen<UpdateStatus>(UPDATE_EVENT, (event) => handler(event.payload));
}
