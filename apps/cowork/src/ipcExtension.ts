/**
 * "Cài tiện ích" — the extension-setup half of the host door (spec
 * cowork-extension-assist R-2): the webview asks, the host decides the folder
 * (`~/RAI/Extension`), the browser and the page. The command name is listed in
 * `IPC_COMMANDS` (`ipc.ts`).
 */
import { invoke } from "@tauri-apps/api/core";

/**
 * Mirror of `cowork::extension_setup::ExtensionSetup` — what "Cài tiện ích"
 * did (spec cowork-extension-assist R-2).
 */
export type ExtensionSetup = {
  /** The folder to choose in "Load unpacked". */
  readonly path: string;
  /** `chrome` / `edge`: whose extensions page was opened. */
  readonly browser: string | null;
  /** Why no page could be opened (stable code); the folder is ready anyway. */
  readonly open_error: string | null;
  readonly extension_id: string | null;
};

/** "Cài tiện ích": the host lays the extension out and opens the extensions page. */
export async function extensionSetup(): Promise<ExtensionSetup> {
  return await invoke<ExtensionSetup>("extension_setup");
}
