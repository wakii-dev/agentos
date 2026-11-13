/**
 * The updater half of the host door: the host's own `update_*` commands (listed
 * in `IPC_COMMANDS`, `ipc.ts`) and the stage event. The webview can ask for the
 * state, ask to install the release the host already found, and ask to restart —
 * never an endpoint, a version or a package.
 */
import { invoke } from "@tauri-apps/api/core";
import { type UnlistenFn, listen } from "@tauri-apps/api/event";

/** Mirror of `cowork::updater::UpdateStatus`. Carries no URL and no signature. */
export type UpdateStatus = {
  readonly stage: "idle" | "checking" | "available" | "installing" | "ready" | "error";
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
