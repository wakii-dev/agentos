/**
 * The "one session, two doors" half of the host door (`ipc.ts` re-exports it),
 * spec teach-recorded-workflow-e2e R-1 / R-6 / R-16 (D-13).
 *
 * The host holds the bearer, so every core call below is a host command; this
 * module only names them. The host is expected to send `X-AgentOS-Door: cowork`
 * on every `/teach/*` request (the BFF stamps `portal` for the other door) — the
 * webview cannot, it never builds a request.
 *
 * The host registers every command here (`src-tauri/src/ipc_teach_live.rs`,
 * `ipc_links.rs::teach_open_take`) and sends `X-AgentOS-Door: cowork` on each
 * `/teach/*` request. A host error still rejects the `invoke`, and the panels
 * show it — they never pretend.
 *
 * Streams (`teach_events_subscribe`, and the existing `runs_subscribe`) answer a
 * `StreamHandle` and relay the raw SSE text on `cowork://stream-chunk`, exactly
 * like `chat_send`; `liveStream.ts` reads them.
 */
import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";

import type { StreamHandle } from "./ipc";

/** Host → main window: a `rai-cowork://teach?id=…` link (`{session_id}` or `{error}`). */
export const TEACH_OPEN_EVENT = "cowork://teach-open";

/**
 * The command names this module calls. Each is also listed, literally, in
 * `IPC_COMMANDS` (`ipc.ts`): that list must equal the host's surface exactly
 * (`src-tauri/tests/ipc_surface.rs::the_webview_door_lists_exactly_what_the_host_registers`
 * parses it), and `ipcTeachLive.test.ts` keeps this list inside it.
 */
export const TEACH_LIVE_COMMANDS = [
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
] as const;

/** `GET /teach?mine=1&page=…` — "Phiên dạy của tôi" (TeachSessionPage). */
export async function teachSessionsMine(page = 1): Promise<unknown> {
  return await invoke<unknown>("teach_sessions_mine", { page });
}

/** `GET /teach/{id}` — what a door hydrates from (TeachSessionEnvelope). */
export async function teachSessionGet(sessionId: string): Promise<unknown> {
  return await invoke<unknown>("teach_session_get", { sessionId });
}

/** `GET /teach/{id}/events` with `Last-Event-ID` — raw SSE relayed as stream chunks. */
export async function teachEventsSubscribe(
  sessionId: string,
  lastEventId?: string,
): Promise<StreamHandle> {
  return await invoke<StreamHandle>("teach_events_subscribe", {
    sessionId,
    lastEventId: lastEventId ?? null,
  });
}

/** The `rai-cowork://teach?id=…` link that launched the app before the window listened. */
export async function teachOpenTake(): Promise<unknown> {
  return await invoke<unknown>("teach_open_take");
}

/** A `rai-cowork://teach?id=…` link pushed by the host while the app runs. */
export async function onTeachOpen(handler: (payload: unknown) => void): Promise<UnlistenFn> {
  return await listen<unknown>(TEACH_OPEN_EVENT, (event) => handler(event.payload));
}

/** `GET /devices/recordings/sessions/{id}` — which recording each machine step is bound to. */
export async function teachStepRecordings(sessionId: string): Promise<unknown> {
  return await invoke<unknown>("teach_step_recordings", { sessionId });
}

/** `GET /recordings/{id}/steps` — the recorded steps (RecordingStepsView), read-only here. */
export async function recordingStepsGet(recordingId: string): Promise<unknown> {
  return await invoke<unknown>("recording_steps_get", { recordingId });
}

/** `POST /devices/test-replays` — "Chạy thử" (DeviceTestReplayCreate → DeviceTestReplay). */
export async function testReplayStart(input: {
  teach_session_id: string;
  step_key: string;
  recording_id: string;
}): Promise<unknown> {
  return await invoke<unknown>("test_replay_start", { input });
}

/** `GET /devices/test-replays/{id}` — per-step results, preview, diff. */
export async function testReplayGet(testReplayId: string): Promise<unknown> {
  return await invoke<unknown>("test_replay_get", { testReplayId });
}

/** `GET /runs/{id}/activity` — what a live run is doing now: step, machine, what it waits for. */
export async function runActivityGet(runId: string): Promise<unknown> {
  return await invoke<unknown>("run_activity_get", { runId });
}

/** `GET /runs/{id}/summary` — the end-of-shift numbers behind a `run_result` event. */
export async function runSummaryGet(runId: string): Promise<unknown> {
  return await invoke<unknown>("run_summary_get", { runId });
}

/**
 * "Xoá hồ sơ" — delete the isolated Chrome profile (cookies, history, the
 * extension's state) the host made for one row, so its next sign-in starts
 * clean. The host refuses the person's own Chrome (`profile_default_not_deletable`)
 * and a profile whose Chrome window is still open (`profile_in_use`).
 */
export async function profileDelete(key: string): Promise<void> {
  await invoke<void>("profile_delete", { key });
}

/**
 * "Chạy thử" (tùy chọn) trên dữ liệu mẫu — `POST /teach/{id}/trial` Mode A
 * (`{mode:"sample"}`, host cố định). Không chạy cũng không sao: không chặn kích
 * hoạt (publish-gate mặc định OFF). Trả envelope `{ok,data}` cho `teachTrialModel`.
 */
export async function teachTrial(sessionId: string): Promise<unknown> {
  return await invoke<unknown>("teach_trial", { sessionId });
}

/**
 * Tải một file kết quả: host lấy URL presigned (`GET /artifacts/{id}/download-url`,
 * bearer live) rồi MỞ bằng trình duyệt hệ thống — URL không lọt vào page script.
 */
export async function artifactDownloadUrl(artifactId: number): Promise<void> {
  await invoke<void>("artifact_download_url", { artifactId });
}
