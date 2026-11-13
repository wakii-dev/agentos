/**
 * The live-teach commands are part of the one door: each name this module
 * invokes is in `IPC_COMMANDS`, the list the host's surface test compares with
 * what it registers (`src-tauri/tests/ipc_surface.rs`).
 */
import { describe, expect, it } from "vitest";

import { IPC_COMMANDS } from "./ipc";
import { TEACH_LIVE_COMMANDS } from "./ipcTeachLive";

describe("live-teach commands", () => {
  it("are all on the host door", () => {
    for (const name of TEACH_LIVE_COMMANDS) {
      expect(IPC_COMMANDS as readonly string[]).toContain(name);
    }
  });
});
