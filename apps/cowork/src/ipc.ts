/**
 * The only module in the webview that talks to the host.
 *
 * Why a single door: the webview renders markdown from the knowledge base, the
 * notebook, A2A and MCP, so any `invoke` reachable from page scripts is part of
 * the attack surface (B-P0-5). Keeping every call here makes the surface
 * reviewable in one file — and keeps it obvious that there is no approval call.
 *
 * `window.__TAURI__` is not available (`withGlobalTauri = false` in
 * tauri.conf.json); the only way in is this bundled import.
 *
 * T-8 moves this contract into `services/ui-v2/src/lib/desktop.ts` so the same
 * UI tree serves web, desktop and mobile. Until then it lives here, with the
 * same rule: no approval function, ever.
 */
import { invoke } from "@tauri-apps/api/core";

/** Mirror of `cowork::ipc::DeviceStatus` (snake_case over the IPC boundary). */
export type DeviceStatus = {
  readonly linked: boolean;
  readonly policy_version: number | null;
  readonly local_runtime: boolean;
};

/** Commands this webview may call. Approval is not one of them, by design. */
export const IPC_COMMANDS = ["device_status"] as const;

export type IpcCommand = (typeof IPC_COMMANDS)[number];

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

/** `true` when running inside the host; `false` on the plain web build. */
export function isDesktopHost(): boolean {
  return typeof window !== "undefined" && "isTauri" in window;
}
