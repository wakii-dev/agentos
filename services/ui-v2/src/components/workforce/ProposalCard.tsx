/**
 * Một đề xuất loại kỹ năng + các thao tác của nó.
 *
 * Thao tác mở NGAY trong thẻ (disclosure) thay vì hộp thoại: `components/ui.tsx`
 * chưa có Dialog primitive, và panel mở tại chỗ thì không phải tự dựng bẫy focus
 * (rules.md §3.7 — modal thiếu focus trap là P1). Chức năng giữ đủ như v2:
 * duyệt · từ chối kèm lý do · sửa (chủ sở hữu) · rút lại · xem chi tiết.
 *
 * Presentational: không tự gọi API cho thao tác — trang sở hữu mutation và
 * truyền handler vào (để invalidate query ở một chỗ).
 */
import { useState } from "react";
import { Check, ChevronDown, ChevronRight, Pencil, Undo2, X } from "lucide-react";
import { Badge, Button, Card, ErrorNote, Field } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { defineMessages, t, tNode } from "@/lib/i18n";
import {
  type EditProposalBody, proposalStatusChip, type SkillTypeProposal,
} from "@/lib/workforceApi";
import { ProposalDetailPanel } from "@/components/workforce/ProposalDetailPanel";

const TEXTAREA_CLASS =
  "w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition placeholder:text-muted " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

const MSG = defineMessages({
  badJson: { id: "work.workforce.proposal.bad-json", defaultMessage: "Khuôn cấu hình không phải JSON hợp lệ — kiểm tra lại dấu ngoặc và dấu phẩy.", description: "Lỗi khi khuôn cấu hình nhập vào không phải JSON" },
  noReason: { id: "work.workforce.proposal.no-reason", defaultMessage: "(không ghi lý do)", description: "Đề xuất không có lý do" },
  proposedBy: { id: "work.workforce.proposal.proposed-by", defaultMessage: "Người đề xuất: <b>{who}</b>", description: "Người gửi đề xuất; {who} in đậm qua thẻ <b>" },
  rejectionReason: { id: "work.workforce.proposal.rejection-reason", defaultMessage: "· Lý do từ chối: {reason}", description: "Lý do từ chối đề xuất (giữ dấu chấm giữa ở đầu); {reason} = lý do" },
  approve: { id: "work.workforce.proposal.approve", defaultMessage: "Duyệt", description: "Nút duyệt đề xuất" },
  reject: { id: "work.workforce.proposal.reject", defaultMessage: "Từ chối", description: "Nút mở ô từ chối đề xuất" },
  edit: { id: "work.workforce.proposal.edit", defaultMessage: "Sửa", description: "Nút mở ô sửa đề xuất" },
  withdraw: { id: "work.workforce.proposal.withdraw", defaultMessage: "Rút lại", description: "Nút mở ô rút đề xuất" },
  detail: { id: "work.workforce.proposal.detail", defaultMessage: "Chi tiết", description: "Nút mở/đóng chi tiết đề xuất" },
  rejectLabel: { id: "work.workforce.proposal.reject-label", defaultMessage: "Lý do từ chối", description: "Nhãn ô nhập lý do từ chối" },
  rejectHint: { id: "work.workforce.proposal.reject-hint", defaultMessage: "Bắt buộc — người đề xuất sẽ nhận được lý do này.", description: "Gợi ý ô lý do từ chối" },
  rejectPlaceholder: { id: "work.workforce.proposal.reject-placeholder", defaultMessage: "Vì sao đề xuất này chưa phù hợp…", description: "Placeholder ô lý do từ chối" },
  confirmReject: { id: "work.workforce.proposal.confirm-reject", defaultMessage: "Xác nhận từ chối", description: "Nút xác nhận từ chối đề xuất" },
  cancel: { id: "work.workforce.proposal.cancel", defaultMessage: "Bỏ qua", description: "Nút đóng ô thao tác, không làm gì" },
  editNote: { id: "work.workforce.proposal.edit-note", defaultMessage: "Mã loại kỹ năng <code>{id}</code> không đổi được — chỉ sửa lý do và khuôn cấu hình.", description: "Ghi chú khi sửa đề xuất; {id} = mã loại kỹ năng, bọc thẻ <code>" },
  reasonLabel: { id: "work.workforce.proposal.reason-label", defaultMessage: "Lý do", description: "Nhãn ô lý do khi sửa đề xuất" },
  schemaLabel: { id: "work.workforce.proposal.schema-label", defaultMessage: "Khuôn cấu hình (JSON)", description: "Nhãn ô khuôn cấu hình JSON" },
  save: { id: "work.workforce.proposal.save", defaultMessage: "Lưu thay đổi", description: "Nút lưu khi sửa đề xuất" },
  withdrawConfirmText: { id: "work.workforce.proposal.withdraw-confirm-text", defaultMessage: "Rút đề xuất <code>{id}</code>? Sau khi rút, mã này có thể được đề xuất lại.", description: "Câu hỏi xác nhận rút đề xuất; {id} = mã, bọc thẻ <code>" },
  confirmWithdraw: { id: "work.workforce.proposal.confirm-withdraw", defaultMessage: "Xác nhận rút", description: "Nút xác nhận rút đề xuất" },
});

type Panel = "none" | "detail" | "reject" | "edit" | "withdraw";

export function ProposalCard({
  proposal, canReview, isOwner, busy, onApprove, onReject, onEdit, onWithdraw,
}: {
  proposal: SkillTypeProposal;
  /** Hiện nút duyệt/từ chối. Quyền THỰC SỰ ở backend (`skill_type.review`). */
  canReview: boolean;
  isOwner: boolean;
  busy: boolean;
  onApprove: () => void;
  onReject: (reason: string) => void;
  onEdit: (body: EditProposalBody) => void;
  onWithdraw: () => void;
}) {
  const [panel, setPanel] = useState<Panel>("none");
  const [reason, setReason] = useState("");
  const [editReason, setEditReason] = useState(proposal.reason ?? "");
  const [editSchema, setEditSchema] = useState(() => JSON.stringify(proposal.suggested_config_schema ?? {}, null, 2));
  const [formError, setFormError] = useState<string | null>(null);

  const status = proposalStatusChip(proposal.status);
  const pending = proposal.status === "pending";
  const ownerCanManage = isOwner && pending;
  const toggle = (next: Panel) => {
    setFormError(null);
    setPanel((cur) => (cur === next ? "none" : next));
  };

  const submitEdit = () => {
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(editSchema) as Record<string, unknown>;
    } catch {
      setFormError(t(MSG.badJson));
      return;
    }
    setFormError(null);
    onEdit({ reason: editReason.trim(), suggested_config_schema: parsed });
  };

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Badge className={status.cls}>{status.text}</Badge>
            <code className="truncate text-sm font-semibold text-ink">{proposal.proposed_id}</code>
          </div>
          <p className="mt-2 text-sm leading-6 text-muted" data-i18n="user-content">{proposal.reason || t(MSG.noReason)}</p>
          <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
            <span>{tNode(MSG.proposedBy, { who: proposal.proposed_by, b: (chunks) => <strong className="font-medium text-ink">{chunks}</strong> })}</span>
            {proposal.created_at && <span>· {fmtDateTime(proposal.created_at)}</span>}
            {proposal.status === "rejected" && proposal.rejection_reason && (
              <span data-i18n="user-content">{t(MSG.rejectionReason, { reason: proposal.rejection_reason })}</span>
            )}
          </p>
        </div>

        <div className="flex flex-wrap justify-end gap-2">
          {pending && canReview && (
            <>
              <Button onClick={onApprove} disabled={busy}>
                <Check className="h-4 w-4" aria-hidden="true" /> {t(MSG.approve)}
              </Button>
              <Button variant="ghost" onClick={() => toggle("reject")} disabled={busy} aria-expanded={panel === "reject"}>
                <X className="h-4 w-4" aria-hidden="true" /> {t(MSG.reject)}
              </Button>
            </>
          )}
          {ownerCanManage && (
            <>
              <Button variant="ghost" onClick={() => toggle("edit")} disabled={busy} aria-expanded={panel === "edit"}>
                <Pencil className="h-4 w-4" aria-hidden="true" /> {t(MSG.edit)}
              </Button>
              <Button variant="ghost" onClick={() => toggle("withdraw")} disabled={busy} aria-expanded={panel === "withdraw"}>
                <Undo2 className="h-4 w-4" aria-hidden="true" /> {t(MSG.withdraw)}
              </Button>
            </>
          )}
          <Button variant="ghost" onClick={() => toggle("detail")} aria-expanded={panel === "detail"}>
            {panel === "detail"
              ? <ChevronDown className="h-4 w-4" aria-hidden="true" />
              : <ChevronRight className="h-4 w-4" aria-hidden="true" />}
            {t(MSG.detail)}
          </Button>
        </div>
      </div>

      {formError && <div className="mt-4"><ErrorNote message={formError} /></div>}

      {panel === "reject" && (
        <div className="mt-4 border-t border-line-soft pt-4">
          <Field
            label={t(MSG.rejectLabel)}
            id={`reject-reason-${proposal.id}`}
            hint={t(MSG.rejectHint)}
          >
            <textarea
              id={`reject-reason-${proposal.id}`}
              className={TEXTAREA_CLASS}
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder={t(MSG.rejectPlaceholder)}
            />
          </Field>
          <div className="mt-3 flex gap-2">
            <Button variant="danger" disabled={!reason.trim() || busy} onClick={() => onReject(reason.trim())}>
              {t(MSG.confirmReject)}
            </Button>
            <Button variant="ghost" onClick={() => setPanel("none")} disabled={busy}>{t(MSG.cancel)}</Button>
          </div>
        </div>
      )}

      {panel === "edit" && (
        <div className="mt-4 flex flex-col gap-4 border-t border-line-soft pt-4">
          <p className="text-xs text-muted">
            {tNode(MSG.editNote, { id: proposal.proposed_id, code: (chunks) => <code className="text-ink">{chunks}</code> })}
          </p>
          <Field label={t(MSG.reasonLabel)} id={`edit-reason-${proposal.id}`}>
            <textarea
              id={`edit-reason-${proposal.id}`}
              className={TEXTAREA_CLASS}
              rows={3}
              value={editReason}
              onChange={(e) => setEditReason(e.target.value)}
            />
          </Field>
          <Field label={t(MSG.schemaLabel)} id={`edit-schema-${proposal.id}`}>
            <textarea
              id={`edit-schema-${proposal.id}`}
              className={`${TEXTAREA_CLASS} font-mono`}
              rows={8}
              spellCheck={false}
              value={editSchema}
              onChange={(e) => setEditSchema(e.target.value)}
            />
          </Field>
          <div className="flex gap-2">
            <Button onClick={submitEdit} disabled={busy}>{t(MSG.save)}</Button>
            <Button variant="ghost" onClick={() => setPanel("none")} disabled={busy}>{t(MSG.cancel)}</Button>
          </div>
        </div>
      )}

      {panel === "withdraw" && (
        <div className="mt-4 border-t border-line-soft pt-4">
          <p className="text-sm leading-6 text-muted">
            {tNode(MSG.withdrawConfirmText, { id: proposal.proposed_id, code: (chunks) => <code className="text-ink">{chunks}</code> })}
          </p>
          <div className="mt-3 flex gap-2">
            <Button variant="danger" onClick={onWithdraw} disabled={busy}>{t(MSG.confirmWithdraw)}</Button>
            <Button variant="ghost" onClick={() => setPanel("none")} disabled={busy}>{t(MSG.cancel)}</Button>
          </div>
        </div>
      )}

      {panel === "detail" && (
        <div className="mt-4 border-t border-line-soft pt-4">
          <ProposalDetailPanel proposal={proposal} />
        </div>
      )}
    </Card>
  );
}
