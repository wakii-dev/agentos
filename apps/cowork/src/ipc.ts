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
 * `auth_status_payload_never_carries_a_token`). The sign-in half lives in
 * `ipcAuth.ts` and is re-exported here, so this stays the one import.
 */
import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";

import type { DecisionStatus } from "./cards";
import type { TeachScheduleSpec } from "./ui/scheduleSpec";

export * from "./ipcAuth";
export * from "./ipcWriteConfirm";
export * from "./ipcTeachLive";
export * from "./ipcChatAttach";

/**
 * Mirror of `cowork::runtime::DeviceStatus` (snake_case over the IPC
 * boundary) — what this machine is, never a credential.
 *
 * `status` is the SERVER's view (`pending` / `active` / `revoked` / `expired`)
 * while `online` is this channel's: a device can be `active` and offline
 * (the app was closed), which is exactly the "chờ khi tôi mở máy" case.
 */
export type DeviceStatus = {
  readonly linked: boolean;
  readonly device_id: string | null;
  readonly status: string | null;
  readonly policy_version: number | null;
  readonly online: boolean;
  readonly extension: boolean;
  readonly jobs_in_flight: number;
  readonly local_runtime: boolean;
  readonly last_error: string | null;
};

/**
 * Mirror of the `cowork://notice` payload — a shift that stopped and needs a
 * person. `job_id` is what "Tôi đã đăng nhập" resumes.
 */
export type DeviceNotice = {
  readonly text: string;
  readonly job_id: string;
  readonly reason: string | null;
};

/** One file the person offered, addressed by token — never by path. */
export type OfferedFile = {
  readonly token: string;
  readonly name: string;
  readonly bytes: number;
};

/** Mirror of `cowork::teach::TeachSession`. */
export type TeachSession = {
  readonly session_id: string;
  readonly name: string;
  readonly analyze_status: string;
};

/** Mirror of `cowork::teach::TeachAttachment`. */
export type TeachAttachment = {
  readonly name: string;
  readonly bytes: number;
  readonly durable: boolean;
};

/** Mirror of `cowork::teach::TeachWorker` — the owner picker's rows. */
export type TeachWorker = {
  readonly worker_id: string;
  readonly display_name: string;
  readonly job_role: string;
  readonly status: string;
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
/** Host → main window: update stage changed. */
export const UPDATE_EVENT = "cowork://update";
/** Host → main window: this machine's link/channel state changed. */
export const DEVICE_EVENT = "cowork://device";
/** Host → main window: a shift is waiting for a person ("cần đăng nhập …"). */
export const NOTICE_EVENT = "cowork://notice";
/** Host → main window: a `rai-cowork://record` request (`ipc_links.rs`). */
export const RECORD_REQUEST_EVENT = "cowork://record-request";
/** Host → main window: one more step recorded (name must match the Rust emit). */
export const RECORD_PROGRESS_EVENT = "record_progress";
export type RecordProgress = { readonly steps: number; readonly last_action: string };

/**
 * Commands this webview bundle may call.
 *
 * `approvals_decide_native` and `write_confirm_decide_native` are in the list
 * because the decision VIEW is part of this bundle, but they are unreachable from
 * the chat window: the capability is not granted there and the host checks the
 * window label.
 *
 * The three `update_*` commands are the host's own, not the updater plugin's:
 * the webview can ask for the state, ask to install the release the host already
 * found, and ask to restart — it cannot choose an endpoint, a version or a
 * package, and the host verifies the signature before anything is replaced.
 */
export const IPC_COMMANDS = [
  "device_status",
  "device_link",
  "device_unlink",
  "device_jobs_waiting",
  "device_job_retry",
  "record_start",
  "record_stop",
  "record_save",
  "record_request_take",
  "portal_open",
  "teach_pick_files",
  "teach_start",
  "teach_attach",
  "teach_attach_sample",
  "chat_attach",
  "teach_delete_sample",
  "teach_send",
  "teach_undo",
  "teach_workers",
  "teach_activate",
  "teach_propose",
  "teach_trial",
  "artifact_download_url",
  "run_pick_upload",
  "teach_sessions_mine",
  "teach_session_get",
  "teach_events_subscribe",
  "teach_open_take",
  "teach_step_recordings",
  "recording_steps_get",
  "test_replay_start",
  "test_replay_get",
  "run_summary_get",
  "profile_delete",
  "cowork_conversations_list",
  "cowork_conversation_get",
  "cowork_conversation_rename",
  "cowork_conversation_hide",
  "cowork_my_work_list",
  "auth_providers",
  "auth_login",
  "auth_status",
  "auth_sign_out",
  "chat_send",
  "runs_subscribe",
  "approvals_list",
  "approvals_review",
  "approvals_decide_native",
  "write_confirms_list",
  "write_confirm_review",
  "write_confirm_decide_native",
  "site_grant_review",
  "site_grant_decide_native",
  "site_grants_list",
  "site_grant_revoke",
  "update_status",
  "update_install",
  "update_relaunch",
] as const;

export type IpcCommand = (typeof IPC_COMMANDS)[number];

/** `true` when running inside the host; `false` on the plain web build. */
export function isDesktopHost(): boolean {
  return typeof window !== "undefined" && "isTauri" in window;
}

/** Read-only device link state (see [`DeviceStatus`]). */
export async function deviceStatus(): Promise<DeviceStatus> {
  return await invoke<DeviceStatus>("device_status");
}

/**
 * "Liên kết máy này" — enrol this machine for the signed-in person.
 *
 * `pairingCode` is set only when the flow started from a portal deep link;
 * left out, the host mints its own invitation, so one button is enough.
 */
export async function deviceLink(
  displayName?: string,
  pairingCode?: string,
): Promise<DeviceStatus> {
  return await invoke<DeviceStatus>("device_link", {
    displayName: displayName ?? null,
    pairingCode: pairingCode ?? null,
  });
}

/** "Huỷ liên kết": revokes this machine on the server, closes its channel, then forgets it locally. */
export async function deviceUnlink(): Promise<DeviceStatus> {
  return await invoke<DeviceStatus>("device_unlink");
}

/** Shifts that stopped and need this person (`GET /devices/jobs/waiting`). */
export async function deviceJobsWaiting(): Promise<unknown> {
  return await invoke<unknown>("device_jobs_waiting");
}

/** "Tôi đã đăng nhập" — put one waiting job back in the outbox. */
export async function deviceJobRetry(jobId: string): Promise<unknown> {
  return await invoke<unknown>("device_job_retry", { jobId });
}

/**
 * Starts recording in a NEW Chrome tab (host opens Chrome, waits ≤ 15 s for the
 * extension). `startUrl` filled ⇒ the tab opens it; omitted ⇒ blank tab. Resolves
 * on `{status:"started", recording, tab_id, url}`, else rejects `record_failed:*`.
 */
export async function recordStart(startUrl?: string): Promise<unknown> {
  const trimmed = startUrl?.trim();
  return await invoke<unknown>("record_start", { startUrl: trimmed ? trimmed : null });
}

/** Stops recording and returns the steps (or a `login_required` notice). */
export async function recordStop(): Promise<unknown> {
  return await invoke<unknown>("record_stop");
}

/**
 * Saves recorded steps as a skill recording. No `recordingId` ⇒ `POST
 * /devices/recordings`; with one (and `skillId`) ⇒ save into that recording.
 * The owner — the **server** enforces exactly one — is a published `skillId`,
 * a teach step (`teachStep`, R-4) or the free recording's provisional
 * `sourceKey` + `teamSessionId`.
 */
export async function recordSave(args: {
  steps: unknown;
  skillId?: string;
  recordingId?: string;
  sourceKey?: string;
  teamSessionId?: string;
  teachStep?: { teachSessionId: string; stepKey: string };
  name?: string;
  /** TD-0674: the extension's classification; absent ⇒ the server treats it as write. */
  effect?: "read" | "write";
}): Promise<unknown> {
  return await invoke<unknown>("record_save", {
    steps: args.steps,
    skillId: args.skillId,
    recordingId: args.recordingId,
    sourceKey: args.sourceKey,
    teamSessionId: args.teamSessionId,
    teachStep: args.teachStep ?? null,
    name: args.name,
    effect: args.effect,
  });
}

/** The recording request a `rai-cowork://record` link left before the window listened. */
export async function recordRequestTake(): Promise<unknown> {
  return await invoke<unknown>("record_request_take");
}

/** A recording request (or a refused link) pushed by the host. */
export async function onRecordRequest(handler: (payload: unknown) => void): Promise<UnlistenFn> {
  return await listen<unknown>(RECORD_REQUEST_EVENT, (event) => handler(event.payload));
}

/** Opens a Portal PATH in the browser; the host joins it to the core origin. */
export async function portalOpen(path: string): Promise<void> {
  await invoke<null>("portal_open", { path });
}

/** Opens the host's file picker; returns tokens, never paths. `kind` chooses the filter. */
export async function teachPickFiles(kind?: "document" | "table"): Promise<OfferedFile[]> {
  return await invoke<OfferedFile[]>("teach_pick_files", { kind: kind ?? null });
}

/** A run-form upload the host stored: the MinIO object key the form value carries + its name. */
export interface RunUpload {
  readonly key: string;
  readonly filename: string;
  readonly bytes: number;
}

/**
 * Picks ONE file for a run-form upload input and stores it (spec
 * cowork-run-form-file-upload). The host opens the picker and uploads to MinIO;
 * the webview learns a name and the returned object key, never a path.
 */
export async function runPickUpload(): Promise<RunUpload> {
  return await invoke<RunUpload>("run_pick_upload");
}

/** Creates a teaching session from a requirement, optionally with a sample file. */
export async function teachStart(name: string, description: string, fileTokens: string[]): Promise<TeachSession> {
  return await invoke<TeachSession>("teach_start", { name, description, fileTokens });
}

/** Uploads more sample files into a session. */
export async function teachAttach(
  sessionId: string,
  fileTokens: string[],
  contentKind?: string,
): Promise<TeachAttachment[]> {
  return await invoke<TeachAttachment[]>("teach_attach", {
    sessionId,
    fileTokens,
    contentKind: contentKind ?? null,
  });
}

/** A fixed sample slot: `input` = dữ liệu đầu vào mẫu, `output` = đầu ra mẫu. */
export type TeachSampleSlot = "input" | "output";

/** Uploads ONE sample file into a fixed slot via the sample-columns route. */
export async function teachAttachSample(sessionId: string, slot: TeachSampleSlot, fileToken: string): Promise<unknown> {
  return await invoke<unknown>("teach_attach_sample", { sessionId, slot, fileToken });
}

/** Removes one sample file (or a whole slot) from a session. Idempotent server-side. */
export async function teachDeleteSample(sessionId: string, slotId: string, filename?: string): Promise<unknown> {
  return await invoke<unknown>("teach_delete_sample", {
    sessionId,
    slotId,
    filename: filename ?? null,
  });
}

/** One teaching turn; frames arrive as [`STREAM_CHUNK_EVENT`] events. */
export async function teachSend(sessionId: string, message: string): Promise<StreamHandle> {
  return await invoke<StreamHandle>("teach_send", { sessionId, message });
}

/** Takes back one turn, restoring the draft before it. */
export async function teachUndo(sessionId: string, turnId: string): Promise<unknown> {
  return await invoke<unknown>("teach_undo", { sessionId, turnId });
}

/** The digital workers this person may hand a workflow to. */
export async function teachWorkers(): Promise<TeachWorker[]> {
  return await invoke<TeachWorker[]>("teach_workers");
}

/** Builds the team for an analyzed session (POST /teach/{id}/propose). Idempotent. */
export async function teachPropose(sessionId: string): Promise<unknown> {
  return await invoke<unknown>("teach_propose", { sessionId });
}

/** Publishes what was taught; `workerId` is required (ADR-0058). One `input` payload. */
export async function teachActivate(input: {
  sessionId: string;
  workerId: string;
  workflowName: string;
  schedule: string;
  scheduleMode?: "auto" | "manual";
  scheduleSpec?: TeachScheduleSpec;
  departmentScope?: string[];
  notifyOn?: string[];
  supervisor?: string;
}): Promise<unknown> {
  return await invoke<unknown>("teach_activate", { input });
}

/** This machine's link/channel state, pushed by the host's channel loop. */
export async function onDeviceEvent(
  handler: (status: DeviceStatus) => void,
): Promise<UnlistenFn> {
  return await listen<DeviceStatus>(DEVICE_EVENT, (event) => handler(event.payload));
}

/** "Cần đăng nhập …" — a shift waiting for a person. */
export async function onDeviceNotice(handler: (notice: DeviceNotice) => void): Promise<UnlistenFn> {
  return await listen<DeviceNotice>(NOTICE_EVENT, (event) => handler(event.payload));
}

/** Steps recorded so far, pushed by the host on every `record.event`. */
export async function onRecordProgress(handler: (p: RecordProgress) => void): Promise<UnlistenFn> {
  return await listen<RecordProgress>(RECORD_PROGRESS_EVENT, (event) => handler(event.payload));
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
