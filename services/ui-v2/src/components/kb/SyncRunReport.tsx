/**
 * Báo cáo một lần đồng bộ nguồn (spec kb-policy-chatbot R-19 · ADR-0055 §2
 * "mỗi lần sync có báo cáo").
 *
 * Không có người duyệt từng văn bản, nên bảng đếm này + danh sách lỗi LÀ bề mặt
 * giám sát duy nhất: một nguồn im lặng ngừng trả bản ghi phải nhìn thấy được, chứ
 * không được lẫn với "nguồn không có gì đổi".
 */
import { Badge } from "@/components/ui";
import type { KbSyncCounts, KbSyncRun, KbSyncRunStatus } from "@/lib/kbSourceTypes";

const STATUS_LABEL: Record<KbSyncRunStatus, string> = {
  running: "Đang chạy",
  ok: "Xong",
  partial: "Xong, có lỗi",
  failed: "Thất bại",
};

const STATUS_CLASS: Record<KbSyncRunStatus, string> = {
  running: "bg-accent/10 text-accent",
  ok: "bg-status-ok-bg text-status-ok",
  partial: "bg-status-warn-bg text-status-warn",
  failed: "bg-status-err-bg text-status-err",
};

/** Thứ tự cố định để hai lần chạy khác nhau vẫn đọc so sánh được. */
const OUTCOMES: { key: keyof KbSyncCounts; label: string }[] = [
  { key: "new", label: "Thêm mới" },
  { key: "updated", label: "Cập nhật" },
  { key: "unchanged", label: "Không đổi" },
  { key: "archived", label: "Đã gỡ ở nguồn" },
  { key: "failed", label: "Lỗi" },
];

export function SyncRunStatusBadge({ status }: { status: KbSyncRunStatus }) {
  return <Badge className={STATUS_CLASS[status] ?? "bg-line-soft text-muted"}>{STATUS_LABEL[status] ?? status}</Badge>;
}

export function formatRunTime(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("vi-VN");
}

export function SyncRunReport({ run, compact = false }: { run: KbSyncRun | null | undefined; compact?: boolean }) {
  if (!run) {
    return <p className="text-xs text-muted">Chưa đồng bộ lần nào.</p>;
  }
  const counts = run.counts ?? {};
  const pending = counts.pending_remaining ?? 0;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <SyncRunStatusBadge status={run.status} />
        <span className="text-xs text-muted">{formatRunTime(run.finished_at ?? run.started_at)}</span>
        {!compact && run.started_by && <span className="text-xs text-muted">· {run.started_by}</span>}
      </div>
      <dl className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        {OUTCOMES.map(({ key, label }) => (
          <div key={key} className="flex gap-1">
            <dt>{label}:</dt>
            <dd className={key === "failed" && (counts[key] ?? 0) > 0 ? "font-semibold text-status-err" : "font-semibold text-ink"}>
              {counts[key] ?? 0}
            </dd>
          </div>
        ))}
      </dl>
      {pending > 0 && (
        <p className="text-xs text-status-warn">
          Còn {pending} bản ghi đã đổi chưa xử lý — lần đồng bộ sau sẽ lấy tiếp.
        </p>
      )}
      {run.error_code && (
        <p className="text-xs text-status-err">Mã lỗi: {run.error_code}</p>
      )}
      {!compact && !!run.errors?.length && (
        <ul className="flex flex-col gap-1">
          {/* `issue` là MỘT DÒNG DỮ LIỆU của báo cáo đồng bộ (backend soạn sẵn `message`/
              `reason` cho người đọc), không phải exception — đặt tên khác `err` để
              inventory raw-render (TD-0414) không nhầm hai thứ. */}
          {run.errors.slice(0, 5).map((issue, i) => (
            <li key={`${issue.external_id ?? "x"}-${i}`} className="text-xs text-status-err">
              {issue.external_id ? `${issue.external_id}: ` : ""}{issue.message || issue.reason}
            </li>
          ))}
          {run.errors.length > 5 && (
            <li className="text-xs text-muted">… và {run.errors.length - 5} lỗi khác</li>
          )}
        </ul>
      )}
    </div>
  );
}
