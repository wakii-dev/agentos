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
 * When the company sign-in has run out, the dialog asks for that first (#3301).
 */
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { FolderOpen } from "lucide-react";

import { Button, ErrorNote } from "@/components/ui";

import {
  type DeviceStatus, deviceJobPickFolder, deviceJobsWaiting, deviceStatus, onDeviceEvent,
} from "../ipc";
import {
  FOLDER_POINTS, type WaitingJob, describePickError, describeWaitingReason, readWaitingJobs, waitingAction,
} from "../machine";
import { CompanySignInAsk, type CompanySignInGate, useCompanySignIn } from "./CompanySignIn";

export const FOLDER_POLL_MS = 5_000;

const keyOf = (job: WaitingJob): string => `${job.job_id}:${job.degrade_reason ?? ""}`;

/** Can this machine open a folder dialog for a shift right now? */
const canPick = (status: DeviceStatus | null): boolean =>
  status !== null && status.local_runtime && status.linked && status.status === "active";

export function FolderPrompt() {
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
          choose(readWaitingJobs(payload).filter((row) => waitingAction(row).pickFolder));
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
  }, [able, choose]);

  if (!job || !able || asked !== jobId) return null;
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
  return <FolderDialog key={keyOf(job)} job={job} gate={gate} busy={busy} error={error.of === keyOf(job) ? error.text : ""} onPick={pick} onLater={notNow} />;
}

function FolderDialog({ job, gate, busy, error, onPick, onLater }: {
  job: WaitingJob;
  gate: CompanySignInGate;
  busy: boolean;
  error: string;
  onPick: () => void;
  onLater: () => void;
}) {
  const panel = useRef<HTMLDivElement | null>(null);
  const later = useRef(onLater);
  later.current = busy ? () => {} : onLater;
  const titleId = useId();
  const bodyId = useId();

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const buttons = () => [...(panel.current?.querySelectorAll<HTMLButtonElement>("button:not(:disabled)") ?? [])];
    // The panel, not a button: someone typing must not press one with the next space.
    panel.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (document.querySelector("[role=alertdialog]")) return;  // the forced update is on top
      if (e.key === "Escape") {
        e.preventDefault();
        return later.current();
      }
      if (e.key !== "Tab") return;
      const all = buttons();
      const at = all.indexOf(document.activeElement as HTMLButtonElement);
      e.preventDefault();
      all[e.shiftKey ? (at <= 0 ? all.length - 1 : at - 1) : (at + 1) % all.length]?.focus();
    };
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      before?.focus();
    };
  }, []);

  // Below the forced-update layer (z-50): an app that must update comes first.
  return createPortal(
    <div data-testid="folder-prompt" data-job-id={job.job_id} data-reason={job.degrade_reason ?? undefined}
      className="fixed inset-0 z-40 flex items-center justify-center bg-ink/40 p-4">
      <div ref={panel} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={bodyId}
        className="flex w-full max-w-md flex-col gap-3 rounded-2xl border border-line bg-card p-5 shadow-2xl focus:outline-none">
        <h2 id={titleId} className="flex items-center gap-2 text-lg font-semibold text-ink">
          <FolderOpen className="h-5 w-5 shrink-0" aria-hidden="true" />
          {gate.needed ? "Đăng nhập lại để chạy tiếp" : "Chọn thư mục để chạy tiếp"}
        </h2>
        <div id={bodyId} className="flex flex-col gap-2 text-sm">
          <p className="font-medium text-ink">
            {job.workflow_name ? `${job.workflow_name}: ` : ""}{describeWaitingReason(job)}.
          </p>
          {!gate.needed && (
            <ul className="flex list-disc flex-col gap-1 pl-5 text-muted">
              {FOLDER_POINTS.map((point) => <li key={point}>{point}</li>)}
            </ul>
          )}
        </div>
        {gate.needed ? (
          <CompanySignInAsk gate={gate}>
            <Button variant="ghost" data-testid="folder-prompt-later" onClick={onLater}>Để sau</Button>
          </CompanySignInAsk>
        ) : (
          <>
            {error && <ErrorNote message={error} />}
            <div className="flex justify-end gap-2 pt-2">
              <Button data-testid="folder-prompt-pick" disabled={busy} onClick={onPick}>Chọn thư mục</Button>
              <Button variant="ghost" data-testid="folder-prompt-later" disabled={busy} onClick={onLater}>Để sau</Button>
            </div>
          </>
        )}
      </div>
    </div>,
    document.body,
  );
}
