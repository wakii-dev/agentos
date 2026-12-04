/**
 * What the toolbar popup shows (#2658, idea from Claude in Chrome: click the icon,
 * see what is running, stop it).
 *
 * The service worker answers `{type: "popup.status"}` with a [`PopupStatus`] —
 * facts only — and [`popupView`] turns them into the words the popup renders.
 * Both halves are pure so they are tested without a browser.
 *
 * The popup never approves anything: it reads and it stops. A form submit is
 * still confirmed in the Cowork app's own window (`approval`).
 */
import type { RecordedAction, Step } from "./steps";

/** The job in flight, as far as a person needs to know. Mutated as steps run. */
export type JobProgress = {
  /** Steps of the job (a replay's steps; a recording's steps so far). */
  total: number;
  /** The step being run now, 1-based (0 = attached, first step not started). */
  step: number;
  /** What that step does, in words. */
  label?: string;
  /** The site the job works on: the host of its first `navigate` step. */
  site?: string;
};

/** The progress of a replay about to run `steps`. */
export function progressOf(steps: readonly Step[]): JobProgress {
  const first = steps.find((step) => step.action === "navigate");
  return { total: steps.length, step: 0, site: siteOf(first?.url) };
}

/**
 * Moves `progress` to the step with `seq` (the replay's `onProgress`, called
 * just before each step runs). Found by seq, so a resumed replay counts on
 * from where the first half stopped.
 */
export function advance(progress: JobProgress, steps: readonly Step[], seq: number): void {
  const index = steps.findIndex((step) => step.seq === seq);
  if (index < 0) return;
  progress.step = index + 1;
  progress.label = stepLabel(steps[index]);
}

export type PopupStatus = {
  /** The bridge to the Cowork app is up (`host-port` `isConnected`). */
  connected: boolean;
  job?: {
    kind: "replay" | "replay_paused" | "record";
    progress?: JobProgress;
  };
};

/** Messages the popup may send; anything else is ignored. */
export type PopupRequest = { type: "popup.status" } | { type: "popup.stop" };

export function readPopupRequest(raw: unknown): PopupRequest | null {
  const type = (raw as { type?: unknown } | null)?.type;
  return type === "popup.status" || type === "popup.stop" ? { type } : null;
}

/** One phrase per `RECORDED_ACTIONS` member (pinned by `tests/popup-status.test.ts`). */
export const ACTION_TEXT: Record<RecordedAction, string> = {
  navigate: "Mở trang",
  click: "Bấm",
  input: "Nhập ô",
  select: "Chọn",
  wait: "Chờ trang",
  download: "Tải tệp về",
  wait_manual: "Chờ anh chị thao tác",
  new_page: "Mở tab mới",
  close_page: "Đóng tab",
  hover: "Rê chuột",
  __login_phase_end: "Xong phần đăng nhập",
  read_text: "Đọc dữ liệu",
  capture_page: "Lưu trang",
  screenshot: "Chụp màn hình",
};

const MAX_LABEL = 80;

/**
 * A step in words: the person's own description (`description_user`) when
 * there is one, else what the action does. `description_auto` is not shown:
 * it is the recorder's technical note (`navigate https://…`, `read_text result_1`).
 */
export function stepLabel(step: Pick<Step, "action"> & Partial<Pick<Step, "description_user">>): string {
  const own = step.description_user?.trim();
  if (own) return own.length > MAX_LABEL ? `${own.slice(0, MAX_LABEL - 1)}…` : own;
  return ACTION_TEXT[step.action] ?? "Thao tác trên trang";
}

/** The host of an `origin` / URL the host sent; nothing when it is not one. */
export function siteOf(raw: unknown): string | undefined {
  if (typeof raw !== "string" || !raw) return undefined;
  try {
    const url = new URL(raw);
    return url.protocol === "http:" || url.protocol === "https:" ? url.host : undefined;
  } catch {
    return undefined;
  }
}

/** What the popup renders. `stop` is shown only when there is a job to stop. */
export type PopupView = {
  connection: { ok: boolean; text: string };
  /** Shown when the bridge is down: where to go. */
  hint?: string;
  job?: { title: string; detail?: string; site?: string; percent?: number };
  stop: boolean;
  /** Under the Stop button. */
  note?: string;
};

const CANCEL_BAR = "Dừng giống bấm “Cancel” trên thanh vàng của Chrome.";

const NOTE: Record<NonNullable<PopupStatus["job"]>["kind"], string> = {
  replay: `${CANCEL_BAR} Xác nhận gửi biểu mẫu vẫn ở app Cowork.`,
  replay_paused: "Xác nhận hoặc huỷ trong cửa sổ của app Cowork. Dừng ở đây là huỷ việc này.",
  record: `${CANCEL_BAR} Các bước đã ghi vẫn được giữ.`,
};

export function popupView(status: PopupStatus | null): PopupView {
  if (!status) {
    return { connection: { ok: false, text: "Đang kiểm tra…" }, stop: false };
  }
  const connection = status.connected
    ? { ok: true, text: "Đã nối với app Cowork" }
    : { ok: false, text: "Chưa nối với app Cowork" };
  const hint = status.connected ? undefined : "Mở app Cowork trên máy, vào tab “Máy này” để kiểm tra tiện ích.";
  const job = status.job;
  if (!job) {
    return { connection, hint, job: { title: "Không có việc nào đang chạy" }, stop: false };
  }
  const p = job.progress;
  const title = job.kind === "record"
    ? "Đang ghi thao tác"
    : job.kind === "replay_paused"
      ? "Đang chờ anh chị xác nhận gửi biểu mẫu"
      : "Đang chạy lại các bước đã dạy";
  let detail: string | undefined;
  let percent: number | undefined;
  if (p && job.kind === "record") {
    detail = `Đã ghi ${p.total} bước`;
  } else if (p && p.total > 0) {
    const step = Math.min(Math.max(p.step, 0), p.total);
    detail = step > 0 ? `Bước ${step}/${p.total}${p.label ? ` · ${p.label}` : ""}` : `Chuẩn bị ${p.total} bước`;
    percent = Math.round((step / p.total) * 100);
  }
  return {
    connection,
    hint,
    job: { title, detail, site: p?.site, percent },
    stop: true,
    note: NOTE[job.kind],
  };
}
