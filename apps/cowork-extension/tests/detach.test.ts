import { describe, expect, it } from "vitest";
import { holdForTest, liveKind, onSessionLost } from "../src/sw";
import type { CdpSession } from "../src/cdp";
import type { Recorder } from "../src/record";

function session(tabId: number): CdpSession {
  return { tabId, detach: async () => {} } as unknown as CdpSession;
}

const recorder: Recorder = { steps: () => [], stop: async () => [], addPage: async () => 1, closePage: () => {} };

describe("Chrome detaching the debugger by itself", () => {
  it("releases the held recording so the next start is not refused as busy", async () => {
    holdForTest({ kind: "record", session: session(7), recorder });
    await onSessionLost(7, "canceled_by_user");
    expect(liveKind()).toBeUndefined();
  });

  it("leaves a job on another tab alone", async () => {
    holdForTest({ kind: "record", session: session(7), recorder });
    await onSessionLost(8, "target_closed");
    expect(liveKind()).toBe("record");
  });
});
