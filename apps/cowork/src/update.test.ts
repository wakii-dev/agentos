/**
 * What the update banner must and must not do.
 *
 * The states worth pinning are the ones a user acts on, the ones they report,
 * and the one that must stay invisible — a banner that reappears every 15
 * minutes with "nothing new" is a banner people learn to ignore, which is how a
 * real update gets missed.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

import { createUpdateBanner, describeUpdate } from "./update";
import type { UpdateStatus } from "./ipc";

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

describe("createUpdateBanner", () => {
  let mount: HTMLElement;

  beforeEach(() => {
    document.body.replaceChildren();
    mount = document.createElement("section");
    document.body.append(mount);
  });

  function banner(install = vi.fn(), relaunch = vi.fn()) {
    return {
      view: createUpdateBanner({ mount, install, relaunch }),
      install,
      relaunch,
    };
  }

  it("hides itself when there is nothing to say", () => {
    const { view } = banner(vi.fn(), vi.fn());
    view.render(status({ stage: "idle" }));
    expect(mount.hidden).toBe(true);
    expect(mount.querySelector("[data-testid=update-message]")).toBeNull();
  });

  it("renders the offer and calls install once", () => {
    const install = vi.fn<() => Promise<string>>().mockResolvedValue("0.2.0");
    const { view } = banner(install, vi.fn());
    view.render(status({ stage: "available", available_version: "0.2.0" }));

    expect(mount.hidden).toBe(false);
    expect(mount.dataset.stage).toBe("available");
    const button = mount.querySelector<HTMLButtonElement>("[data-testid=update-install]");
    expect(button).not.toBeNull();
    button?.click();
    button?.click();
    // Disabled on the first click: a second download, or a second restart
    // request, is never what the user meant.
    expect(install).toHaveBeenCalledTimes(1);
    expect(button?.disabled).toBe(true);
  });

  it("re-enables the button and names the failure when install rejects", async () => {
    const install = vi.fn<() => Promise<string>>().mockRejectedValue("updater_install_failed:signature");
    const { view } = banner(install, vi.fn());
    view.render(status({ stage: "available", available_version: "0.2.0" }));
    const button = mount.querySelector<HTMLButtonElement>("[data-testid=update-install]");
    button?.click();
    await vi.waitFor(() => {
      expect(mount.querySelector("[data-testid=update-error]")?.textContent).toContain(
        "updater_install_failed:signature",
      );
    });
    expect(button?.disabled).toBe(false);
  });

  it("relaunches only from the ready state", () => {
    const relaunch = vi.fn<() => Promise<void>>().mockResolvedValue(undefined);
    const { view } = banner(vi.fn(), relaunch);

    view.render(status({ stage: "available", available_version: "0.2.0" }));
    expect(mount.querySelector("[data-testid=update-relaunch]")).toBeNull();

    view.render(status({ stage: "ready", available_version: "0.2.0" }));
    mount.querySelector<HTMLButtonElement>("[data-testid=update-relaunch]")?.click();
    expect(relaunch).toHaveBeenCalledTimes(1);
  });

  it("writes feed-supplied notes as text, never as markup", () => {
    // The note comes from a remote file. The host bounds and strips it; this is
    // the second half of that posture.
    const { view } = banner(vi.fn(), vi.fn());
    view.render(
      status({
        stage: "available",
        available_version: "0.2.0",
        notes: "<img src=x onerror=\"globalThis.__pwned=1\">",
      }),
    );
    const notes = mount.querySelector<HTMLElement>("[data-testid=update-notes]");
    expect(notes?.textContent).toContain("<img");
    expect(notes?.querySelector("img")).toBeNull();
    expect((globalThis as Record<string, unknown>).__pwned).toBeUndefined();
  });

  it("clears a withdrawn offer when a later check finds nothing", () => {
    // Otherwise the banner would keep advertising a version that is gone.
    const { view } = banner(vi.fn(), vi.fn());
    view.render(status({ stage: "available", available_version: "0.2.0" }));
    expect(mount.hidden).toBe(false);
    view.render(status({ stage: "idle", available_version: null }));
    expect(mount.hidden).toBe(true);
    expect(mount.querySelector("[data-testid=update-install]")).toBeNull();
  });
});
