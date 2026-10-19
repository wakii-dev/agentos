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
import {
  type EditProposalBody, proposalStatusChip, type SkillTypeProposal,
} from "@/lib/workforceApi";
import { ProposalDetailPanel } from "@/components/workforce/ProposalDetailPanel";

const TEXTAREA_CLASS =
  "w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition placeholder:text-muted " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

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
      setFormError("Khuôn cấu hình không phải JSON hợp lệ — kiểm tra lại dấu ngoặc và dấu phẩy.");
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
          <p className="mt-2 text-sm leading-6 text-muted">{proposal.reason || "(không ghi lý do)"}</p>
          <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
            <span>Người đề xuất: <strong className="font-medium text-ink">{proposal.proposed_by}</strong></span>
            {proposal.created_at && <span>· {fmtDateTime(proposal.created_at)}</span>}
            {proposal.status === "rejected" && proposal.rejection_reason && (
              <span>· Lý do từ chối: {proposal.rejection_reason}</span>
            )}
          </p>
        </div>

        <div className="flex flex-wrap justify-end gap-2">
          {pending && canReview && (
            <>
              <Button onClick={onApprove} disabled={busy}>
                <Check className="h-4 w-4" aria-hidden="true" /> Duyệt
              </Button>
              <Button variant="ghost" onClick={() => toggle("reject")} disabled={busy} aria-expanded={panel === "reject"}>
                <X className="h-4 w-4" aria-hidden="true" /> Từ chối
              </Button>
            </>
          )}
          {ownerCanManage && (
            <>
              <Button variant="ghost" onClick={() => toggle("edit")} disabled={busy} aria-expanded={panel === "edit"}>
                <Pencil className="h-4 w-4" aria-hidden="true" /> Sửa
              </Button>
              <Button variant="ghost" onClick={() => toggle("withdraw")} disabled={busy} aria-expanded={panel === "withdraw"}>
                <Undo2 className="h-4 w-4" aria-hidden="true" /> Rút lại
              </Button>
            </>
          )}
          <Button variant="ghost" onClick={() => toggle("detail")} aria-expanded={panel === "detail"}>
            {panel === "detail"
              ? <ChevronDown className="h-4 w-4" aria-hidden="true" />
              : <ChevronRight className="h-4 w-4" aria-hidden="true" />}
            Chi tiết
          </Button>
        </div>
      </div>

      {formError && <div className="mt-4"><ErrorNote message={formError} /></div>}

      {panel === "reject" && (
        <div className="mt-4 border-t border-line-soft pt-4">
          <Field
            label="Lý do từ chối"
            id={`reject-reason-${proposal.id}`}
            hint="Bắt buộc — người đề xuất sẽ nhận được lý do này."
          >
            <textarea
              id={`reject-reason-${proposal.id}`}
              className={TEXTAREA_CLASS}
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Vì sao đề xuất này chưa phù hợp…"
            />
          </Field>
          <div className="mt-3 flex gap-2">
            <Button variant="danger" disabled={!reason.trim() || busy} onClick={() => onReject(reason.trim())}>
              Xác nhận từ chối
            </Button>
            <Button variant="ghost" onClick={() => setPanel("none")} disabled={busy}>Bỏ qua</Button>
          </div>
        </div>
      )}

      {panel === "edit" && (
        <div className="mt-4 flex flex-col gap-4 border-t border-line-soft pt-4">
          <p className="text-xs text-muted">
            Mã loại kỹ năng <code className="text-ink">{proposal.proposed_id}</code> không đổi được — chỉ sửa lý do và khuôn cấu hình.
          </p>
          <Field label="Lý do" id={`edit-reason-${proposal.id}`}>
            <textarea
              id={`edit-reason-${proposal.id}`}
              className={TEXTAREA_CLASS}
              rows={3}
              value={editReason}
              onChange={(e) => setEditReason(e.target.value)}
            />
          </Field>
          <Field label="Khuôn cấu hình (JSON)" id={`edit-schema-${proposal.id}`}>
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
            <Button onClick={submitEdit} disabled={busy}>Lưu thay đổi</Button>
            <Button variant="ghost" onClick={() => setPanel("none")} disabled={busy}>Bỏ qua</Button>
          </div>
        </div>
      )}

      {panel === "withdraw" && (
        <div className="mt-4 border-t border-line-soft pt-4">
          <p className="text-sm leading-6 text-muted">
            Rút đề xuất <code className="text-ink">{proposal.proposed_id}</code>? Sau khi rút, mã này có thể được đề xuất lại.
          </p>
          <div className="mt-3 flex gap-2">
            <Button variant="danger" onClick={onWithdraw} disabled={busy}>Xác nhận rút</Button>
            <Button variant="ghost" onClick={() => setPanel("none")} disabled={busy}>Bỏ qua</Button>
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
