/**
 * "Dạy việc" from Cowork (TB O-1) — the SAME session the Portal uses (spec
 * teach-recorded-workflow-e2e R-1): opened by id, hydrated from `GET /teach/{id}`,
 * kept live by its event stream. One teaching path (`/teach/{id}/{chat,propose,
 * trial,activate}`); activation needs an owning worker (ADR-0058). The host holds
 * the bearer and reads the disk — this view only passes ids; state is in
 * `useTeachLive` (one reducer).
 */
import { type Dispatch, type SetStateAction, useEffect, useState } from "react";

import { ErrorNote } from "@/components/ui";

import {
  type OfferedFile,
  type TeachSampleSlot,
  type TeachWorker,
  artifactDownloadUrl,
  onFilesDropped,
  portalOpen,
  teachActivate,
  teachAttachSample,
  teachDeleteSample,
  teachPickFiles,
  teachPropose,
  teachStart,
  teachTrial,
  teachWorkers,
} from "../ipc";
import { teachStartBlocker } from "../teach";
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
import { type TeachFileKind, TeachStartCard } from "./TeachForms";
import { TeachSessionList } from "./TeachSessionList";
import { useTeachLive } from "./useTeachLive";

/** A request to open one session (a deep link); `nonce` re-opens the same id. */
export type TeachOpenRequest = { readonly sessionId: string; readonly nonce: number };

/** The host picker filter a file block uses (input/output are both spreadsheets). */
const PICK_KIND: Record<TeachFileKind, "document" | "table"> = {
  document: "document",
  input: "table",
  output: "table",
};

export function TeachPanel({ openRequest = null, onRecordStep = () => {} }: {
  openRequest?: TeachOpenRequest | null;
  /** R-3: phát một RecordRequest cho bước device chưa ghi (app chuyển sang "Máy này"). */
  onRecordStep?: (request: RecordRequest) => void;
} = {}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [documentFiles, setDocumentFiles] = useState<OfferedFile[]>([]);
  const [inputFiles, setInputFiles] = useState<OfferedFile[]>([]);
  const [outputFiles, setOutputFiles] = useState<OfferedFile[]>([]);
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

  // The draft (chiếu bởi teachDraftModel) decides the team-building gates — no
  // state parallel to the one reducer. "Dựng đội" needs an understanding; a built
  // team (steps present) is what opens "Kích hoạt".
  const draft = live.state.draft;
  const hasSteps = draft.steps.length > 0;
  const setFilesOf = (kind: TeachFileKind): Dispatch<SetStateAction<OfferedFile[]>> =>
    kind === "document" ? setDocumentFiles : kind === "input" ? setInputFiles : setOutputFiles;

  const blocker = teachStartBlocker({
    hasDescription: description.trim() !== "" || documentFiles.length > 0,
    hasInputSample: inputFiles.length > 0,
    hasOutputSample: outputFiles.length > 0,
  });

  // A link from the Portal opens that session, whatever was open before.
  useEffect(() => {
    if (openRequest) {
      setSessionId(openRequest.sessionId);
      setNote("");
      setActivated(false);
      setTrialView(null);
    }
  }, [openRequest]);

  // Files the person dropped on the window land in the "input sample" block (the
  // common case for a drop); they can be removed and re-picked into another block.
  useEffect(() => {
    const pending = onFilesDropped((dropped) => setInputFiles((current) => [...current, ...dropped]));
    return () => {
      void pending.then((off) => off());
    };
  }, []);

  const pick = (kind: TeachFileKind) => {
    setError("");
    void teachPickFiles(PICK_KIND[kind])
      .then((picked) => setFilesOf(kind)((current) => [...current, ...picked]))
      .catch((e: unknown) => setError(String(e)));
  };

  const removeFile = (kind: TeachFileKind, token: string) => {
    setFilesOf(kind)((current) => current.filter((file) => file.token !== token));
  };

  const start = () => {
    if (blocker) return;
    setBusy(true);
    setError("");
    // The description document (if any) travels with the requirement; input/output
    // samples are attached by slot so they show in the draft and can be removed.
    const docTokens = documentFiles.map((file) => file.token);
    const samples: { slot: TeachSampleSlot; token: string }[] = [
      ...inputFiles.map((file) => ({ slot: "input" as const, token: file.token })),
      ...outputFiles.map((file) => ({ slot: "output" as const, token: file.token })),
    ];
    void teachStart(name, description, docTokens)
      .then(async (created) => {
        setSessionId(created.session_id);
        setDocumentFiles([]);
        setInputFiles([]);
        setOutputFiles([]);
        for (const sample of samples) {
          await teachAttachSample(created.session_id, sample.slot, sample.token);
        }
        if (samples.length > 0) setNote(`Đã gửi ${samples.length} tệp dữ liệu mẫu.`);
      })
      .catch((e: unknown) => setError(String(e)))
      .finally(() => setBusy(false));
  };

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
      workflowName: live.state.name || name,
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
        <>
          <TeachStartCard
            name={name}
            description={description}
            documentFiles={documentFiles}
            inputFiles={inputFiles}
            outputFiles={outputFiles}
            busy={busy}
            blocker={blocker}
            onName={setName}
            onDescription={setDescription}
            onPick={pick}
            onRemoveFile={removeFile}
            onStart={start}
          />
          <TeachSessionList onOpen={setSessionId} />
        </>
      ) : (
        <>
          <TeachConversation
            name={live.state.name || name}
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
