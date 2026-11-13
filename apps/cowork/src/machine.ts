/**
 * What this machine's state means to a person.
 *
 * Pure, and separate from the panel for the same reason `teach.ts` is: the host
 * reports facts (`linked`, `status`, `online`), and turning those into one
 * sentence someone can act on is a decision worth testing on its own.
 */
import type { DeviceStatus } from "./ipc";

/** One shift waiting for this person, as `GET /devices/jobs/waiting` returns it. */
export type WaitingJob = {
  readonly job_id: string;
  readonly kind?: string;
  readonly degrade_reason?: string | null;
  readonly step_id?: string | null;
  /** The shift this job belongs to — opens it in "Lượt chạy" (R-16). */
  readonly run_id?: string | null;
};

/**
 * Reads the waiting list.
 *
 * Accepts both `{items:[…]}` and a bare array because the route is the server's
 * to shape; a row with no `job_id` is dropped rather than rendered as a button
 * that cannot resume anything.
 */
export function readWaitingJobs(payload: unknown): WaitingJob[] {
  const items = Array.isArray(payload)
    ? payload
    : ((payload as { items?: unknown } | null)?.items ?? []);
  if (!Array.isArray(items)) {
    return [];
  }
  return items.flatMap((item) => {
    const job = item as Record<string, unknown>;
    if (typeof job.job_id !== "string" || job.job_id.length === 0) {
      return [];
    }
    return [
      {
        job_id: job.job_id,
        kind: typeof job.kind === "string" ? job.kind : undefined,
        degrade_reason: typeof job.degrade_reason === "string" ? job.degrade_reason : null,
        step_id: typeof job.step_id === "string" ? job.step_id : null,
        run_id: typeof job.run_id === "string" && job.run_id ? job.run_id : null,
      },
    ];
  });
}

/**
 * What the person is told about this machine.
 *
 * `status` is the server's view and `online` is the channel's, so the two are
 * reported together: a machine can be approved and offline (the app is closed),
 * which is the "chờ khi tôi mở máy" case and not a fault.
 */
export function describeDevice(status: DeviceStatus | null): string {
  if (!status) return "Đang kiểm tra máy này…";
  if (!status.linked) return "Máy này chưa được liên kết";
  if (status.status === "pending") return "Đang chờ quản trị duyệt máy này";
  if (status.status === "revoked") return "Máy này đã bị thu hồi";
  if (status.status === "expired") return "Liên kết máy này đã hết hạn";
  return status.online ? "Đã liên kết · đang kết nối" : "Đã liên kết · chưa kết nối";
}

/** Why a shift stopped, in the person's words. Keyed by `degrade_reason`. */
const WAITING_TEXT: Record<string, string> = {
  login_required: "Cần anh chị đăng nhập rồi chạy tiếp",
  grant_missing: "Cần cấp quyền thư mục cho máy",
  device_revoked: "Máy đã bị thu hồi",
  approval_timeout: "Quá hạn chờ duyệt",
};

export function describeWaiting(job: WaitingJob): string {
  const why = WAITING_TEXT[job.degrade_reason ?? ""] ?? "Đang chờ máy này";
  return job.step_id ? `${why} · bước ${job.step_id}` : why;
}

/** The one line under the headline: which machine, and what it is attached to. */
export function describeDeviceDetail(status: DeviceStatus): string {
  const parts = [
    status.device_id ? `Mã máy ${status.device_id}` : "",
    status.extension ? "đã nối tiện ích trình duyệt" : "chưa nối tiện ích trình duyệt",
    status.jobs_in_flight > 0 ? `đang chạy ${status.jobs_in_flight} việc` : "",
  ].filter((part) => part.length > 0);
  return parts.join(" · ");
}

/**
 * The owner a machine recording is filed under.
 *
 * `skill_recordings` needs either a published `skill_id` or the provisional
 * pair `source_key` + `team_session_id` (`chk_skill_recordings_owner`). "Ghi
 * thao tác" has no skill — the person records first and attaches afterwards —
 * so the pair is what the save sends, and both halves have to be stable enough
 * that saving twice versions up instead of colliding on
 * `idx_skill_recordings_draft_source_version`.
 *
 * * `session` is the id the extension minted for this capture, so each
 *   recording session is its own row rather than a new version of an unrelated
 *   one. Falling back to a time-based id keeps two captures apart when the
 *   extension reports none.
 * * `source` is the host of the portal that was recorded, which is what the
 *   recording is *of* — the same role `source_key` plays everywhere else it
 *   stands in for a skill that does not exist yet.
 *
 * A URL that will not parse degrades to `unknown-portal` rather than throwing:
 * losing the steps over a label would be the worse failure.
 */
export function readRecordingSession(
  payload: unknown,
  startUrl: string,
): { session: string; source: string } {
  const reported =
    payload && typeof payload === "object"
      ? (payload as { recording?: unknown }).recording
      : undefined;
  const session =
    typeof reported === "string" && reported.trim()
      ? reported.trim()
      : `dev-rec-${Date.now()}`;
  let source = "unknown-portal";
  try {
    source = new URL(startUrl).host || source;
  } catch {
    // Not a URL we can read — keep the placeholder.
  }
  return { session, source };
}

/**
 * Whether `record_start` really started a recording.
 *
 * The host only resolves on `{status:"started"}` and rejects everything else,
 * but the panel checks again: entering the red "Dừng ghi" state on any other
 * reply is exactly the bug where the button said "recording" while Chrome did
 * nothing. Fail-loud — the caller turns `false` into an error under the card.
 */
export function isRecordingStarted(payload: unknown): boolean {
  return (
    !!payload &&
    typeof payload === "object" &&
    (payload as { status?: unknown }).status === "started"
  );
}

/**
 * What the person is told once the new tab is open.
 *
 * Both cases record in a NEW tab (OQ-1): with a start address the tab already
 * shows it; without one the tab is blank and they type it. The address shown is
 * the one the extension reports opening, falling back to what was typed.
 */
export function describeRecordStart(payload: unknown, startUrl: string): string {
  const typed = startUrl.trim();
  if (!typed) {
    return "Trình duyệt đã mở một tab mới — gõ địa chỉ trang cần làm, rồi làm như thường. Bấm “Dừng ghi” khi xong.";
  }
  const reported = (payload as { url?: unknown } | null)?.url;
  const opened =
    typeof reported === "string" && /^https?:\/\//.test(reported) ? reported : typed;
  return `Đã mở ${opened} trong tab mới của trình duyệt. Làm như thường rồi bấm “Dừng ghi”.`;
}

/** The kind of a recorded step, in the person's words; unknown kinds say nothing. */
const ACTION_TEXT: Record<string, string> = {
  navigate: "mở trang",
  click: "bấm",
  fill: "nhập ô",
  type: "nhập ô",
  select: "chọn",
  check: "đánh dấu",
  uncheck: "bỏ đánh dấu",
  press: "nhấn phím",
  upload: "tải tệp lên",
  download: "tải tệp về",
  wait: "chờ trang",
};

/**
 * "Đã ghi N bước" while recording, plus the latest step when its kind is known.
 * A payload that does not carry a step count reads as zero rather than throwing.
 */
export function describeRecordProgress(progress: {
  steps?: unknown;
  last_action?: unknown;
} | null): string {
  const steps =
    typeof progress?.steps === "number" && Number.isFinite(progress.steps) && progress.steps > 0
      ? Math.floor(progress.steps)
      : 0;
  const last =
    typeof progress?.last_action === "string" ? ACTION_TEXT[progress.last_action] : undefined;
  return last && steps > 0 ? `Đã ghi ${steps} bước · vừa ${last}` : `Đã ghi ${steps} bước`;
}

/** Why a recording ended before "Dừng ghi", keyed by the host's stop `notice`. */
const ENDED_EARLY_TEXT: Record<string, string> = {
  canceled_by_user: "Anh chị đã huỷ ghi trên trình duyệt",
  tab_closed: "Tab đang ghi đã bị đóng",
};

/**
 * The note for a recording that Chrome cut short but whose steps were kept
 * (R-5). `null` when the stop was a normal one. An unknown notice code still
 * says "ended early" — the code itself is never shown.
 */
export function describeRecordEndedEarly(notice: unknown, steps: number): string | null {
  if (typeof notice !== "string" || !notice) return null;
  const why = ENDED_EARLY_TEXT[notice] ?? "Phiên ghi đã dừng sớm";
  return `${why}, nhưng ${steps} bước đã ghi vẫn được giữ lại.`;
}
