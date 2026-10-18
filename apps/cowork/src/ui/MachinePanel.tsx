/**
 * "Máy này" — the machine as a tool surface (DE O-1, O-2, O-4).
 *
 * Three things a person does here:
 *
 * * **Liên kết máy này** — one button. The host mints the pairing invitation and
 *   redeems it with the device key, so there is no code to copy from the portal
 *   (a deep link from the portal lands in the same place).
 * * **Ghi thao tác** — record in their own browser tab. They sign in
 *   themselves; the recording keeps no password.
 * * **Tôi đã đăng nhập** — resume a shift that stopped for an OTP. The button
 *   appears when the host raises a notice, and stays available in the waiting
 *   list after the notification is gone, because the notification is easy to
 *   miss.
 *
 * Everything it knows comes from the host: no token, no path, no URL of the
 * device channel.
 */
import { useCallback, useEffect, useState } from "react";
import { Laptop, Link2, Link2Off, Play, Square } from "lucide-react";

import { Badge, Button, Card, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";

import {
  type DeviceNotice,
  type DeviceStatus,
  deviceJobRetry,
  deviceJobsWaiting,
  deviceLink,
  deviceStatus,
  deviceUnlink,
  onDeviceEvent,
  onDeviceNotice,
  recordStart,
  recordStop,
  recordSave,
} from "../ipc";
import {
  type WaitingJob,
  describeDevice,
  describeDeviceDetail,
  describeWaiting,
  readRecordingSession,
  readWaitingJobs,
} from "../machine";

export function MachinePanel() {
  const [status, setStatus] = useState<DeviceStatus | null>(null);
  const [waiting, setWaiting] = useState<WaitingJob[]>([]);
  const [notice, setNotice] = useState<DeviceNotice | null>(null);
  const [startUrl, setStartUrl] = useState("");
  const [recording, setRecording] = useState(false);
  // The recording session this capture belongs to, kept so the save has a
  // stable owner: the steps have no skill yet (the person records first and
  // attaches afterwards), so they are stored as a *provisional* recording keyed
  // by `source_key` + `team_session_id` — the pair `chk_skill_recordings_owner`
  // accepts when `skill_id` is NULL. `session` is the id the extension minted
  // for this capture; `source` is the portal it was recorded on.
  const [session, setSession] = useState<{ session: string; source: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");

  const refreshWaiting = useCallback(() => {
    void deviceJobsWaiting()
      .then((payload) => setWaiting(readWaitingJobs(payload)))
      .catch(() => setWaiting([]));
  }, []);

  useEffect(() => {
    void deviceStatus().then(setStatus).catch((e: unknown) => setError(String(e)));
    refreshWaiting();
    const unlisten = [onDeviceEvent(setStatus), onDeviceNotice((next) => {
      setNotice(next);
      refreshWaiting();
    })];
    return () => {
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
      .catch((e: unknown) => setError(String(e)))
      .finally(() => setBusy(false));
  };

  const link = () => run(deviceLink().then(setStatus));
  const unlink = () => run(deviceUnlink().then(setStatus));

  const beginRecording = () =>
    run(
      // Blank means "record the tab I am already on" — what the field label
      // promises — so nothing is sent rather than an empty string the host
      // would have to refuse.
      recordStart(startUrl.trim() || undefined).then((payload) => {
        setSession(readRecordingSession(payload, startUrl));
      }),
      () => {
        setRecording(true);
        setNote("Đang ghi thao tác trong tab của anh chị. Bấm “Dừng ghi” khi xong.");
      },
    );

  const endRecording = () => {
    setBusy(true);
    setError("");
    void recordStop()
      .then(async (result) => {
        const answer = result as { status?: string; steps?: unknown[]; notice?: string };
        setRecording(false);
        if (answer.status === "login_required") {
          setNote(answer.notice ?? "Cần đăng nhập rồi ghi lại.");
          return;
        }
        const steps = Array.isArray(answer.steps) ? answer.steps : [];
        // Save here rather than asking the person to re-do it on the Portal:
        // the steps only exist on this machine, so a note that sent them
        // elsewhere would quietly lose the recording they just made.
        const owner = session ?? readRecordingSession(null, startUrl);
        const saved = (await recordSave({
          steps,
          sourceKey: owner.source,
          teamSessionId: owner.session,
          name: `Ghi trên máy — ${owner.source}`,
        })) as { recording_id?: string; version?: number };
        setSession(null);
        setNote(
          `Đã ghi ${steps.length} bước và lưu thành bản ghi ${saved.recording_id ?? ""}`.trim() +
            ". Mở Recording studio trên Portal để gắn vào một kỹ năng.",
        );
      })
      .catch((e: unknown) => {
        setRecording(false);
        setError(String(e));
      })
      .finally(() => setBusy(false));
  };

  const resume = (jobId: string) =>
    run(deviceJobRetry(jobId), () => {
      setNotice((current) => (current?.job_id === jobId ? null : current));
      setWaiting((current) => current.filter((job) => job.job_id !== jobId));
      setNote("Đã báo hệ thống chạy tiếp ca làm.");
    });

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
          {status.linked ? (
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
            Lần kết nối gần nhất lỗi: {status.last_error}
          </p>
        )}
      </Card>

      {status.linked && status.local_runtime && (
        <Card>
          <h3 className="text-sm font-semibold text-ink">Ghi thao tác trên máy</h3>
          <p className="mt-1 text-xs text-muted">
            Mở đúng trang cần làm, bấm “Bắt đầu ghi”, làm một lượt như thường (kể cả nhập OTP) rồi
            bấm “Dừng ghi”. Mật khẩu và OTP không được lưu lại.
          </p>
          <div className="mt-3 flex flex-col gap-3">
            <Field label="Trang bắt đầu (không bắt buộc)" id="record-start-url">
              <TextInput
                id="record-start-url"
                data-testid="record-start-url"
                placeholder="https://hoadondientu.gdt.gov.vn/"
                value={startUrl}
                onChange={(event) => setStartUrl(event.target.value)}
              />
            </Field>
            {recording ? (
              <Button variant="danger" data-testid="record-stop" disabled={busy} onClick={endRecording}>
                <Square className="h-4 w-4" aria-hidden="true" />Dừng ghi
              </Button>
            ) : (
              <Button data-testid="record-start" disabled={busy} onClick={beginRecording}>
                <Play className="h-4 w-4" aria-hidden="true" />Bắt đầu ghi
              </Button>
            )}
          </div>
        </Card>
      )}

      {(notice || waiting.length > 0) && (
        <Card data-testid="waiting-card">
          <h3 className="text-sm font-semibold text-ink">Ca làm đang chờ anh chị</h3>
          {notice && (
            <p className="mt-1 text-sm text-ink" data-testid="device-notice">
              {notice.text}
            </p>
          )}
          <ul className="mt-3 flex flex-col gap-2">
            {waiting.map((job) => (
              <li
                key={job.job_id}
                data-testid={`waiting-${job.job_id}`}
                className="flex items-center justify-between gap-3 rounded-xl border border-line bg-card-2 px-3 py-2"
              >
                <span className="text-xs text-muted">{describeWaiting(job)}</span>
                <Button
                  className="px-3 py-1 text-xs"
                  data-testid={`waiting-retry-${job.job_id}`}
                  disabled={busy}
                  onClick={() => resume(job.job_id)}
                >
                  Tôi đã đăng nhập
                </Button>
              </li>
            ))}
          </ul>
          {notice && waiting.length === 0 && (
            <Button
              className="mt-3 px-3 py-1 text-xs"
              data-testid="notice-retry"
              disabled={busy}
              onClick={() => resume(notice.job_id)}
            >
              Tôi đã đăng nhập
            </Button>
          )}
        </Card>
      )}

      {note && (
        <p className="text-xs text-muted" data-testid="machine-note" role="status">
          {note}
        </p>
      )}
      {error && <ErrorNote message={error} />}
    </div>
  );
}
