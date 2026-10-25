/**
 * The one artifact a `download` / `capture_page` step produces for the job:
 * a file Chrome wrote (`download`, AD-1 — also `capture_page` without the
 * host's `capture: "native"`, R-19) or a page sent as chunks (`capture`, R-18).
 * Kept out of `replay.ts` so the loop only records which one it got.
 */
import type { CdpSession } from "./cdp";
import { type CaptureRefused, capturePage } from "./capture";
import { type CaptureDescriptor, type ChunkSink, capturePageNative } from "./capture-native";
import type { CompletedDownload, DownloadWatcher } from "./downloads";
import type { Step } from "./steps";

/** Exactly one of the two, never both (H12 §4). */
export type Artifact = { download: CompletedDownload; capture?: undefined } | { capture: CaptureDescriptor; download?: undefined };

/**
 * Runs the step. `captureChunks` present ⇒ a `capture_page` goes over native
 * messaging and needs no watcher; otherwise the old download path, unchanged:
 * `download_watcher_missing` with no watcher, `step_<seq>_download_timeout`
 * when no verifiable file finished in `timeoutMs`.
 */
export async function saveArtifact(
  session: CdpSession,
  step: Step,
  watcher: DownloadWatcher | undefined,
  captureChunks: ChunkSink | undefined,
  timeoutMs: number,
): Promise<Artifact | CaptureRefused> {
  if (step.action === "capture_page" && captureChunks) {
    const captured = await capturePageNative(session, step, captureChunks);
    return "refused" in captured ? captured : { capture: captured };
  }
  if (!watcher) {
    return { refused: "download_watcher_missing" };
  }
  // `capture_page` saves the page as a download first (H1); then both wait alike.
  const completed = step.action === "capture_page"
    ? await capturePage(session, step, watcher, timeoutMs)
    : await watcher.waitForCompleted(timeoutMs);
  if (completed && "refused" in completed) {
    return completed;
  }
  if (!completed) {
    // Either nothing finished in the budget, or Chrome could not say where the
    // file is / how big it is. Both are a failed step: a success with no
    // verifiable artifact is the silent-wrong this whole path is built to avoid.
    return { refused: `step_${step.seq}_download_timeout` };
  }
  return { download: completed };
}
