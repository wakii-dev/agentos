/**
 * The update banner: what the user sees while the host keeps the app current.
 *
 * The host checks the signed feed when the app opens and every 15 minutes, then
 * pushes an [`UpdateStatus`] (plan D-3). This module is only a view over that
 * status — it holds no schedule, no endpoint and no version logic of its own, so
 * there is one place that decides when an update exists and one place that draws
 * it.
 *
 * Why the copy lives in [`describeUpdate`] as a pure function: the states that
 * matter are the ones a user acts on ("a new build is ready — restart?") and the
 * ones they report ("it failed, here is the code"), and both are easier to pin
 * with a unit test than with a DOM assertion.
 *
 * Release notes come from the feed, which is remote input. They are written with
 * `textContent`, never as markup — the host already bounds and strips them, and
 * this is the second half of that posture.
 */
import type { UpdateStatus } from "./ipc";

/** What the banner should say, and whether it should be visible at all. */
export interface UpdateCopy {
  /** `false` when there is nothing worth telling the user. */
  readonly visible: boolean;
  readonly message: string;
  /** Label for the action button, or `null` when there is no action. */
  readonly action: "install" | "relaunch" | null;
  readonly actionLabel: string | null;
  /** `true` for a failure, so the view can mark it. */
  readonly failed: boolean;
}

const HIDDEN: UpdateCopy = {
  visible: false,
  message: "",
  action: null,
  actionLabel: null,
  failed: false,
};

/**
 * Maps a host status to the one line the banner shows.
 *
 * `idle` and `checking` are deliberately invisible: a background check that
 * finds nothing is not news, and a banner that flickers every 15 minutes trains
 * people to ignore it.
 */
export function describeUpdate(status: UpdateStatus): UpdateCopy {
  switch (status.stage) {
    case "available": {
      const version = status.available_version ?? "mới";
      return {
        visible: true,
        message: `Có bản cập nhật ${version}.`,
        action: "install",
        actionLabel: "Tải và cài",
        failed: false,
      };
    }
    case "installing":
      return {
        visible: true,
        message: "Đang tải và cài bản cập nhật…",
        action: null,
        actionLabel: null,
        failed: false,
      };
    case "ready": {
      const version = status.available_version ?? "mới";
      return {
        visible: true,
        message: `Đã cài bản ${version}. Khởi động lại để dùng.`,
        action: "relaunch",
        actionLabel: "Khởi động lại",
        failed: false,
      };
    }
    case "error":
      return {
        visible: true,
        // The code is shown on purpose: it is what a support request needs, and
        // it is short and body-free by construction (UpdateError).
        message: `Không kiểm tra được bản cập nhật (${status.detail ?? "không rõ"}).`,
        action: null,
        actionLabel: null,
        failed: true,
      };
    default:
      return HIDDEN;
  }
}

export interface UpdateBannerOptions {
  readonly mount: HTMLElement;
  /** Downloads and installs; resolves with the installed version. */
  install(): Promise<string>;
  /** Restarts into the installed version. */
  relaunch(): Promise<void>;
}

export interface UpdateBanner {
  /** Redraws for a new status. */
  render(status: UpdateStatus): void;
}

export function createUpdateBanner(options: UpdateBannerOptions): UpdateBanner {
  const { mount } = options;
  mount.dataset.testid = "update-banner";

  const render = (status: UpdateStatus): void => {
    const copy = describeUpdate(status);
    mount.replaceChildren();
    mount.hidden = !copy.visible;
    mount.dataset.stage = status.stage;
    if (!copy.visible) return;

    const line = document.createElement("p");
    line.dataset.testid = "update-message";
    if (copy.failed) line.className = "error";
    // textContent, never innerHTML: the version and the note come from the feed.
    line.textContent = copy.message;
    mount.append(line);

    if (status.notes) {
      const notes = document.createElement("p");
      notes.className = "note";
      notes.dataset.testid = "update-notes";
      notes.textContent = status.notes;
      mount.append(notes);
    }

    if (!copy.action || !copy.actionLabel) return;

    const button = document.createElement("button");
    button.type = "button";
    button.dataset.testid = `update-${copy.action}`;
    button.textContent = copy.actionLabel;
    const action = copy.action;
    button.addEventListener("click", () => {
      // Disabled immediately: a second click would start a second download, or
      // a second restart request.
      button.disabled = true;
      const running = action === "install" ? options.install() : options.relaunch();
      void running.catch((error: unknown) => {
        button.disabled = false;
        const failure = document.createElement("p");
        failure.className = "error";
        failure.dataset.testid = "update-error";
        failure.textContent = `Không cập nhật được: ${String(error)}`;
        mount.append(failure);
      });
    });
    mount.append(button);
  };

  return { render };
}
