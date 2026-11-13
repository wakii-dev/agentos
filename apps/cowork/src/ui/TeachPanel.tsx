/**
 * "Dạy việc" from Cowork (TB O-1) — the SAME session the Portal uses (spec
 * teach-recorded-workflow-e2e R-1): opened by id, hydrated from `GET /teach/{id}`,
 * kept live by its event stream. One teaching path (`/teach/{id}/{chat,propose,
 * trial,activate}`); activation needs an owning worker (ADR-0058). The host holds
 * the bearer and reads the disk — this view only passes ids; state is in
 * `useTeachLive` (one reducer). Tạo-phiên-mới sống ở `TeachStartSection`.
 */
import { useEffect, useState } from "react";

import { ErrorNote } from "@/components/ui";

import {
  type TeachWorker,
  artifactDownloadUrl,
  portalOpen,
  teachActivate,
  teachDeleteSample,
  teachPropose,
  teachTrial,
  teachWorkers,
} from "../ipc";
import { teachDraftView, hasUnderstanding } from "../teachDraftModel";
import type { RecordRequest } from "../recordRequest";
import { teachTrialView, type TrialResultView as TrialView } from "../teachTrialModel";
import { DEFAULT_SCHEDULE_CHOICE, type ScheduleChoice, toScheduleSpec } from "./scheduleSpec";
import { visibleLines } from "../teachLive";
import { TeachConversation } from "./TeachConversation";
import { TeachDeviceSteps } from "./TeachDeviceSteps";
import { TeachDraftCard } from "./TeachDraftCard";
import { TeachTrialSection } from "./TeachTrialSection";
import { TeachActivateCard } from "./TeachActivateCard";
import { TeachStartSection } from "./TeachStartSection";
import { useTeachLive } from "./useTeachLive";

/** A request to open one session (a deep link); `nonce` re-opens the same id. */
export type TeachOpenRequest = { readonly sessionId: string; readonly nonce: number };

export function TeachPanel({ openRequest = null, onRecordStep = () => {}, onSessionChange = () => {} }: {
  openRequest?: TeachOpenRequest | null;
  /** R-3: phát một RecordRequest cho bước device chưa ghi (app chuyển sang "Máy này"). */
  onRecordStep?: (request: RecordRequest) => void;
  /** R-6: báo phiên đang mở lên app để sống qua lần chuyển tab (app mở lại khi quay về). */
  onSessionChange?: (sessionId: string | null) => void;
} = {}) {
  const [sessionId, setSessionId] = useState<string | null>(openRequest?.sessionId ?? null);
  const [workers, setWorkers] = useState<TeachWorker[]>([]);
  const [workerId, setWorkerId] = useState("");
  const [scheduleChoice, setScheduleChoice] = useState<ScheduleChoice>(DEFAULT_SCHEDULE_CHOICE);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [proposing, setProposing] = useState(false);
  const [activated, setActivated] = useState(false);
  const [trialView, setTrialView] = useState<TrialView | null>(null);
  const [trialing, setTrialing] = useState(false);
  const live = useTeachLive(sessionId);

  const draft = live.state.draft;
  const hasSteps = draft.steps.length > 0;

  // A link from the Portal opens that session, whatever was open before.
  useEffect(() => {
    if (openRequest) {
      setSessionId(openRequest.sessionId);
      setNote("");
      setActivated(false);
      setTrialView(null);
    }
  }, [openRequest]);

  // Giữ phiên sống qua lần chuyển tab: báo id lên app mỗi khi nó đổi (R-6).
  useEffect(() => {
    onSessionChange(sessionId);
  }, [sessionId, onSessionChange]);

  const removeSample = (slot: string, filename: string) => {
    if (!sessionId) return;
    setBusy(true);
    setError("");
    void teachDeleteSample(sessionId, slot, filename || undefined)
      .catch((e: unknown) => setError(String(e)))
      .finally(() => setBusy(false));
  };

  const openPortal = () => {
    if (!sessionId) return;
    void portalOpen(`/workflows/new/${sessionId}`).catch((e: unknown) => setError(String(e)));
  };

  const loadWorkers = () => {
    void teachWorkers()
      .then((rows) => { setWorkers(rows); setWorkerId((current) => current || (rows[0]?.worker_id ?? "")); })
      .catch((e: unknown) => setError(String(e)));
  };

  const propose = () => {
    if (!sessionId || proposing) return;
    setProposing(true);
    setError("");
    setNote("");
    setActivated(false);
    void teachPropose(sessionId)
      .then(() => live.reload())
      .then((detail) => {
        const n = teachDraftView(detail).steps.length;
        setNote(n > 0 ? `Đã dựng ${n} bước. Xem lại rồi kích hoạt.` : "Đã dựng lại công việc.");
      })
      .catch((e: unknown) => setError(String(e)))
      .finally(() => setProposing(false));
  };

  const activate = () => {
    if (!sessionId) return;
    setBusy(true);
    setError("");
    setNote("");
    const spec = toScheduleSpec(scheduleChoice);
    void teachActivate({
      sessionId,
      workerId,
      workflowName: live.state.name || "",
      schedule: "", // lịch có cấu trúc (wizard): manual=bấm mới chạy; auto=theo scheduleSpec
      scheduleMode: scheduleChoice.mode,
      scheduleSpec: spec,
    })
      .then(() => { setActivated(true); setNote("Đã kích hoạt. Quy trình đã có nhân viên số phụ trách."); })
      .catch((e: unknown) => setError(String(e)))
      .finally(() => setBusy(false));
  };

  // Chạy thử (tùy chọn) trên dữ liệu mẫu — không chạy cũng kích hoạt được.
  const trial = () => {
    if (!sessionId || trialing) return;
    setTrialing(true);
    setError("");
    setNote("");
    void teachTrial(sessionId)
      .then((envelope) => setTrialView(teachTrialView(envelope)))
      .catch((e: unknown) => setError(String(e)))
      .finally(() => setTrialing(false));
  };

  // Tải một file kết quả — host lấy URL presigned (bearer live) rồi tự mở.
  const download = (artifactId: number) => {
    setError("");
    void artifactDownloadUrl(artifactId).catch((e: unknown) => setError(String(e)));
  };

  return (
    <div className="flex flex-col gap-4" data-testid="teach-panel" data-session-id={sessionId ?? ""}>
      {!sessionId ? (
        <TeachStartSection onStarted={setSessionId} onError={setError} onNote={setNote} />
      ) : (
        <>
          <TeachConversation
            name={live.state.name || ""}
            phase={live.state.phase}
            lines={visibleLines(live.state)}
            busy={live.busy}
            onSend={live.send}
            onDownload={download}
          />
          <TeachDraftCard
            draft={live.state.draft}
            busy={busy || live.busy}
            onRemoveSample={removeSample}
            onOpenPortal={openPortal}
          />
          <TeachDeviceSteps
            sessionId={sessionId}
            steps={draft.steps}
            reloadTick={live.state.reloadTick}
            testReplays={live.state.testReplays}
            onRecordStep={onRecordStep}
          />
          {hasSteps && (
            <TeachTrialSection trialing={trialing} view={trialView} onRun={trial} />
          )}
          <TeachActivateCard
            workers={workers}
            workerId={workerId}
            scheduleChoice={scheduleChoice}
            busy={busy}
            hasSteps={hasSteps}
            canPropose={hasUnderstanding(draft)}
            proposing={proposing}
            ruleQuestionCount={draft.ruleQuestionCount}
            activated={activated}
            onPropose={propose}
            onLoadWorkers={loadWorkers}
            onWorker={setWorkerId}
            onScheduleChoice={setScheduleChoice}
            onActivate={activate}
            onReset={() => {
              setSessionId(null);
              setNote("");
              setActivated(false);
              setTrialView(null);
              setScheduleChoice(DEFAULT_SCHEDULE_CHOICE);
            }}
          />
        </>
      )}

      {note && (
        <p className="text-xs text-muted" data-testid="teach-note" role="status">
          {note}
        </p>
      )}
      {live.error && <ErrorNote message={live.error} />}
      {error && <ErrorNote message={error} />}
    </div>
  );
}
