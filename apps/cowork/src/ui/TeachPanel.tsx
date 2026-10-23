/**
 * "Dạy việc" from Cowork (TB O-1) — the same conversation the portal uses, and
 * since spec teach-recorded-workflow-e2e R-1 the SAME SESSION: a session is
 * opened by id (a `rai-cowork://teach?id=…` link from the Portal, or "Phiên dạy
 * của tôi"), hydrated from `GET /teach/{id}` and kept live by its event stream,
 * so a turn typed in the Portal shows here and one typed here shows there.
 *
 * No second teaching path: the session is created with
 * `POST /teach/from-requirement`, every turn goes to `POST /teach/{id}/chat`,
 * files are attached with `POST /uploads`, and activation goes to
 * `POST /teach/{id}/activate` — the route that makes the owning digital worker
 * mandatory (ADR-0058), which is why the owner picker is part of the form.
 *
 * The host holds the bearer and reads the disk; this view never sees a path or
 * a token — it passes ids. Session state lives in `useTeachLive` (one reducer).
 */
import { type Dispatch, type SetStateAction, useEffect, useState } from "react";

import { ErrorNote } from "@/components/ui";

import {
  type OfferedFile,
  type TeachSampleSlot,
  type TeachWorker,
  onFilesDropped,
  portalOpen,
  teachActivate,
  teachAttachSample,
  teachDeleteSample,
  teachPickFiles,
  teachPropose,
  teachStart,
  teachWorkers,
} from "../ipc";
import { teachStartBlocker } from "../teach";
import { DEFAULT_SCHEDULE_CHOICE, type ScheduleChoice, toScheduleSpec } from "./scheduleSpec";
import { visibleLines } from "../teachLive";
import { TeachConversation } from "./TeachConversation";
import { TeachDeviceSteps } from "./TeachDeviceSteps";
import { TeachDraftCard } from "./TeachDraftCard";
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

export function TeachPanel({ openRequest = null }: { openRequest?: TeachOpenRequest | null } = {}) {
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
  const live = useTeachLive(sessionId);

  // The draft (chiếu bởi teachDraftModel) decides the team-building gates — no
  // state parallel to the one reducer. "Dựng đội" needs an understanding; a built
  // team (steps present) is what opens "Kích hoạt".
  const draft = live.state.draft;
  const hasSteps = draft.steps.length > 0;
  const hasUnderstanding =
    draft.understanding.summary !== "" ||
    draft.understanding.dataSources.length > 0 ||
    draft.understanding.rules.length > 0 ||
    draft.understanding.openQuestions.length > 0;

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
      .then((rows) => {
        setWorkers(rows);
        setWorkerId((current) => current || (rows[0]?.worker_id ?? ""));
      })
      .catch((e: unknown) => setError(String(e)));
  };

  const propose = () => {
    if (!sessionId || proposing) return;
    setProposing(true);
    setError("");
    void teachPropose(sessionId)
      .then(() => live.reload())
      .then(() => setNote("Đã dựng đội. Xem các bước rồi kích hoạt."))
      .catch((e: unknown) => setError(String(e)))
      .finally(() => setProposing(false));
  };

  const activate = () => {
    if (!sessionId) return;
    setBusy(true);
    setError("");
    const spec = toScheduleSpec(scheduleChoice);
    void teachActivate({
      sessionId,
      workerId,
      workflowName: live.state.name || name,
      // Lịch có cấu trúc (wizard): manual = chỉ chạy khi bấm; auto = theo scheduleSpec.
      schedule: "",
      scheduleMode: scheduleChoice.mode,
      scheduleSpec: spec,
    })
      .then(() => setNote("Đã kích hoạt. Quy trình đã có nhân viên số phụ trách."))
      .catch((e: unknown) => setError(String(e)))
      .finally(() => setBusy(false));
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
          />
          <TeachDraftCard
            draft={live.state.draft}
            busy={busy || live.busy}
            onRemoveSample={removeSample}
            onOpenPortal={openPortal}
          />
          <TeachDeviceSteps
            sessionId={sessionId}
            reloadTick={live.state.reloadTick}
            testReplays={live.state.testReplays}
          />
          <TeachActivateCard
            workers={workers}
            workerId={workerId}
            scheduleChoice={scheduleChoice}
            busy={busy}
            hasSteps={hasSteps}
            canPropose={hasUnderstanding}
            proposing={proposing}
            onPropose={propose}
            onLoadWorkers={loadWorkers}
            onWorker={setWorkerId}
            onScheduleChoice={setScheduleChoice}
            onActivate={activate}
            onReset={() => {
              setSessionId(null);
              setNote("");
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
