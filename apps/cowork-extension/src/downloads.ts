/**
 * Watching a download finish — the one place `chrome.downloads` is used.
 *
 * Where the file lands, and why the extension does not choose (AD-1)
 * ------------------------------------------------------------------
 * The file lands in **Chrome's own download folder** — the person's setting.
 * An extension cannot choose: a tab-scoped `chrome.debugger` session cannot
 * call `Browser.setDownloadBehavior` (`-32601 not found`) nor
 * `Page.setDownloadBehavior` (`-32000 cannot access browser-level commands`),
 * both measured on Chrome 148, and `chrome.downloads` refuses an absolute
 * `filename` by documented design. So this module reports **what Chrome did**
 * and the host decides whether to accept it:
 *
 * * `id` + `path` + `bytes` of the completed [`chrome.downloads.DownloadItem`]
 *   (`filename` is an *absolute local path*, `fileSize` the on-disk size —
 *   verified against the Chrome extensions API reference, 2026-10-17);
 * * only for a download **this watcher saw start**, so a job can never report a
 *   file the person downloaded themselves a minute earlier (`onCreated` scopes
 *   it to ids created after the watcher was installed);
 * * the host then refuses any path outside the user's Downloads folder, checks
 *   the size, and moves the file into the granted folder
 *   (`files::accept_downloaded` → `files::move_into`).
 *
 * This module still never opens the file and never sees its content.
 *
 * Injected as a port ([`DownloadWatcher`]) so the replayer can be tested
 * without a browser.
 */

/** A download Chrome finished writing. */
export type CompletedDownload = {
  /** `DownloadItem.id` — what the host echoes back for traceability. */
  readonly id: number;
  /** `DownloadItem.filename`: an absolute local path. */
  readonly path: string;
  /** `DownloadItem.fileSize`: bytes on disk, so the host can verify the file. */
  readonly bytes: number;
};

/** Waits for a download to finish. */
export type DownloadWatcher = {
  /** The completed download, or `null` when the budget ran out. */
  waitForCompleted(timeoutMs: number): Promise<CompletedDownload | null>;
};

/**
 * Reads a finished `DownloadItem` into the report the host gets.
 *
 * `null` when Chrome cannot say where the file is or how big it is: a report
 * the host cannot verify is worse than no report, because the host would then
 * either refuse it anyway or — if the check were lax — upload something nobody
 * measured. `fileSize` is `-1` for "unknown", in which case `bytesReceived` is
 * the next best measure of what was written.
 */
export function describeDownload(
  item: Pick<chrome.downloads.DownloadItem, "id" | "filename" | "fileSize" | "bytesReceived">
    | undefined,
): CompletedDownload | null {
  if (!item) {
    return null;
  }
  const path = item.filename ?? "";
  const bytes = item.fileSize >= 0 ? item.fileSize : item.bytesReceived;
  if (path.length === 0 || !Number.isFinite(bytes) || bytes < 0) {
    return null;
  }
  return { id: item.id, path, bytes };
}

/**
 * A watcher over the real `chrome.downloads` events.
 *
 * Created **before** the step that triggers the download, so a fast download
 * cannot complete between the click and the start of the wait — that race is
 * why this is a factory and not a one-shot function.
 */
export function chromeDownloadWatcher(): DownloadWatcher {
  /** Ids created while this watcher was live: the replay's own downloads. */
  const mine = new Set<number>();
  let completed: CompletedDownload | null | undefined;
  let notify: ((done: CompletedDownload | null) => void) | undefined;

  const onCreated = (item: chrome.downloads.DownloadItem) => {
    mine.add(item.id);
  };
  const onChanged = (delta: chrome.downloads.DownloadDelta) => {
    // Not ours ⇒ not reportable. Without this a download the person started
    // themselves could be picked up and uploaded as the job's result.
    if (delta.state?.current !== "complete" || !mine.has(delta.id)) {
      return;
    }
    // `filename` arrives in its own delta, so the item is looked up instead of
    // relying on both being in the same event.
    chrome.downloads.search({ id: delta.id }, (items) => {
      const done = describeDownload(items[0]);
      completed = done;
      notify?.(done);
    });
  };
  chrome.downloads.onCreated.addListener(onCreated);
  chrome.downloads.onChanged.addListener(onChanged);

  const stop = () => {
    chrome.downloads.onCreated.removeListener(onCreated);
    chrome.downloads.onChanged.removeListener(onChanged);
  };

  return {
    waitForCompleted(timeoutMs: number): Promise<CompletedDownload | null> {
      if (completed !== undefined) {
        stop();
        return Promise.resolve(completed);
      }
      return new Promise<CompletedDownload | null>((resolve) => {
        const finish = (done: CompletedDownload | null) => {
          clearTimeout(timer);
          notify = undefined;
          stop();
          resolve(done);
        };
        const timer = setTimeout(() => finish(null), timeoutMs);
        notify = finish;
      });
    },
  };
}
