/**
 * "Chọn thư mục" in front of the person, whichever tab is open (#3300).
 *
 * A listing step that waits for a folder never reaches this machine, so no notice
 * announces it: this asks the server for the waiting work itself, also right after
 * the app opens. The same list and the same button stay in "Máy này", which is
 * where "Để sau" leaves the work.
 *
 * One dialog at a time, and the open one is never swapped under the person's hand.
 * "Để sau" holds for that job AND reason; after a folder was chosen the server is
 * believed again, so one that turns out unreadable is asked about once more. Only a
 * linked, approved desktop host is asked: nowhere else can a folder be chosen.
 * A run started on another machine of the person is asked about THERE (#3325); the
 * other machines only list it in "Máy này".
 * When the company sign-in has run out, the dialog asks for that first (#3301).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { FolderOpen } from "lucide-react";

import { Button, ErrorNote } from "@/components/ui";

import {
  type DeviceStatus, deviceJobPickFolder, deviceJobsWaiting, deviceStatus, onDeviceEvent,
} from "../ipc";
import {
  FOLDER_POINTS, type WaitingJob, describePickError, describeWaitingReason, isElsewhere, isOurs, readWaitingJobs,
  waitingAction,
} from "../machine";
import { PromptDialog } from "./PromptDialog";
import { CompanySignInAsk, type CompanySignInGate, useCompanySignIn } from "./CompanySignIn";

export const FOLDER_POLL_MS = 5_000;

const keyOf = (job: WaitingJob): string => `${job.job_id}:${job.degrade_reason ?? ""}`;

/** Can this machine open a folder dialog for a shift right now? */
const canPick = (status: DeviceStatus | null): boolean =>
  status !== null && status.local_runtime && isOurs(status) && status.status === "active";

export function FolderPrompt({ hold = false }: { /** Another question is open. */ hold?: boolean } = {}) {
  const [device, setDevice] = useState<DeviceStatus | null>(null);
  const [job, setJob] = useState<WaitingJob | null>(null);
  const [busy, setBusy] = useState(false);
  /** Of the job it is about: the next question must not open with it. */
  const [error, setError] = useState({ of: "", text: "" });
  const waiting = useRef<readonly WaitingJob[]>([]);
  const later = useRef(new Set<string>());
  /** Bumped when a folder was chosen: a list asked for before that is out of date. */
  const epoch = useRef(0);
  const picking = useRef(false);
  const able = canPick(device);
  const here = device?.device_id;
  const gate = useCompanySignIn();
  /** The job whose company sign-in was asked about; its dialog waits for the answer. */
  const [asked, setAsked] = useState("");
  const jobId = job?.job_id ?? "";
  const { check } = gate;
  useEffect(() => {
    if (!jobId) return;
    let live = true;
    void check().then(() => { if (live) setAsked(jobId); });
    return () => { live = false; };
  }, [jobId, check]);

  useEffect(() => {
    void deviceStatus().then(setDevice).catch(() => {});
    const events = onDeviceEvent(setDevice);
    return () => void events.then((off) => off());
  }, []);

  const choose = useCallback((rows: readonly WaitingJob[]) => {
    waiting.current = rows;
    setJob((open) =>
      (open && rows.find((row) => keyOf(row) === keyOf(open)))
        ?? rows.find((row) => !later.current.has(keyOf(row))) ?? null);
  }, []);

  useEffect(() => {
    if (!able) return setJob(null);
    let live = true;
    const refresh = () => {
      if (document.hidden) return;
      const asked = epoch.current;
      void deviceStatus().then((now) => { if (live) setDevice(now); }).catch(() => {});  // an unlink sends no event
      void deviceJobsWaiting()
        .then((payload) => {
          if (!live || picking.current || asked !== epoch.current) return;
          choose(readWaitingJobs(payload).filter((row) => waitingAction(row).pickFolder && !isElsewhere(row, here)));
        })
        .catch(() => {});  // offline: asked again shortly
    };
    refresh();
    const timer = window.setInterval(refresh, FOLDER_POLL_MS);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      live = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [able, choose, here]);

  if (!job || !able || hold || asked !== jobId) return null;
  /** This one is dealt with: the next one waiting, if any. */
  const next = () => {
    const rest = waiting.current.filter((row) => row.job_id !== job.job_id);
    waiting.current = rest;
    setJob(rest.find((row) => !later.current.has(keyOf(row))) ?? null);
  };
  const pick = () => {
    picking.current = true;
    setBusy(true);
    setError({ of: "", text: "" });
    // Asked again: the dialog may have been open for hours.
    void gate.check()
      .then((again) => !again && deviceJobPickFolder(job.job_id))
      .then((chosen) => {
        if (!chosen) return;  // closed without a folder: still asked
        epoch.current += 1;
        next();
      })
      .catch((e: unknown) => setError({ of: keyOf(job), text: describePickError(e) }))
      .finally(() => {
        picking.current = false;
        setBusy(false);
      });
  };
  const notNow = () => {
    if (gate.busy) gate.cancel();
    later.current.add(keyOf(job));
    next();
  };
  return <FolderDialog key={keyOf(job)} job={job} here={device?.name} gate={gate} busy={busy} error={error.of === keyOf(job) ? error.text : ""} onPick={pick} onLater={notNow} />;
}

function FolderDialog({ job, here, gate, busy, error, onPick, onLater }: {
  job: WaitingJob;
  here?: string;
  gate: CompanySignInGate;
  busy: boolean;
  error: string;
  onPick: () => void;
  onLater: () => void;
}) {
  return (
    <PromptDialog testid="folder-prompt" data={{ "data-job-id": job.job_id, "data-reason": job.degrade_reason ?? undefined }}
      icon={<FolderOpen className="h-5 w-5 shrink-0" aria-hidden="true" />}
      title={gate.needed ? "Đăng nhập lại để chạy tiếp" : "Chọn thư mục để chạy tiếp"}
      onLater={busy ? undefined : onLater}>
      <p className="font-medium text-ink">
        {job.workflow_name ? `${job.workflow_name}: ` : ""}{describeWaitingReason(job, here)}.
      </p>
      {job.step_name && <p className="text-ink">Bước: {job.step_name}</p>}
      {gate.needed ? (
        <CompanySignInAsk gate={gate}>
          <Button variant="ghost" data-testid="folder-prompt-later" onClick={onLater}>Để sau</Button>
        </CompanySignInAsk>
      ) : (
        <>
          <ul className="flex list-disc flex-col gap-1 pl-5 text-muted">
            {FOLDER_POINTS.map((point) => <li key={point}>{point}</li>)}
          </ul>
          {error && <ErrorNote message={error} />}
          <div className="flex justify-end gap-2 pt-2">
            <Button data-testid="folder-prompt-pick" disabled={busy} onClick={onPick}>Chọn thư mục</Button>
            <Button variant="ghost" data-testid="folder-prompt-later" disabled={busy} onClick={onLater}>Để sau</Button>
          </div>
        </>
      )}
    </PromptDialog>
  );
}
