/**
 * The service worker's side of the toolbar popup (#2658): answers
 * `popup.status` / `popup.stop` from the extension's own `popup.html`.
 *
 * Kept apart from `sw.ts` (as `host-port.ts` is): `sw.ts` lends read access to
 * the bridge and the job in flight, and the one way to stop it —
 * `onSessionLost(tabId, "canceled_by_user")`, the path Chrome's own "Cancel"
 * bar takes. So a recording keeps its steps for `record.stop`, a replay fails
 * and the host hears it from the replay's own `replay.done`: the popup never
 * sends a frame, and needs no permission or frame type of its own.
 */
import type { CdpSession } from "./cdp";
import { type HostPortStatus, isConnected } from "./host-port";
import { type JobProgress, type PopupStatus, readPopupRequest } from "./popup-status";
import type { Recorder } from "./record";

/** The part of `sw.ts`'s `live` job the popup reads. */
export type PopupJob =
  | { kind: "replay" | "replay_paused"; session: CdpSession; progress?: JobProgress }
  | { kind: "record"; session: CdpSession; recorder: Recorder };

export type PopupHostDeps = {
  bridge(): HostPortStatus;
  job(): PopupJob | undefined;
  /** Ends the job on this tab as Chrome's Cancel bar does. */
  stop(tabId: number): Promise<void>;
};

export interface PopupHost {
  status(now?: number): PopupStatus;
  /** One popup request; `undefined` for anything that is not one. */
  handle(raw: unknown): Promise<PopupStatus | undefined>;
  /** Registers the `chrome.runtime.onMessage` listener (browser only). */
  listen(): void;
}

export function createPopupHost(deps: PopupHostDeps): PopupHost {
  const status = (now = Date.now()): PopupStatus => {
    const connected = isConnected(deps.bridge(), now);
    const job = deps.job();
    if (!job) return { connected };
    const progress = job.kind === "record" ? { total: job.recorder.steps().length, step: 0 } : job.progress;
    // A copy: the popup must not hold the replay's own counter.
    return { connected, job: { kind: job.kind, progress: progress && { ...progress } } };
  };

  const handle = async (raw: unknown): Promise<PopupStatus | undefined> => {
    const request = readPopupRequest(raw);
    if (!request) return undefined;
    const job = deps.job();
    if (request.type === "popup.stop" && job) {
      await deps.stop(job.session.tabId);
    }
    return status();
  };

  return {
    status,
    handle,
    listen(): void {
      const popupUrl = chrome.runtime.getURL("popup.html");
      chrome.runtime.onMessage.addListener((raw, sender, sendResponse) => {
        // This extension's own popup page only — nothing else may stop a job.
        if (sender.id !== chrome.runtime.id || sender.url !== popupUrl) return false;
        void handle(raw).then(sendResponse);
        return true;
      });
    },
  };
}
