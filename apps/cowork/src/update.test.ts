/**
 * What the update banner must and must not do.
 *
 * The states worth pinning are the ones a user acts on, the one that locks the
 * app (a forced App Center build), the ones they report, and the one that must
 * stay invisible — a banner that reappears every 15 minutes with "nothing new"
 * is a banner people learn to ignore, which is how a real update gets missed.
 */
import { describe, expect, it } from "vitest";

import { UPDATE_ACTION_LABEL, describeInstall, describeUpdate } from "./update";
import type { UpdateStatus } from "./ipcUpdate";

function status(patch: Partial<UpdateStatus> = {}): UpdateStatus {
  return {
    stage: "idle",
    current_version: "1.0.2",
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
      expect(copy.actionLabel, stage).toBeNull();
      expect(copy.blocking, stage).toBe(false);
    }
  });

  it("offers 'Cập nhật' when a build is available, without blocking", () => {
    const copy = describeUpdate(status({ stage: "available", available_version: "1.0.3" }));
    expect(copy.visible).toBe(true);
    expect(copy.message).toBe("Có bản mới 1.0.3.");
    expect(copy.actionLabel).toBe(UPDATE_ACTION_LABEL);
    expect(copy.blocking).toBe(false);
    expect(copy.failed).toBe(false);
  });

  it("blocks the app for a forced build and offers only 'Cập nhật'", () => {
    const copy = describeUpdate(status({ stage: "required", available_version: "1.0.3" }));
    expect(copy.blocking).toBe(true);
    expect(copy.message).toContain("1.0.3");
    expect(copy.actionLabel).toBe("Cập nhật");
  });

  it("keeps the failure code for a support request, out of the sentence", () => {
    const copy = describeUpdate(
      status({ stage: "error", detail: "update_check_failed:status_503:cowork_release_not_configured" }),
    );
    expect(copy.visible).toBe(true);
    expect(copy.failed).toBe(true);
    expect(copy.actionLabel).toBeNull();
    expect(copy.detail).toContain("cowork_release_not_configured");
    expect(copy.message).not.toMatch(/status_503|_/);
  });

  it("does not invent a version when none was given", () => {
    for (const stage of ["available", "required"] as const) {
      const copy = describeUpdate(status({ stage, available_version: null }));
      expect(copy.message).not.toContain("null");
      expect(copy.message).not.toContain("undefined");
    }
  });
});

describe("describeInstall", () => {
  it("tells the person to install the opened build themselves", () => {
    expect(describeInstall({ ok: true, version: "1.0.3" })).toMatch(/1\.0\.3.*mở lại/);
  });

  it("shows the host's error code, never an object dump", () => {
    expect(describeInstall({ ok: false, error: "update_link_rejected:scheme" })).toContain(
      "update_link_rejected:scheme",
    );
    expect(describeInstall({ ok: false, error: new Error("x") })).not.toContain("[object");
  });
});
