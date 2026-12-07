/**
 * The update half of the host door: the host's own `update_*` commands (listed
 * in `IPC_COMMANDS`, `ipc.ts`) and the stage event. The host asks the core which
 * App Center build is newest (spec cowork-appcenter-distribution R-7); the
 * webview can read that state and ask the host to open the download link — never
 * see or choose a link, a release id or an endpoint.
 */
import { invoke } from "@tauri-apps/api/core";
import { type UnlistenFn, listen } from "@tauri-apps/api/event";

/** Mirror of `cowork::app_update::UpdateStatus`. Carries no link and no release id. */
export type UpdateStatus = {
  /** `required` = App Center marked the build as forced (`is_force`). */
  readonly stage: "idle" | "checking" | "available" | "required" | "error";
  readonly current_version: string;
  readonly available_version: string | null;
  readonly notes: string | null;
  readonly detail: string | null;
  readonly checked: boolean;
};

/** Host → main window: update stage changed. */
export const UPDATE_EVENT = "cowork://update";

/** Read-only update state. */
export async function updateStatus(): Promise<UpdateStatus> {
  return await invoke<UpdateStatus>("update_status");
}

/**
 * "Cập nhật": the host fetches the download link of the release on offer,
 * re-checks it and opens it in the system browser / OS. Resolves with the
 * version opened; the person installs it themselves (nothing is installed
 * silently).
 */
export async function updateInstall(): Promise<string> {
  return await invoke<string>("update_install");
}

/** Update stage changes pushed by the host's check (on open, every 15 minutes). */
export async function onUpdateEvent(
  handler: (status: UpdateStatus) => void,
): Promise<UnlistenFn> {
  return await listen<UpdateStatus>(UPDATE_EVENT, (event) => handler(event.payload));
}
