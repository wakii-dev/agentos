/**
 * Khối "Nếu duyệt, hệ thống sẽ" trong hộp quyết định (`payload.planned_actions`).
 *
 * Thuần trình bày: mọi giá trị render dưới dạng chữ, link đi qua `Linkify` (chỉ http/https).
 */
import { Linkify } from "@/components/kb/Linkify";
import { defineMessages, t } from "@/lib/i18n";
import { actionTextOf, approvalFileSource, conditionTextOf, detailLinesOf, plannedActionsOf, previewFilesOf } from "@/lib/approvalPlannedActions";
import { FilePreviewButton } from "@/components/runs/preview/FilePreviewButton";
import { deciderLabel, isApprovalDecided } from "@/lib/approvalDecider";
import type { Approval } from "@/lib/approvalsApi";
import type { PlannedAction } from "@/lib/approvalPlannedActions";

const MSG = defineMessages({
  heading: { id: "work.approvals.planned.heading", defaultMessage: "Nếu duyệt, hệ thống sẽ", description: "Tiêu đề khối hành động sau khi duyệt" },
  rejected: { id: "work.approvals.planned.rejected", defaultMessage: "Nếu từ chối: không thực hiện các việc này.", description: "Hệ quả khi từ chối phiếu" },
  ifRejected: { id: "work.approvals.planned.if-rejected", defaultMessage: "Nếu từ chối: {label}", description: "Việc chỉ chạy khi từ chối phiếu (vd gán người từ chối làm Assignee/Monitor); {label} = câu mô tả việc đó" },
  generic: { id: "work.approvals.planned.generic", defaultMessage: "Thực hiện một thao tác của quy trình", description: "Câu chung của một việc sẽ chạy khi duyệt mà quy trình chưa khai câu riêng (không có tên công cụ)" },
  maybeSkipped: { id: "work.approvals.planned.maybe-skipped", defaultMessage: "Có thể không thực hiện, tuỳ dữ liệu của ticket", description: "Câu chung khi việc có điều kiện mà quy trình chưa khai câu điều kiện riêng" },
  approvedBy: { id: "work.approvals.planned.approved-by", defaultMessage: "Người duyệt: bạn", description: "Vai người duyệt (người đang xem phiếu), tách khỏi tài khoản thực hiện" },
  decidedBy: { id: "work.approvals.planned.decided-by", defaultMessage: "Người duyệt: {name}", description: "Người đã quyết định phiếu (phiếu đã xong); {name} = tên tài khoản" },
  owner: { id: "work.approvals.planned.owner", defaultMessage: "Thực hiện bằng tài khoản: {name}", description: "Tài khoản thực hiện lệnh ghi bằng kết nối đã gắn cho bước (chủ nhân viên số, hoặc quản trị đã gắn kết nối của mình)" },
  approver: { id: "work.approvals.planned.approver", defaultMessage: "Thực hiện bằng tài khoản của bạn (người bấm duyệt)", description: "Tài khoản thực hiện lệnh ghi" },
  runner: { id: "work.approvals.planned.runner", defaultMessage: "Thực hiện bằng tài khoản: {name} (người chạy)", description: "Tài khoản thực hiện lệnh ghi" },
  item: { id: "work.approvals.planned.item", defaultMessage: "Thực hiện bằng tài khoản của người phụ trách ticket: {name}", description: "Tài khoản thực hiện lệnh ghi là người đứng tên của từng ticket (vd Monitor), mỗi ticket một người; {name} tên tài khoản" },
  service: { id: "work.approvals.planned.service", defaultMessage: "Thực hiện bằng tài khoản dịch vụ", description: "Quyền dùng để ghi" },
  files: { id: "work.approvals.planned.files", defaultMessage: "Tệp sẽ đính kèm", description: "Tiêu đề danh sách tệp (vd ảnh bằng chứng) mà việc này sẽ đính kèm khi duyệt" },
  technical: { id: "work.approvals.planned.technical", defaultMessage: "Chi tiết kỹ thuật", description: "Phần gập chứa tên công cụ, tham số và tài khoản thực hiện của việc sẽ chạy (chỉ cho người cần đối chiếu)" },
  unknown: { id: "work.approvals.planned.unknown", defaultMessage: "Chưa xác định được tài khoản thực hiện", description: "Quyền dùng để ghi" },
});

const ACTOR = { owner: MSG.owner, approver: MSG.approver, runner: MSG.runner, item: MSG.item, service: MSG.service, unknown: MSG.unknown };
const NAMED = new Set(["owner", "runner", "item"]);

/** Tài khoản thực hiện (spec approver-executor-split R-5): vai cần tên mà thiếu tên ⇒ "chưa xác định". */
function executorLine(actor: string, name: string): string {
  const msg = ACTOR[actor as keyof typeof ACTOR] ?? MSG.unknown;
  return NAMED.has(actor) && !name ? t(MSG.unknown) : t(msg, { name });
}

/** Tên công cụ, tham số và tài khoản thực hiện: LUÔN gập vào "Chi tiết kỹ thuật" (kể cả việc chưa có nhãn). */
function technical(a: PlannedAction, decider: string | null) {
  return (
    <details className="text-muted" data-testid="planned-technical">
      <summary className="cursor-pointer text-xs">{t(MSG.technical)}</summary>
      <code className="text-xs">{a.server}.{a.tool}</code>
      <dl>
        {Object.entries(a.arguments).map(([k, v]) => (
          <div key={k} className="break-words"><dt className="inline font-medium">{k}: </dt><dd className="inline" data-i18n="user-content">{v}</dd></div>
        ))}
      </dl>
      <p data-testid="planned-roles">
        {decider ? t(MSG.decidedBy, { name: decider }) : t(MSG.approvedBy)} · {executorLine(a.actor, a.actor_name)}
      </p>
    </details>
  );
}

export function PlannedActionsPanel({ approval }: { approval: Approval }) {
  const all = plannedActionsOf(approval);
  if (all.length === 0) return null;
  const actions = all.filter((a) => !a.on_reject);
  const onReject = all.filter((a) => a.on_reject);
  // Phiếu đã có quyết định: "Người duyệt" là người đã quyết định, không phải người đang xem
  // (phiếu đã huỷ vì ca làm kết thúc không có người quyết định — #2111).
  const decider = isApprovalDecided(approval.status) ? deciderLabel(approval.decided_by) : null;
  return (
    <section className="rounded-xl border border-line bg-card-2 px-4 py-3">
      {actions.length > 0 && <h3 className="mb-2 text-sm font-semibold text-ink">{t(MSG.heading)}</h3>}
      <ul className="flex flex-col gap-3">
        {actions.map((a) => (
          <li key={a.step_id} className="text-sm leading-6 text-ink">
            <p className="font-medium" data-testid="planned-action" data-i18n={actionTextOf(a) ? "user-content" : undefined}>
              {actionTextOf(a) || t(MSG.generic)}
            </p>
            {detailLinesOf(a).length > 0 && (
              <ul className="text-ink" data-testid="planned-lines">
                {detailLinesOf(a).map((line) => <li key={line} className="break-words" data-i18n="user-content">{line}</li>)}
              </ul>
            )}
            {a.ticket && <p data-i18n="user-content">{a.ticket_url ? <Linkify text={a.ticket_url} /> : a.ticket}</p>}
            {conditionTextOf(a) ? (
              <p className="text-muted" data-testid="planned-condition" data-i18n="user-content">{conditionTextOf(a)}</p>
            ) : a.conditional && <p className="text-muted" data-testid="planned-condition">{t(MSG.maybeSkipped)}</p>}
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
            {technical(a, decider)}
          </li>
        ))}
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
