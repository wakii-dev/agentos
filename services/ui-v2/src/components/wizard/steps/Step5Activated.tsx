import { Plus, Play } from "lucide-react";
import type { WorkflowDetail } from "@/lib/types";
import { activatedScheduleSummary } from "@/components/wizard/schedule";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.step5-activated.title", defaultMessage: "Đã kích hoạt!", description: "Tiêu đề màn kích hoạt quy trình thành công" },
  teachMore: { id: "teach.step5-activated.teach-more", defaultMessage: "Dạy nhân viên số việc mới", description: "Thẻ việc tiếp theo: dạy một việc mới" },
  teachMoreHint: { id: "teach.step5-activated.teach-more-hint", defaultMessage: "Tạo một quy trình khác từ đầu.", description: "Mô tả thẻ dạy việc mới" },
  view: { id: "teach.step5-activated.view", defaultMessage: "Xem quy trình vừa tạo", description: "Thẻ việc tiếp theo: mở quy trình vừa tạo" },
  viewHint: { id: "teach.step5-activated.view-hint", defaultMessage: "Mở trang chi tiết để tự chọn khi nào chạy.", description: "Mô tả thẻ xem quy trình vừa tạo" },
});

/**
 * Bước 5 — Kích hoạt xong (presentational). activate đã chạy ở WizardFlow; đây là màn xác
 * nhận + 2 thẻ việc-tiếp-theo. Điều hướng bằng handler (router) từ cha — không reload trang.
 */
export function Step5Activated({
  workflow,
  activation,
  onTeachMore,
  onGoRun,
}: {
  workflow: WorkflowDetail;
  activation: { schedule_mode: "manual" | "auto" };
  onTeachMore: () => void;
  onGoRun: () => void;
}) {
  return (
    <div>
      <div className="py-8 text-center">
        <div className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-full bg-status-ok-bg text-3xl text-status-ok">✓</div>
        <h2 className="text-xl font-semibold text-ink">{t(MSG.title)}</h2>
        <p className="mt-1 font-medium text-ink" data-i18n="user-content">{workflow.name}</p>
        <p className="mt-0.5 text-sm text-muted">{activatedScheduleSummary(workflow.schedule, activation.schedule_mode)}</p>
      </div>

      <div className="mx-auto grid max-w-xl gap-3 sm:grid-cols-2">
        <button
          type="button"
          onClick={onTeachMore}
          className="flex items-start gap-3 rounded-2xl border border-line bg-card p-4 text-left transition hover:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-status-info-bg text-accent">
            <Plus className="h-5 w-5" aria-hidden="true" />
          </span>
          <span>
            <span className="block text-sm font-semibold text-ink">{t(MSG.teachMore)}</span>
            <span className="block text-xs text-muted">{t(MSG.teachMoreHint)}</span>
          </span>
        </button>
        <button
          type="button"
          onClick={onGoRun}
          className="flex items-start gap-3 rounded-2xl border border-accent bg-status-info-bg p-4 text-left transition hover:opacity-90 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-accent text-accent-ink">
            <Play className="h-5 w-5" aria-hidden="true" />
          </span>
          <span>
            <span className="block text-sm font-semibold text-ink">{t(MSG.view)}</span>
            <span className="block text-xs text-muted">{t(MSG.viewHint)}</span>
          </span>
        </button>
      </div>
    </div>
  );
}
