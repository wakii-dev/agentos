/**
 * Khối "Nếu duyệt, hệ thống sẽ" trong hộp quyết định (`payload.planned_actions`).
 *
 * Thuần trình bày: mỗi việc chỉ có câu chính + các dòng nội dung cụ thể (+ tệp đính kèm).
 * Không hiện mã ticket, câu điều kiện, tên công cụ, tham số hay tài khoản thực hiện (spec approval-card-concise R-1, R-2).
 */
import { defineMessages, t } from "@/lib/i18n";
import { actionTextOf, approvalFileSource, detailLinesOf, plannedActionsOf, previewFilesOf } from "@/lib/approvalPlannedActions";
import { FilePreviewButton } from "@/components/runs/preview/FilePreviewButton";
import type { Approval } from "@/lib/approvalsApi";

const MSG = defineMessages({
  heading: { id: "work.approvals.planned.heading", defaultMessage: "Nếu duyệt, hệ thống sẽ", description: "Tiêu đề khối hành động sau khi duyệt" },
  rejected: { id: "work.approvals.planned.rejected", defaultMessage: "Nếu từ chối: không thực hiện các việc này.", description: "Hệ quả khi từ chối phiếu" },
  ifRejected: { id: "work.approvals.planned.if-rejected", defaultMessage: "Nếu từ chối: {label}", description: "Việc chỉ chạy khi từ chối phiếu (vd gán người từ chối làm Assignee/Monitor); {label} = câu mô tả việc đó" },
  generic: { id: "work.approvals.planned.generic", defaultMessage: "Thực hiện một thao tác của quy trình", description: "Câu chung của một việc sẽ chạy khi duyệt mà quy trình chưa khai câu riêng (không có tên công cụ)" },
  files: { id: "work.approvals.planned.files", defaultMessage: "Tệp sẽ đính kèm", description: "Tiêu đề danh sách tệp (vd ảnh bằng chứng) mà việc này sẽ đính kèm khi duyệt" },
});

export function PlannedActionsPanel({ approval }: { approval: Approval }) {
  const all = plannedActionsOf(approval);
  if (all.length === 0) return null;
  const actions = all.filter((a) => !a.on_reject);
  const onReject = all.filter((a) => a.on_reject);
  return (
    <section className="rounded-xl border border-line bg-card-2 px-4 py-3">
      {actions.length > 0 && <h3 className="mb-2 text-sm font-semibold text-ink">{t(MSG.heading)}</h3>}
      <ul className="flex flex-col gap-3">
        {actions.map((a) => {
          const main = actionTextOf(a);
          // Dòng trùng y câu chính không hiện lại.
          const lines = detailLinesOf(a).filter((line) => line.trim() !== main.trim());
          return (
            <li key={a.step_id} className="text-sm leading-6 text-ink">
              <p className="font-medium" data-testid="planned-action" data-i18n={main ? "user-content" : undefined}>
                {main || t(MSG.generic)}
              </p>
              {lines.length > 0 && (
                <ul className="text-ink" data-testid="planned-lines">
                  {lines.map((line, i) => <li key={`${i}:${line}`} className="whitespace-pre-line break-words" data-i18n="user-content">{line}</li>)}
                </ul>
              )}
              {previewFilesOf(a).length > 0 && (
                <div className="mt-1">
                  <p className="font-medium text-muted">{t(MSG.files)}</p>
                  <ul className="flex flex-col gap-1" data-testid="planned-files">
                    {previewFilesOf(a).map((f) => (
                      <li key={f.file_id} className="flex flex-wrap items-center justify-between gap-2">
                        <span className="min-w-0 break-all" data-i18n="user-content">{f.filename || f.file_id}</span>
                        <FilePreviewButton source={approvalFileSource(approval.approval_id, f)} />
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </li>
          );
        })}
      </ul>
      {onReject.length > 0 && (
        <ul className="mt-2 flex flex-col gap-1 text-sm text-muted" data-testid="planned-on-reject">
          {onReject.map((a) => (
            <li key={a.step_id} className="break-words" data-i18n="user-content">
              {t(MSG.ifRejected, { label: actionTextOf(a) || t(MSG.generic) })}
            </li>
          ))}
        </ul>
      )}
      {onReject.length === 0 && <p className="mt-2 text-sm text-muted">{t(MSG.rejected)}</p>}
    </section>
  );
}
