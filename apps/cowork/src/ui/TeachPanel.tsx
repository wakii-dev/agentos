/**
 * "Dạy việc" from Cowork (TB O-1) — the same conversation the portal uses.
 *
 * No second teaching path: the session is created with
 * `POST /teach/from-requirement`, every turn streams back from
 * `POST /teach/{id}/chat`, files are attached with `POST /uploads`, and
 * activation goes to `POST /teach/{id}/activate` — the route that makes the
 * owning digital worker mandatory (ADR-0058), which is why the owner picker is
 * part of the form rather than an afterthought.
 *
 * The host does what only it can: it holds the bearer (so it opens the stream)
 * and it can read the disk (so a file the person *chose* becomes a multipart
 * part). This view never sees a path and never sees a token — it passes ids.
 * The frame grammar lives in `../teach`, one parser for the surface.
 */
import { useEffect, useRef, useState } from "react";
import { Send } from "lucide-react";

import { Badge, Button, Card, ErrorNote, Field, TextInput } from "@/components/ui";

import {
  type OfferedFile,
  type TeachSession,
  type TeachWorker,
  onFilesDropped,
  onStreamChunk,
  onStreamEnd,
  teachActivate,
  teachAttach,
  teachPickFiles,
  teachSend,
  teachStart,
  teachWorkers,
} from "../ipc";
import { type TeachLine, appendFrame, readTeachFrame } from "../teach";
import { TeachActivateCard, TeachStartCard } from "./TeachForms";

export function TeachPanel() {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [files, setFiles] = useState<OfferedFile[]>([]);
  const [session, setSession] = useState<TeachSession | null>(null);
  const [lines, setLines] = useState<TeachLine[]>([]);
  const [message, setMessage] = useState("");
  const [workers, setWorkers] = useState<TeachWorker[]>([]);
  const [workerId, setWorkerId] = useState("");
  const [schedule, setSchedule] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const stream = useRef<string>("");

  // Files the person dropped on the window: brokered by the host into tokens.
  useEffect(() => {
    const pending = onFilesDropped((dropped) => setFiles((current) => [...current, ...dropped]));
    return () => {
      void pending.then((off) => off());
    };
  }, []);

  // One subscription for the panel: the host relays a turn's frames as text,
  // correlated by the handle's stream id.
  useEffect(() => {
    const chunk = onStreamChunk((event) => {
      if (event.stream_id !== stream.current) {
        return;
      }
      const frame = readTeachFrame(event.text);
      if (!frame) {
        return;
      }
      if (frame.kind === "error" && frame.text) {
        setError(frame.text);
        return;
      }
      setLines((current) => appendFrame(current, frame));
    });
    const end = onStreamEnd((event) => {
      if (event.stream_id !== stream.current) {
        return;
      }
      stream.current = "";
      setBusy(false);
      if (event.error) {
        setError(event.error);
      }
    });
    return () => {
      void chunk.then((off) => off());
      void end.then((off) => off());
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
        setSession(created);
        setLines([{ who: "me", text: description || name }]);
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

  const send = () => {
    if (!session || !message.trim()) {
      return;
    }
    const text = message.trim();
    setBusy(true);
    setError("");
    setMessage("");
    setLines((current) => [...current, { who: "me", text }]);
    void teachSend(session.session_id, text)
      .then((handle) => {
        stream.current = handle.stream_id;
      })
      .catch((e: unknown) => {
        setError(String(e));
        setBusy(false);
      });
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
    if (!session) {
      return;
    }
    setBusy(true);
    setError("");
    void teachActivate({
      sessionId: session.session_id,
      workerId,
      workflowName: session.name || name,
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
    <div className="flex flex-col gap-4" data-testid="teach-panel">
      {!session ? (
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
      ) : (
        <>
          <Card>
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-ink" data-testid="teach-session-name">
                {session.name || name}
              </h3>
              <span data-testid="teach-analyze-status">
                <Badge className="bg-card-2 text-muted">{session.analyze_status}</Badge>
              </span>
            </div>
            <ul
              className="mt-3 flex max-h-64 flex-col gap-2 overflow-y-auto"
              data-testid="teach-lines"
            >
              {lines.map((line, index) => (
                <li
                  key={`${line.who}-${index}`}
                  data-testid={`teach-line-${line.who}`}
                  className={
                    line.who === "me"
                      ? "self-end rounded-xl bg-accent/10 px-3 py-2 text-sm text-ink"
                      : "rounded-xl bg-card-2 px-3 py-2 text-sm text-ink"
                  }
                >
                  {line.text}
                </li>
              ))}
            </ul>
            <div className="mt-3 flex items-end gap-2">
              <Field label="Nói thêm cho rõ" id="teach-message">
                <TextInput
                  id="teach-message"
                  data-testid="teach-message"
                  value={message}
                  onChange={(event) => setMessage(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") {
                      send();
                    }
                  }}
                />
              </Field>
              <Button data-testid="teach-send" disabled={busy} onClick={send}>
                <Send className="h-4 w-4" aria-hidden="true" />Gửi
              </Button>
            </div>
          </Card>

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
              setSession(null);
              setLines([]);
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
      {error && <ErrorNote message={error} />}
    </div>
  );
}
