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
import { useEffect, useState } from "react";

import { ErrorNote } from "@/components/ui";

import {
  type OfferedFile,
  type TeachWorker,
  onFilesDropped,
  teachActivate,
  teachAttach,
  teachPickFiles,
  teachStart,
  teachWorkers,
} from "../ipc";
import { visibleLines } from "../teachLive";
import { TeachConversation } from "./TeachConversation";
import { TeachDeviceSteps } from "./TeachDeviceSteps";
import { TeachActivateCard, TeachStartCard } from "./TeachForms";
import { TeachSessionList } from "./TeachSessionList";
import { useTeachLive } from "./useTeachLive";

/** A request to open one session (a deep link); `nonce` re-opens the same id. */
export type TeachOpenRequest = { readonly sessionId: string; readonly nonce: number };

export function TeachPanel({ openRequest = null }: { openRequest?: TeachOpenRequest | null } = {}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [files, setFiles] = useState<OfferedFile[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(openRequest?.sessionId ?? null);
  const [workers, setWorkers] = useState<TeachWorker[]>([]);
  const [workerId, setWorkerId] = useState("");
  const [schedule, setSchedule] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const live = useTeachLive(sessionId);

  // A link from the Portal opens that session, whatever was open before.
  useEffect(() => {
    if (openRequest) {
      setSessionId(openRequest.sessionId);
      setNote("");
    }
  }, [openRequest]);

  // Files the person dropped on the window: brokered by the host into tokens.
  useEffect(() => {
    const pending = onFilesDropped((dropped) => setFiles((current) => [...current, ...dropped]));
    return () => {
      void pending.then((off) => off());
    };
  }, []);

  const pick = () => {
    setError("");
    void teachPickFiles()
      .then((picked) => setFiles((current) => [...current, ...picked]))
      .catch((e: unknown) => setError(String(e)));
  };

  const start = () => {
    setBusy(true);
    setError("");
    const tokens = files.map((file) => file.token);
    void teachStart(name, description, tokens)
      .then((created) => {
        setSessionId(created.session_id);
        setFiles([]);
        // The first file travelled with the requirement; the rest are attached
        // to the session now, so nothing the person chose is dropped.
        const rest = tokens.slice(1);
        return rest.length > 0
          ? teachAttach(created.session_id, rest).then((attached) =>
              setNote(`Đã gửi thêm ${attached.length} tệp mẫu.`),
            )
          : undefined;
      })
      .catch((e: unknown) => setError(String(e)))
      .finally(() => setBusy(false));
  };

  const loadWorkers = () => {
    void teachWorkers()
      .then((rows) => {
        setWorkers(rows);
        setWorkerId((current) => current || (rows[0]?.worker_id ?? ""));
      })
      .catch((e: unknown) => setError(String(e)));
  };

  const activate = () => {
    if (!sessionId) return;
    setBusy(true);
    setError("");
    void teachActivate({
      sessionId,
      workerId,
      workflowName: live.state.name || name,
      schedule,
      // No schedule means run-on-demand, which is what `manual` is for; sending
      // `auto` with an empty schedule is a 422 the person cannot act on.
      scheduleMode: schedule.trim() ? "auto" : "manual",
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
            files={files}
            busy={busy}
            onName={setName}
            onDescription={setDescription}
            onPick={pick}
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
          <TeachDeviceSteps
            sessionId={sessionId}
            reloadTick={live.state.reloadTick}
            testReplays={live.state.testReplays}
          />
          <TeachActivateCard
            workers={workers}
            workerId={workerId}
            schedule={schedule}
            busy={busy}
            onLoadWorkers={loadWorkers}
            onWorker={setWorkerId}
            onSchedule={setSchedule}
            onActivate={activate}
            onReset={() => {
              setSessionId(null);
              setNote("");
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
