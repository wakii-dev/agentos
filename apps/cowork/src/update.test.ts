/**
 * What the update banner must and must not do.
 *
 * The states worth pinning are the ones a user acts on, the ones they report,
 * and the one that must stay invisible — a banner that reappears every 15
 * minutes with "nothing new" is a banner people learn to ignore, which is how a
 * real update gets missed.
 */
import { describe, expect, it } from "vitest";

import { describeUpdate } from "./update";
import type { UpdateStatus } from "./ipcUpdate";

function status(patch: Partial<UpdateStatus> = {}): UpdateStatus {
  return {
    stage: "idle",
    current_version: "0.1.0",
    available_version: null,
    notes: null,
    detail: null,
    checked: true,
    ...patch,
  };
}

describe("describeUpdate", () => {
  it("stays silent for a background check that found nothing", () => {
    for (const stage of ["idle", "checking"] as const) {
      const copy = describeUpdate(status({ stage }));
      expect(copy.visible, stage).toBe(false);
      expect(copy.action, stage).toBeNull();
    }
  });

  it("offers the install when a build is available", () => {
    const copy = describeUpdate(status({ stage: "available", available_version: "0.2.0" }));
    expect(copy.visible).toBe(true);
    expect(copy.message).toContain("0.2.0");
    expect(copy.action).toBe("install");
    expect(copy.failed).toBe(false);
  });

  it("asks before restarting, never restarts on its own", () => {
    // B asked to be asked: the ready state must offer an action, not perform it.
    const copy = describeUpdate(status({ stage: "ready", available_version: "0.2.0" }));
    expect(copy.action).toBe("relaunch");
    expect(copy.message).toContain("0.2.0");
    expect(copy.message).toMatch(/[Kk]hởi động lại/);
  });

  it("offers no action while installing", () => {
    const copy = describeUpdate(status({ stage: "installing", available_version: "0.2.0" }));
    expect(copy.visible).toBe(true);
    expect(copy.action).toBeNull();
  });

  it("shows the failure code because that is what a support request needs", () => {
    const copy = describeUpdate(
      status({ stage: "error", detail: "updater_check_failed:connect" }),
    );
    expect(copy.visible).toBe(true);
    expect(copy.failed).toBe(true);
    expect(copy.message).toContain("updater_check_failed:connect");
  });

  it("does not invent a version when the feed omitted one", () => {
    const copy = describeUpdate(status({ stage: "available", available_version: null }));
    expect(copy.visible).toBe(true);
    expect(copy.message).not.toContain("null");
    expect(copy.message).not.toContain("undefined");
  });
});
