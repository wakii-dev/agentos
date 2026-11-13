/**
 * "Ghi thao tác" state for the Máy này panel, split out of `MachinePanel.tsx`
 * so the panel stays within the component size budget.
 *
 * Owns everything a recording needs: the start address, whether a recording
 * is running, the step counter fed by the host's `record_progress` event, the
 * "Đang mở Chrome…" wait (the host may take up to 15 s to open Chrome and reach
 * the extension), and the save of the steps once "Dừng ghi" returns them.
 * `busy` / `error` / `note` stay with the panel because the other actions
 * there share them.
 */
import { useEffect, useState } from "react";

import { type RecordProgress, onRecordProgress, recordSave, recordStart, recordStop } from "../ipc";
import {
  describeRecordEndedEarly,
  describeRecordStart,
  isRecordingStarted,
  readRecordingSession,
} from "../machine";
import { type RecordRequest, describeRecordFor, recordingOwner } from "../recordRequest";

export type RecordingFeedback = {
  readonly setBusy: (busy: boolean) => void;
  readonly setError: (error: string) => void;
  readonly setNote: (note: string) => void;
  /** A teach step's request (R-4): prefills the card; the save is filed under it. */
  readonly request?: RecordRequest | null;
  /** Called once the requested recording is saved, so the request is cleared. */
  readonly onRequestDone?: () => void;
};

export function useRecording({ setBusy, setError, setNote, request = null, onRequestDone }: RecordingFeedback) {
  const [startUrl, setStartUrl] = useState("");
  // The request this capture answers, fixed when recording STARTS: a second link
  // arriving mid-recording must not re-file steps recorded for the first step.
  const [target, setTarget] = useState<RecordRequest | null>(null);

  // A new request prefills the start address; it never starts a recording.
  useEffect(() => {
    if (request) setStartUrl(request.start_url ?? "");
  }, [request]);
  const [recording, setRecording] = useState(false);
  // Separate from `busy`: only the start waits on Chrome, and the button says so.
  const [starting, setStarting] = useState(false);
  const [progress, setProgress] = useState<RecordProgress | null>(null);
  // The recording session this capture belongs to, kept so the save has a
  // stable owner: the steps have no skill yet (the person records first and
  // attaches afterwards), so they are stored as a *provisional* recording keyed
  // by `source_key` + `team_session_id` — the pair `chk_skill_recordings_owner`
  // accepts when `skill_id` is NULL. `session` is the id the extension minted
  // for this capture; `source` is the portal it was recorded on.
  const [session, setSession] = useState<{ session: string; source: string } | null>(null);

  useEffect(() => {
    const pending = onRecordProgress(setProgress);
    // Detached on unmount, like the panel's device listeners.
    return () => {
      void pending.then((off) => off());
    };
  }, []);

  const finish = () => {
    setRecording(false);
    setProgress(null);
  };

  const begin = () => {
    setBusy(true);
    setStarting(true);
    setProgress(null);
    setError("");
    setNote("");
    // Blank means "a new blank tab, I type the address" — so nothing is sent
    // rather than an empty string the host would have to refuse.
    void recordStart(startUrl.trim() || undefined)
      .then((payload) => {
        // Only an explicit `started` enters the recording state; anything else
        // is an error under the card, never a red button over nothing.
        if (!isRecordingStarted(payload)) {
          throw new Error("Chưa bắt đầu ghi được trên trình duyệt. Thử lại sau giây lát.");
        }
        setSession(readRecordingSession(payload, startUrl));
        setTarget(request);
        setRecording(true);
        setNote(describeRecordStart(payload, startUrl));
      })
      .catch((e: unknown) => setError(String(e)))
      .finally(() => {
        setStarting(false);
        setBusy(false);
      });
  };

  const end = () => {
    setBusy(true);
    setError("");
    void recordStop()
      .then(async (result) => {
        const answer = result as { status?: string; steps?: unknown[]; notice?: string; effect?: string };
        finish();
        if (answer.status === "login_required") {
          setNote(answer.notice ?? "Cần đăng nhập rồi ghi lại.");
          return;
        }
        const steps = Array.isArray(answer.steps) ? answer.steps : [];
        // Save here rather than asking the person to re-do it on the Portal:
        // the steps only exist on this machine, so a note that sent them
        // elsewhere would quietly lose the recording they just made.
        const owner = session ?? readRecordingSession(null, startUrl);
        // TD-0674: the classification travels with the steps; anything else
        // stays unclassified, which the server treats as write.
        const effect = answer.effect === "read" || answer.effect === "write" ? answer.effect : undefined;
        const saved = (await recordSave({ steps, effect, ...recordingOwner(target, owner) })) as {
          recording_id?: string;
          version?: number;
        };
        setSession(null);
        const savedAs = `Đã ghi ${steps.length} bước và lưu thành bản ghi ${saved.recording_id ?? ""}`.trim();
        const savedNote = target
          ? `${describeRecordFor(target)}. ${savedAs}. Quay lại Portal để xem bước đã có bản ghi.`
          : `${savedAs}. Mở Recording studio trên Portal để gắn vào một kỹ năng.`;
        if (target) {
          setTarget(null);
          onRequestDone?.();
        }
        // Chrome cut the session (cancel / tab closed) but the host kept the
        // steps: say why it ended before "Dừng ghi", then that they are saved.
        const early = describeRecordEndedEarly(answer.notice, steps.length);
        setNote(early ? `${early} ${savedNote}` : savedNote);
      })
      .catch((e: unknown) => {
        finish();
        setError(String(e));
      })
      .finally(() => setBusy(false));
  };

  return { startUrl, setStartUrl, recording, starting, progress, begin, end };
}
