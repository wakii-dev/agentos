/**
 * What this machine's state means to a person.
 *
 * Pure, and separate from the panel for the same reason `teach.ts` is: the host
 * reports facts (`linked`, `status`, `online`), and turning those into one
 * sentence someone can act on is a decision worth testing on its own.
 */
import type { DeviceStatus, QueueItem } from "./ipc";

/** One shift waiting for this person, as `GET /devices/jobs/waiting` returns it. */
export type WaitingJob = {
  readonly job_id: string;
  readonly kind?: string;
  readonly degrade_reason?: string | null;
  readonly step_id?: string | null;
  /** The shift this job belongs to — opens it in "Lượt chạy" (R-16). */
  readonly run_id?: string | null;
  /** The process, as the person knows it; an older server does not send it. */
  readonly workflow_name?: string | null;
  /** What the step does, by its name; never its id. */
  readonly step_name?: string | null;
  /** The machine the step is for; null = any machine of the person (#3325). */
  readonly device_id?: string | null;
  readonly device_name?: string | null;
  readonly device_online?: boolean;
  readonly created_at?: string | null;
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
        workflow_name: typeof job.workflow_name === "string" && job.workflow_name ? job.workflow_name : null,
        step_name: typeof job.step_name === "string" && job.step_name ? job.step_name : null,
        device_id: typeof job.device_id === "string" && job.device_id ? job.device_id : null,
        device_name: typeof job.device_name === "string" && job.device_name ? job.device_name : null,
        device_online: job.device_online === true,
        created_at: typeof job.created_at === "string" ? job.created_at : null,
      },
    ];
  });
}

/** Linked, and to the person who is signed in. */
export const isOurs = (status: DeviceStatus): boolean => status.linked && !status.of_another;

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
  if (status.of_another) return "Máy này đang liên kết với tài khoản khác";
  if (status.status === "pending") return "Đang chờ quản trị duyệt máy này";
  if (status.status === "revoked") return "Máy này đã bị thu hồi";
  if (status.status === "expired") return "Liên kết máy này đã hết hạn";
  return status.online ? "Đã liên kết · đang kết nối" : "Đã liên kết · chưa kết nối";
}

/**
 * Why a shift stopped, in the person's words. Keyed by the `degrade_reason` the
 * host sends — the host's own spelling (`enforcer.rs`, `jobs.rs`, `write_confirm.rs`,
 * `profiles.rs`, `test_replay.rs`), e.g. `grant_miss`, never a paraphrase of it. A
 * key that is not one of those strings is dead copy: the row falls back to the
 * generic line and the person is told nothing.
 */
const WAITING_TEXT: Record<string, string> = {
  login_required: "Cần anh chị đăng nhập rồi chạy tiếp",
  folder_needed: "Cần anh chị chọn thư mục trên máy này",
  folder_unreadable: "Không đọc được thư mục đã chọn",
  file_name_unreadable: "Thư mục có tệp mang tên máy không đọc được",
  too_many_files: "Thư mục có quá nhiều tệp (tối đa 5.000)",
  grant_miss: "Cần cấp quyền thư mục cho máy",
  // The person is signed in; the page asked for a code only they can type.
  manual_input_required: "Chưa nhập mã xác nhận trên trang nên ca làm đã dừng",
  queue_timeout: "Máy bận quá lâu nên ca làm chưa chạy được",
  queue_full: "Máy đang có quá nhiều việc chờ nên ca làm chưa được xếp",
  device_revoked: "Máy đã bị thu hồi",
  approval_timeout: "Quá hạn chờ duyệt",
  extension_missing: "Chưa nối tiện ích trình duyệt với Cowork",
  extension_unavailable: "Chưa nối tiện ích trình duyệt với Cowork",
  allowlist_miss: "Trang này chưa được phép cho máy",
  write_not_confirmed: "Anh chị đã huỷ gửi biểu mẫu",
  write_confirm_timeout: "Hết giờ xác nhận gửi biểu mẫu",
  account_mismatch: "Trình duyệt đang đăng nhập sai tài khoản",
  profile_unavailable: "Hồ sơ trình duyệt này chưa có tiện ích Cowork",
};

/** "máy LAPTOP-01"; a machine already called "Máy …" keeps its name as it is. */
export function machineLabel(name: string | null | undefined): string {
  if (!name) return "máy này";
  return /^máy\s/i.test(name) ? `m${name.slice(1)}` : `máy ${name}`;
}

/** Is this step another machine's, as far as this one can tell? */
export function isElsewhere(job: WaitingJob, here: string | null | undefined): boolean {
  return Boolean(job.device_id && here && job.device_id !== here);
}

/**
 * Why the job waits, and on which machine. `here` = what this machine is called, for a
 * step any machine may take: the same question may be open on several.
 */
export function describeWaitingReason(job: WaitingJob, here?: string | null): string {
  const why = WAITING_TEXT[job.degrade_reason ?? ""] ?? "Ca làm đang chờ máy này";
  const machine = machineLabel(job.device_name ?? here);
  if (why.includes("máy này")) return why.replace("máy này", machine);
  return job.device_name ? `${why} (${machine})` : why;
}

export function describeWaiting(job: WaitingJob, here?: string | null): string {
  const at = job.created_at ? new Date(job.created_at) : null;
  const since = at && !Number.isNaN(at.getTime())
    ? `từ ${at.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" })}` : null;
  return [describeWaitingReason(job, here), job.step_name, since].filter(Boolean).join(" · ");
}

/** Said before the dialog opens: what choosing a folder lets Cowork do with it. */
export const FOLDER_POINTS: readonly string[] = [
  "Chọn thư mục là bật quyền đọc, ghi và gửi tệp cho máy này, chỉ trong thư mục đó.",
  "Cowork đọc tên và dung lượng các tệp nằm ngay trong thư mục.",
  "Danh sách được duyệt rồi, Cowork mới gửi tệp và chuyển tệp đã gửi vào thư mục con. Cowork không xoá, không đổi tên tệp.",
  "Không dùng nữa thì bỏ thư mục ở trang Thiết bị.",
];
const FOLDER_HINT = FOLDER_POINTS.join(" ");

/** Why a listing step waits for a (new) folder: `job_reasons.FOLDER_REASONS` on the server. */
const FOLDER_REASONS = new Set([
  "folder_needed", "grant_miss", "folder_unreadable", "file_name_unreadable", "too_many_files",
]);

/** The host's own refusals around the folder dialog, in words; anything else as it came. */
export function describePickError(error: unknown): string {
  const raw = String(error);
  if (raw.includes("folder_name_unreadable")) {
    return "Tên thư mục có ký tự Cowork không đọc được. Đổi tên thư mục rồi chọn lại.";
  }
  if (raw.includes("folder_not_local")) return "Chọn một thư mục nằm trên máy này.";
  if (raw.includes("device_not_linked")) return "Máy này chưa được liên kết.";
  if (raw.includes("device_of_another")) {
    return "Máy này đang liên kết với tài khoản khác. Bấm “Liên kết máy này” để dùng máy bằng tài khoản đang đăng nhập.";
  }
  if (raw.includes("profile_in_use")) {
    return "Đóng các cửa sổ Chrome mà Cowork đã mở, rồi bấm lại.";
  }
  if (raw.includes("status_404")) {
    return "Máy chủ không tìm thấy việc này cho tài khoản đang đăng nhập. Mở thẻ Máy này xem máy đang liên kết với ai, rồi thử lại.";
  }
  if (raw.includes("folder_transfer_not_supported")) {
    return "Hệ thống chưa hỗ trợ chọn thư mục từ bản Cowork này.";
  }
  return raw;
}

/** What a waiting row offers, decided by its reason (not one button for every row). */
export type WaitingAction = {
  /** Label of the button that opens the folder dialog (a listing step only). */
  readonly pickFolder?: string;
  /** Label of the button that re-queues the job; absent when retrying cannot help. */
  readonly resume?: string;
  /** A Portal page that fixes the cause (opened in the system browser). */
  readonly portal?: { readonly path: string; readonly label: string };
  /** What to do when there is no button that fixes it from here. */
  readonly hint?: string;
};

/**
 * Only the reasons in `RESOLVABLE_DEGRADE_REASONS` (`services/runtime/devices/jobs.py`)
 * get a "chạy tiếp" button: the retry route refuses (409) every other reason, so the
 * button would only fail. The rest get a sentence that says what to do instead.
 */
export function waitingAction(job: WaitingJob, elsewhere = false): WaitingAction {
  const reason = job.degrade_reason ?? "";
  // A listing step never re-queues: it starts with the folder the person picks. The same
  // when the folder it had is gone (unplugged, renamed, taken back).
  if (reason === "folder_needed" || (job.kind === "file_list" && FOLDER_REASONS.has(reason))) {
    return elsewhere
      ? {
        pickFolder: "Chọn thư mục trên máy này",
        hint: `Lượt này bấm chạy từ ${machineLabel(job.device_name)}${job.device_online ? "" : " (đang tắt hoặc mất kết nối)"}. Chọn thư mục ở đây thì lượt chuyển sang chạy trên máy này. ${FOLDER_HINT}`,
      }
      : { pickFolder: "Chọn thư mục", hint: FOLDER_HINT };
  }
  if (elsewhere) {
    return { hint: `Việc này ở ${machineLabel(job.device_name)}. Mở Cowork trên máy đó để xử lý. Máy đó không dùng nữa thì bỏ liên kết ở trang Thiết bị, rồi chạy tiếp ở đây.` };
  }
  switch (reason) {
    case "login_required":
      return { resume: "Tôi đã đăng nhập" };
    case "grant_miss":
      return {
        resume: "Đã cấp quyền, chạy tiếp",
        portal: { path: "/devices", label: "Mở trang Thiết bị" },
        hint: "Cấp quyền thư mục cho máy này ở trang Thiết bị (chế độ “Đọc và ghi” nếu bước cần lưu tệp), rồi bấm chạy tiếp.",
      };
    case "device_revoked":
      return { resume: "Đã liên kết máy mới, chạy tiếp", hint: "Liên kết lại máy này ở phía trên, rồi bấm chạy tiếp." };
    case "approval_timeout":
      return { resume: "Chạy tiếp" };
    case "manual_input_required":
    case "queue_timeout":
    case "queue_full":
      // The shift runs again from the step it stopped at; "Tôi đã đăng nhập" would be untrue.
      return { resume: "Chạy lại" };
    case "extension_missing":
    case "extension_unavailable":
      return { hint: "Cài và bật tiện ích theo hướng dẫn ở trên, rồi chạy lại ca làm." };
    case "allowlist_miss":
      return { hint: "Trang chưa có trong danh sách được phép của máy. Báo quản trị quy trình để thêm, rồi chạy lại ca làm." };
    default:
      return { hint: "Xem lượt chạy để biết chi tiết." };
  }
}

/** The host's `last_error` codes, as a sentence. Prefix before the first ":" decides. */
const LAST_ERROR_TEXT: Record<string, string> = {
  transport: "Không kết nối được tới máy chủ. Kiểm tra mạng hoặc VPN.",
  edge_connect: "Không kết nối được tới máy chủ. Kiểm tra mạng hoặc VPN.",
  revoked: "Máy này đã bị thu hồi.",
  not_owner: "Máy này đang được liên kết với tài khoản khác.",
  device_revoked: "Máy này đã bị thu hồi.",
  policy_invalid: "Chính sách của máy không hợp lệ. Cowork sẽ tự lấy lại khi kết nối.",
  journal_unavailable: "Cowork không ghi được sổ việc trên máy. Khởi động lại Cowork.",
  proxy_pac_failed: "Không đọc được cấu hình proxy của máy.",
  native_host_machine_drift: "Cần cài lại phần nối với trình duyệt (chạy lại bộ cài Cowork).",
};

/**
 * The "Lần kết nối gần nhất lỗi" line: a sentence first, the host's code kept
 * after it so whoever supports the person can still look it up.
 */
export function describeLastError(code: string): string {
  const head = code.split(":", 1)[0] ?? "";
  const text = LAST_ERROR_TEXT[code] ?? LAST_ERROR_TEXT[head]
    ?? (head.startsWith("native_host_") ? LAST_ERROR_TEXT.native_host_machine_drift : undefined)
    ?? "Kết nối với máy chủ bị gián đoạn. Cowork sẽ tự thử lại.";
  return `${text} (mã: ${code})`;
}

/** One job the host holds for this machine's browser (`device_queue`). */
export type QueueEntry = QueueItem;

/**
 * Reads the host's queue. Accepts `{items:[…]}` or a bare array; a row without
 * a job id or with a state it does not know is dropped rather than drawn as
 * something it is not (the host owns this list, so a bad row is a host bug the
 * person should not have to read).
 */
export function readQueue(payload: unknown): QueueEntry[] {
  const items = Array.isArray(payload)
    ? payload
    : ((payload as { items?: unknown } | null)?.items ?? []);
  if (!Array.isArray(items)) {
    return [];
  }
  return items.flatMap((item) => {
    if (typeof item !== "object" || item === null) {
      return [];
    }
    const row = item as Record<string, unknown>;
    if (typeof row.job_id !== "string" || row.job_id.length === 0) {
      return [];
    }
    if (row.state !== "running" && row.state !== "waiting") {
      return [];
    }
    return [
      {
        job_id: row.job_id,
        label: typeof row.label === "string" && row.label ? row.label : row.job_id,
        site: typeof row.site === "string" && row.site ? row.site : null,
        state: row.state,
        position: typeof row.position === "number" ? row.position : null,
        waiting_for_person: row.waiting_for_person === true,
      },
    ];
  });
}

/** "Đang làm" / "Chờ #2" / "Chờ anh chị nhập mã" — the badge on a queue row. */
export function describeQueueState(entry: QueueEntry): string {
  if (entry.state === "waiting") {
    return entry.position ? `Chờ #${entry.position}` : "Đang chờ";
  }
  return entry.waiting_for_person ? "Chờ anh chị nhập mã" : "Đang làm";
}

/** The count in the card header: "1 đang làm · 2 đang chờ". */
export function describeQueueCounts(entries: readonly QueueEntry[]): string {
  const running = entries.filter((entry) => entry.state === "running").length;
  const waiting = entries.length - running;
  return [running > 0 ? `${running} đang làm` : "", waiting > 0 ? `${waiting} đang chờ` : ""]
    .filter((part) => part.length > 0)
    .join(" · ");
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
