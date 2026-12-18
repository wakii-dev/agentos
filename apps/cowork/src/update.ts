/**
 * The update banner: what the user sees while the host keeps the app current.
 *
 * The host asks the core which App Center build is newest when the app opens and
 * every 15 minutes, then pushes an [`UpdateStatus`] (spec
 * cowork-appcenter-distribution R-7). This module is only a view over that
 * status — it holds no schedule, no endpoint and no version logic of its own, so
 * there is one place that decides when an update exists and one place that draws
 * it.
 *
 * Why the copy lives in [`describeUpdate`] as a pure function: the states that
 * matter are the ones a user acts on ("có bản mới — cập nhật?"), the one that
 * blocks them (a forced build), and the ones they report ("it failed, here is
 * the code"); all are easier to pin with a unit test than with a DOM assertion.
 *
 * Release notes come from App Center, which is remote input. They are rendered
 * as text, never as markup — the host already bounds and strips them, and this
 * is the second half of that posture.
 */
import type { UpdateStatus } from "./ipcUpdate";

/** What the banner (or the blocking layer) should say. */
export interface UpdateCopy {
  /** `false` when there is nothing worth telling the user. */
  readonly visible: boolean;
  /** `true` for a forced build: the app is covered until the person updates. */
  readonly blocking: boolean;
  readonly message: string;
  /** Label for the action button, or `null` when there is no action. */
  readonly actionLabel: string | null;
  /** `true` for a failure, so the view can mark it. */
  readonly failed: boolean;
  /** The host's code of a failure, shown apart from the sentence. */
  readonly detail?: string;
}

/** The one action label, on the banner and on the blocking layer. */
export const UPDATE_ACTION_LABEL = "Cập nhật";

const HIDDEN: UpdateCopy = {
  visible: false,
  blocking: false,
  message: "",
  actionLabel: null,
  failed: false,
};

/**
 * Maps a host status to what the view shows.
 *
 * `idle` and `checking` are deliberately invisible: a background check that
 * finds nothing is not news, and a banner that flickers every 15 minutes trains
 * people to ignore it.
 */
export function describeUpdate(status: UpdateStatus): UpdateCopy {
  const version = status.available_version ?? "mới";
  switch (status.stage) {
    case "available":
      return {
        visible: true,
        blocking: false,
        message: `Có bản mới ${version}.`,
        actionLabel: UPDATE_ACTION_LABEL,
        failed: false,
      };
    case "required":
      return {
        visible: true,
        blocking: true,
        message: `Cần cập nhật lên bản ${version} để tiếp tục dùng RAI Cowork.`,
        actionLabel: UPDATE_ACTION_LABEL,
        failed: false,
      };
    case "error":
      return {
        visible: true,
        blocking: false,
        message: "Chưa kiểm tra được bản cập nhật. Cowork sẽ tự thử lại.",
        // What a support request needs; short and body-free by construction (UpdateError).
        detail: status.detail ?? "không rõ",
        actionLabel: null,
        failed: true,
      };
    default:
      return HIDDEN;
  }
}

/** What to say after "Cập nhật": the link opened, or why it did not. */
export function describeInstall(outcome: { ok: true; version: string } | { ok: false; error: unknown }): string {
  if (outcome.ok) {
    return `Đã mở link tải bản ${outcome.version}. Cài bản mới rồi mở lại RAI Cowork.`;
  }
  const code = typeof outcome.error === "string" ? outcome.error : "không rõ";
  return `Không mở được link tải (${code}).`;
}
