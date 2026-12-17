/**
 * "Máy này" — the machine as a tool surface (DE O-1, O-2, O-4).
 *
 * Four things a person does here:
 *
 * * **Liên kết máy này** — one button. The host mints the pairing invitation and
 *   redeems it with the device key, so there is no code to copy from the portal
 *   (a deep link from the portal lands in the same place).
 * * **Ghi thao tác** — record in a new tab of their own Chrome (opened on the
 *   start address when one is given). They sign in themselves; the recording
 *   keeps no password. A step counter follows `record_progress`.
 * * **Trang web Cowork được phép đọc** — the sites the person let Cowork read,
 *   each one revocable (`SiteGrantsSection`).
 * * **Ca làm đang chờ anh chị** — a shift stopped on this machine. Each row says
 *   why in words and offers what fixes THAT reason (`waitingAction`): "Tôi đã
 *   đăng nhập" for an OTP, "Chọn thư mục" for a step that needs a folder, the Portal's Thiết bị page for a missing folder grant,
 *   no retry at all for a reason the server would refuse to re-queue. The list
 *   stays after the notification is gone, because the notification is easy to
 *   miss.
 *
 * Everything it knows comes from the host: no token, no path, no URL of the
 * device channel.
 */
import { useCallback, useEffect, useState } from "react";
import { Laptop, Link2, Link2Off } from "lucide-react";

import { Badge, Button, Card, ErrorNote, Spinner } from "@/components/ui";

import {
  type DeviceNotice,
  type DeviceStatus,
  deviceJobPickFolder,
  deviceJobRetry,
  deviceJobsWaiting,
  deviceLink,
  deviceStatus,
  deviceUnlink,
  onDeviceEvent,
  onDeviceNotice,
  portalOpen,
} from "../ipc";
import {
  type WaitingAction,
  type WaitingJob,
  describeDevice,
  describeDeviceDetail,
  isOurs,
  describeLastError,
  describePickError,
  describeWaiting,
  isElsewhere,
  readWaitingJobs,
  waitingAction,
} from "../machine";
import type { RecordRequest } from "../recordRequest";
import { CompanySignInAsk, useCompanySignIn } from "./CompanySignIn";
import { ExtensionSetupCard } from "./ExtensionSetupCard";
import { QueueCard } from "./QueueCard";
import { RecordCard } from "./RecordCard";
import { SiteGrantsSection } from "./SiteGrantsSection";
import { useRecording } from "./useRecording";

/** A step waiting for a folder never reaches this machine, so no notice announces it. */
const WAITING_REFRESH_MS = 15_000;

/**
 * `request` is a teach step's recording request (R-4), held by the app so it
 * survives this tab not being mounted when the link arrived.
 */
export function MachinePanel({ request = null, onRequestDone = () => {}, onOpenRun }: {
  request?: RecordRequest | null;
  onRequestDone?: () => void;
  /** R-16: watch the waiting job's shift live. */
  onOpenRun?: (runId: string) => void;
} = {}) {
  const [status, setStatus] = useState<DeviceStatus | null>(null);
  const [waiting, setWaiting] = useState<WaitingJob[]>([]);
  const [notice, setNotice] = useState<DeviceNotice | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const gate = useCompanySignIn();
  const rec = useRecording({ setBusy, setError, setNote, request, onRequestDone });

  const refreshWaiting = useCallback(() => {
    void deviceJobsWaiting()
      .then((payload) => setWaiting(readWaitingJobs(payload)))
      .catch(() => {});  // asked again shortly; the rows already shown stay
  }, []);

  useEffect(() => {
    void deviceStatus().then(setStatus).catch((e: unknown) => setError(String(e)));
    refreshWaiting();
    const timer = window.setInterval(refreshWaiting, WAITING_REFRESH_MS);
    const unlisten = [onDeviceEvent(setStatus), onDeviceNotice((next) => {
      setNotice(next);
      refreshWaiting();
    })];
    return () => {
      window.clearInterval(timer);
      // Each listener is detached on unmount; a second mount would otherwise
      // double every status update.
      for (const pending of unlisten) {
        void pending.then((off) => off());
      }
    };
  }, [refreshWaiting]);

  const run = (work: Promise<unknown>, done?: () => void) => {
    setBusy(true);
    setError("");
    void work
      .then(() => done?.())
      .catch((e: unknown) => setError(describePickError(e)))
      .finally(() => setBusy(false));
  };

  const link = () => run(deviceLink().then(setStatus));
  const unlink = () => run(deviceUnlink().then(setStatus));

  const resumed = (jobId: string) => {
    setNotice((current) => (current?.job_id === jobId ? null : current));
    setWaiting((current) => current.filter((job) => job.job_id !== jobId));
    setNote("Đã báo hệ thống chạy tiếp ca làm.");
  };
  const resume = (jobId: string) => run(deviceJobRetry(jobId), () => resumed(jobId));
  /** The dialog closed without a folder leaves the shift waiting, as it was. */
  const pickFolder = (jobId: string) =>
    run(gate.check()
      .then((again) => !again && deviceJobPickFolder(jobId))
      .then((chosen) => { if (chosen) resumed(jobId); }));

  /** The buttons of one waiting row (or of the notice when no row is listed yet). */
  const actions = (jobId: string, action: WaitingAction, testid: string) => (
    <>
      {action.portal && (
        <Button variant="ghost" className="px-3 py-1 text-xs" data-testid={`${testid}-portal`}
          onClick={() => void portalOpen(action.portal?.path ?? "/").catch((e: unknown) => setError(String(e)))}>
          {action.portal.label}
        </Button>
      )}
      {action.pickFolder && (
        <Button className="px-3 py-1 text-xs" data-testid={`${testid}-folder`} disabled={busy} onClick={() => pickFolder(jobId)}>
          {action.pickFolder}
        </Button>
      )}
      {action.resume && (
        <Button className="px-3 py-1 text-xs" data-testid={testid} disabled={busy} onClick={() => resume(jobId)}>
          {action.resume}
        </Button>
      )}
    </>
  );

  if (!status) {
    return (
      <Card>
        <Spinner label="Đang kiểm tra máy này…" />
      </Card>
    );
  }

  return (
    <div className="flex flex-col gap-4" data-testid="machine-panel">
      <Card>
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <div className="grid h-10 w-10 place-items-center rounded-xl bg-accent/10 text-accent">
              <Laptop className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <p className="text-sm font-semibold text-ink" data-testid="device-headline">
                {describeDevice(status)}
              </p>
              <p className="mt-0.5 text-xs text-muted" data-testid="device-detail">
                {describeDeviceDetail(status)}
              </p>
            </div>
          </div>
          {/* The shared Badge takes className + children only, so the test hook
              lives on a wrapper rather than by widening a ui-v2 component. */}
          <span data-testid="device-online">
            <Badge
              className={status.online ? "bg-status-ok-bg text-status-ok" : "bg-card-2 text-muted"}
            >
              {status.online ? "Đang kết nối" : "Ngoại tuyến"}
            </Badge>
          </span>
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          {isOurs(status) ? (
            <Button variant="ghost" data-testid="device-unlink" disabled={busy} onClick={unlink}>
              <Link2Off className="h-4 w-4" aria-hidden="true" />Huỷ liên kết
            </Button>
          ) : (
            <Button data-testid="device-link" disabled={busy} onClick={link}>
              <Link2 className="h-4 w-4" aria-hidden="true" />Liên kết máy này
            </Button>
          )}
        </div>
        {status.last_error && (
          <p className="mt-3 text-xs text-status-warn" data-testid="device-last-error">
            Lần kết nối gần nhất lỗi: {describeLastError(status.last_error)}
          </p>
        )}
      </Card>

      {/* What the machine is doing and what waits for its browser; empty ⇒ not drawn. */}
      {isOurs(status) && (
        <QueueCard
          onError={setError}
          onContinued={(jobId) =>
            setNotice((current) => (current?.job_id === jobId ? null : current))
          }
        />
      )}

      {/* Gone by itself once the loaded extension connects (extension = true). */}
      {status.local_runtime && !status.extension && <ExtensionSetupCard />}
      {isOurs(status) && status.local_runtime && (
        <RecordCard rec={rec} busy={busy} request={request} onDismiss={onRequestDone} />
      )}
      {/* Right under the action the person just took — not below the waiting list,
          where a refused start used to be invisible. */}
      {note && (
        <p className="text-xs text-muted" data-testid="machine-note" role="status">
          {note}
        </p>
      )}
      {error && <ErrorNote message={error} />}
      {gate.needed && <Card><CompanySignInAsk gate={gate} /></Card>}

      {(notice || waiting.length > 0) && (
        <Card data-testid="waiting-card">
          <h3 className="text-sm font-semibold text-ink">Ca làm đang chờ anh chị</h3>
          {notice && (
            <p className="mt-1 text-sm text-ink" data-testid="device-notice">
              {notice.text}
            </p>
          )}
          <ul className="mt-3 flex flex-col gap-2">
            {waiting.map((job) => {
              const action = waitingAction(job, isElsewhere(job, status.device_id));
              return (
                <li
                  key={job.job_id}
                  data-testid={`waiting-${job.job_id}`}
                  className="flex flex-col gap-2 rounded-xl border border-line bg-card-2 px-3 py-2"
                >
                  <span className="text-xs font-medium text-ink">{describeWaiting(job, status.name)}</span>
                  {action.hint && (
                    <span className="text-xs text-muted" data-testid={`waiting-hint-${job.job_id}`}>{action.hint}</span>
                  )}
                  <div className="flex flex-wrap justify-end gap-2">
                    {job.run_id && onOpenRun && (
                      <Button variant="ghost" className="px-3 py-1 text-xs" data-testid={`waiting-run-${job.job_id}`}
                        onClick={() => onOpenRun(job.run_id as string)}>
                        Xem lượt chạy
                      </Button>
                    )}
                    {actions(job.job_id, action, `waiting-retry-${job.job_id}`)}
                  </div>
                </li>
              );
            })}
          </ul>
          {/* A job still stopped on a code is RUNNING, not parked: "Tôi đã nhập
              xong" is on its row in "Việc trên máy này", and a retry now would be
              refused. The retry button is for a shift that has been parked. */}
          {notice && waiting.length === 0 && notice.reason !== "manual_input_waiting" && (
            <div className="mt-3 flex flex-wrap gap-2">
              {actions(notice.job_id, waitingAction({ job_id: notice.job_id, degrade_reason: notice.reason }), "notice-retry")}
            </div>
          )}
        </Card>
      )}

      {/* R-5: the sites Cowork may read, each one revocable here. */}
      <SiteGrantsSection />
    </div>
  );
}
