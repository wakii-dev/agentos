/**
 * The picture of a failed test step (spec teach-recorded-workflow-e2e R-6:
 * "FAIL tại đúng bước số N, có ảnh chụp").
 *
 * Taken ONLY in a test replay (`test_mode`) the host asked it for
 * (`screenshot_on_failure`), only when a step failed, and only of the tab the
 * test runs in — the viewport, as JPEG, so it fits the native-messaging frame.
 * It travels to the host on this machine, which uploads it through the presigned
 * PUT the server signed for it; it is never logged. A password field renders as
 * dots, and the recorder never kept its value (`sensitive.ts`), so the picture
 * carries nothing the person typed as a secret.
 */
import type { CdpSession } from "./cdp";

/** JPEG quality: legible text, a viewport well under the frame cap. */
export const SCREENSHOT_QUALITY = 60;

/**
 * Most base64 characters one screenshot may carry. The host's frame cap is
 * 1 MiB (`native.rs::MAX_FRAME_BYTES`); the rest of the frame is small, so a
 * picture above this is dropped (and said so) rather than cutting the frame.
 */
export const MAX_SCREENSHOT_BASE64 = 900_000;

/** What a failure adds to the `replay.done` body. */
export type FailureEvidence = {
  screenshot?: { format: "jpeg"; data: string };
  screenshot_dropped?: "too_large" | "capture_failed";
};

/**
 * The evidence for `outcome`: a screenshot when a step failed (`failed_step_seq`
 * set), nothing otherwise. Never throws — a picture that cannot be taken must not
 * turn the step's real failure into a different one.
 */
export async function captureFailure(
  session: CdpSession,
  outcome: { status: string; failed_step_seq?: number },
): Promise<FailureEvidence> {
  if (outcome.status !== "failed" || outcome.failed_step_seq === undefined) {
    return {};
  }
  try {
    const shot = await session.send("Page.captureScreenshot", {
      format: "jpeg",
      quality: SCREENSHOT_QUALITY,
    });
    const data = typeof shot.data === "string" ? shot.data : "";
    if (data.length === 0) {
      return { screenshot_dropped: "capture_failed" };
    }
    if (data.length > MAX_SCREENSHOT_BASE64) {
      return { screenshot_dropped: "too_large" };
    }
    return { screenshot: { format: "jpeg", data } };
  } catch {
    return { screenshot_dropped: "capture_failed" };
  }
}
