/**
 * "Việc của tôi" (spec cowork-chat-sessions R-7): the words and tones of the
 * list — pure, no rendering. `status` is the server's bucket
 * (`cowork_my_work`), so the filter chips and the row chip use the same four.
 */
import type { CoworkMyWorkFilter, CoworkMyWorkItem } from "../conversationsTransport";

export const MY_WORK_FILTERS: readonly { readonly id: CoworkMyWorkFilter; readonly label: string }[] = [
  { id: "running", label: "Đang chạy" },
  { id: "needs_me", label: "Cần tôi" },
  { id: "done", label: "Xong" },
  { id: "failed", label: "Lỗi" },
];

export const MY_WORK_STATUS: Readonly<Record<CoworkMyWorkFilter, { readonly label: string; readonly cls: string }>> = {
  running: { label: "Đang chạy", cls: "bg-status-info-bg text-status-info" },
  needs_me: { label: "Cần anh chị", cls: "bg-status-warn-bg text-status-warn" },
  done: { label: "Xong", cls: "bg-status-ok-bg text-status-ok" },
  failed: { label: "Lỗi", cls: "bg-status-err-bg text-status-err" },
};

export const KIND_LABEL: Readonly<Record<CoworkMyWorkItem["kind"], string>> = {
  run: "Lượt chạy",
  teach: "Dạy việc",
};

/** "HH:MM hôm nay" / "HH:MM dd/mm" — when it started (finished, once it is). */
export function myWorkTime(item: CoworkMyWorkItem, now: Date = new Date()): string {
  const iso = item.finished_at ?? item.started_at;
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return "";
  const hm = at.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
  const sameDay = at.toDateString() === now.toDateString();
  const day = at.toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit" });
  const verb = item.finished_at ? "Xong lúc" : "Bắt đầu";
  return `${verb} ${hm}${sameDay ? " hôm nay" : ` ${day}`}`;
}
