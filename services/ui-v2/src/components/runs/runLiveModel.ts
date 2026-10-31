/**
 * Trạng thái SỐNG của một lượt chạy, dựng thuần từ `/runs/{run_id}/events` (spec
 * teach-recorded-workflow-e2e R-16 / D-13). Cả Portal và Cowork đọc cùng stream ⇒ cùng
 * pha, cùng lượt map i/N, cùng nút "Tôi đã đăng nhập".
 *
 * Luật (test `runLiveModel.test.ts` đỏ khi gỡ):
 *   1. Thứ tự theo `seq` (trường `id` của frame) TRONG MỘT kết nối: frame có seq ≤ seq cuối
 *      của kết nối đó bị BỎ (phát lại phần đuôi không áp hai lần). Mỗi lần (nối) lại là một
 *      "kỳ" mới (`startRunEpoch`): seq của kỳ trước KHÔNG dùng để bỏ frame của kỳ sau — id
 *      có thể đến từ pod khác / sau khi API khởi động lại (review UI-1), bỏ theo id cũ sẽ
 *      đóng băng màn hình. Mọi phép áp đều là "đặt trạng thái" (idempotent) nên phát lại an toàn.
 *   0. Mở trang / F5: kết nối đầu đọc stream TỪ ĐẦU (`RUN_STREAM_FROM_START`) ⇒ ô chờ đăng nhập
 *      đã phát trước khi mở trang vẫn hiện (review UI-2).
 *   2. `map_item` thay trạng thái của đúng lượt `(step_id, index)`; tổng `N` = `total`.
 *   3. `awaiting_login` mở một ô chờ theo (bước, hồ sơ); ô đóng khi server báo bước đó
 *      chạy tiếp (`map_item` khác `awaiting_login` của bước con đó, `step.*`/`edge.job.*`
 *      của bước đó) hoặc `run.login_resolved`.
 *   4. `run_result` ⇒ có tóm tắt (`GET /runs/{id}/summary`).
 * Frame lạ được bỏ qua (stream là kind-agnostic) — không bao giờ ném.
 */
import type { SseEvent } from "@/lib/sse";
import { defineMessages, type MessageDescriptor } from "@/lib/i18n";

const STATUS_MSG = defineMessages({
  pending: { id: "work.runs.live.status-pending", defaultMessage: "Chờ", description: "Trạng thái lượt map: chưa chạy" },
  running: { id: "work.runs.live.status-running", defaultMessage: "Đang chạy", description: "Trạng thái lượt map: đang chạy" },
  ok: { id: "work.runs.live.status-ok", defaultMessage: "Xong", description: "Trạng thái lượt map: xong" },
  failed: { id: "work.runs.live.status-failed", defaultMessage: "Lỗi", description: "Trạng thái lượt map: lỗi" },
  awaitingLogin: { id: "work.runs.live.status-awaiting-login", defaultMessage: "Chờ đăng nhập", description: "Trạng thái lượt map: chờ người dùng đăng nhập" },
  accountMismatch: { id: "work.runs.live.status-account-mismatch", defaultMessage: "Sai tài khoản", description: "Trạng thái lượt map: đăng nhập sai tài khoản" },
});

export type MapItemStatus = "pending" | "running" | "ok" | "failed" | "awaiting_login" | "account_mismatch";

export interface MapItemEvent {
  step_id: string;
  index: number;
  total: number;
  status: MapItemStatus;
  child_step_id?: string | null;
  row_label?: string | null;
}

export interface AwaitingLoginEvent {
  step_id: string;
  origin: string;
  profile_mode: "default" | "isolated";
  job_id?: string | null;
  row_label?: string | null;
  profile_key?: string | null;
}

export interface RunResultEvent {
  run_id: string;
  narrative_status: "verified" | "held" | "none";
}

export interface RunLiveState {
  lastSeq: number;
  maps: Record<string, { total: number; items: Record<number, MapItemEvent> }>;
  waits: AwaitingLoginEvent[];
  result: RunResultEvent | null;
}

export const EMPTY_LIVE: RunLiveState = { lastSeq: 0, maps: {}, waits: [], result: null };

/** `Last-Event-ID` của kết nối ĐẦU: phát lại toàn bộ sự kiện của lượt (server: id > 0). */
export const RUN_STREAM_FROM_START = "0";

/** Một kết nối mới bắt đầu: quên seq của kết nối trước, giữ trạng thái đã dựng. */
export function startRunEpoch(state: RunLiveState): RunLiveState {
  return state.lastSeq === 0 ? state : { ...state, lastSeq: 0 };
}

function payloadOf(frame: SseEvent): { kind: string; data: Record<string, unknown> } | null {
  const env = frame.data;
  if (!env || typeof env !== "object") return null;
  const e = env as { event?: unknown; data?: unknown };
  const kind = typeof e.event === "string" ? e.event : frame.event;
  const data = e.data && typeof e.data === "object" ? e.data : env;
  return { kind, data: data as Record<string, unknown> };
}

const waitKey = (w: AwaitingLoginEvent) => `${w.step_id}|${w.profile_key ?? ""}`;

function clearWaitsFor(waits: AwaitingLoginEvent[], stepIds: (string | null | undefined)[]): AwaitingLoginEvent[] {
  const ids = new Set(stepIds.filter((s): s is string => !!s));
  return ids.size === 0 ? waits : waits.filter((w) => !ids.has(w.step_id));
}

export function applyRunFrame(state: RunLiveState, frame: SseEvent): RunLiveState {
  const seq = frame.id !== undefined ? Number(frame.id) : NaN;
  if (Number.isFinite(seq) && seq <= state.lastSeq) return state;
  const next = Number.isFinite(seq) ? { ...state, lastSeq: seq } : state;
  const parsed = payloadOf(frame);
  if (!parsed) return next;
  const { kind, data } = parsed;

  if (kind === "map_item" && typeof data.step_id === "string" && typeof data.index === "number" && typeof data.total === "number") {
    const item = data as unknown as MapItemEvent;
    const map = next.maps[item.step_id] ?? { total: item.total, items: {} };
    const waits = item.status === "awaiting_login" ? next.waits : clearWaitsFor(next.waits, [item.child_step_id, item.step_id]);
    return {
      ...next, waits,
      maps: { ...next.maps, [item.step_id]: { total: item.total, items: { ...map.items, [item.index]: item } } },
    };
  }
  if (kind === "awaiting_login" && typeof data.step_id === "string" && typeof data.origin === "string") {
    const wait = data as unknown as AwaitingLoginEvent;
    return { ...next, waits: [...next.waits.filter((w) => waitKey(w) !== waitKey(wait)), wait] };
  }
  if (kind === "run_result" && typeof data.run_id === "string") {
    return { ...next, result: data as unknown as RunResultEvent };
  }
  if (kind === "run.login_resolved") {
    // Đóng đúng ô của bước được báo; payload không nói bước nào ⇒ mọi ô (hành vi cũ).
    return { ...next, waits: typeof data.step_id === "string" ? clearWaitsFor(next.waits, [data.step_id]) : [] };
  }
  if ((kind.startsWith("step.") || kind.startsWith("edge.job.")) && typeof data.step_id === "string") {
    return { ...next, waits: clearWaitsFor(next.waits, [data.step_id]) };
  }
  return next;
}

/** Các lượt của một bước map theo thứ tự i (lượt chưa có sự kiện ⇒ `pending`). */
export function mapRows(map: { total: number; items: Record<number, MapItemEvent> }, stepId: string): MapItemEvent[] {
  return Array.from({ length: map.total }, (_, i) => map.items[i] ?? { step_id: stepId, index: i, total: map.total, status: "pending" });
}

/** Nhãn trạng thái lượt map: `text` là descriptor, dịch lúc render bằng `t()`. */
export const MAP_STATUS_LABELS: Record<MapItemStatus, { text: MessageDescriptor; cls: string }> = {
  pending: { text: STATUS_MSG.pending, cls: "bg-line-soft text-muted" },
  running: { text: STATUS_MSG.running, cls: "bg-status-info-bg text-status-info" },
  ok: { text: STATUS_MSG.ok, cls: "bg-status-ok-bg text-status-ok" },
  failed: { text: STATUS_MSG.failed, cls: "bg-status-err-bg text-status-err" },
  awaiting_login: { text: STATUS_MSG.awaitingLogin, cls: "bg-status-warn-bg text-status-warn" },
  account_mismatch: { text: STATUS_MSG.accountMismatch, cls: "bg-status-err-bg text-status-err" },
};
