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
