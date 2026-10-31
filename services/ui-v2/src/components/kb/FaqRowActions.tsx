/**
 * Nút thao tác của MỘT hàng FAQ — dùng chung cho cây Văn bản → FAQ, tab FAQ và hàng
 * chờ duyệt (spec kb-doc-faq-lifecycle R-3, R-7, R-8, R-10b, R-17).
 *
 * **Nút đến TỪ SERVER** (`allowed_actions`, R-12 / R-25): màn render đúng tập đó, không
 * suy quyền từ `status` hay vai. `override_gate` không phải nút — nó mở lối "Vượt cổng"
 * trong hộp thoại khi cổng chặn. `request_changes` (trả về Cấp 1) và `delete` không còn
 * bề mặt: chuỗi 2 cấp không trả lại, FAQ không bị xoá (R-2, R-3). v2 R-34: thao tác cũ
 * `retract` / `restore` / `acknowledge` (Thu hồi kiểu cũ · Khôi phục · Xác nhận vẫn đúng)
 * KHÔNG có nút ở bất kỳ màn nào, kể cả khi server cũ còn gửi chúng (nghiệm thu §6 #13).
 *
 * Mọi lần ghi gửi `row_version` của hàng đang xem; 409 / 422 đi qua `FaqGateFlow`.
 */
import { useState } from "react";
import { faqActionLabel, faqStatusLabel } from "@/lib/kbFaqApi";
import type { KbFaq, KbFaqAction, KbGateBlocked } from "@/lib/kbFaqTypes";
import { faqCodeOf } from "@/lib/kbFaqLabels";
import { Button } from "@/components/ui";
import { FaqCancelDialog } from "@/components/kb/FaqCancelDialog";
import { FaqGateDialog } from "@/components/kb/FaqGateDialog";
import { FaqRemoveDialog } from "@/components/kb/FaqRemoveDialog";
import { useFaqApprove } from "@/components/kb/FaqGateFlow";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  actionAria: { id: "kb.faq-row-actions.action-aria", defaultMessage: "{action} FAQ #{id}", description: "aria-label nút thao tác trên một FAQ; {action} là tên thao tác" },
  approvePublish: { id: "kb.faq-row-actions.approve-publish", defaultMessage: "Duyệt & phát hành", description: "Nút duyệt ở bước cuối" },
  approveDirect: { id: "kb.faq-row-actions.approve-direct", defaultMessage: "Duyệt thẳng", description: "Nút Cấp 2 duyệt thẳng FAQ đang Mở" },
  approvePublishAria: { id: "kb.faq-row-actions.approve-publish-aria", defaultMessage: "Duyệt và phát hành", description: "aria-label nút duyệt ở bước cuối" },
});

const BTN = "px-2 py-1 text-xs";

export interface FaqRowActionsProps {
  row: KbFaq;
  /** Mã hiển thị (VB-…-Fnnn); thiếu ⇒ `display_code` của hàng (server). */
  code?: string;
  /** Ở bước cuối của hàng chờ: nút duyệt nói rõ hệ quả. */
  finalStage?: boolean;
  onEdit?: (faqId: number, row: KbFaq) => void;
}

export function FaqRowActions({ row, code, finalStage, onEdit }: FaqRowActionsProps) {
  // R-2 — trạng thái do server tính (`review_state`), không suy từ chuỗi duyệt ở FE.
  const state = row.review_state ?? null;
  const actions: KbFaqAction[] = row.allowed_actions ?? [];
  const has = (a: KbFaqAction) => actions.includes(a);
  const label = code ?? faqCodeOf(row);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [gate, setGate] = useState<KbGateBlocked | null>(null);
  const [dialog, setDialog] = useState<"cancel" | "remove" | null>(null);

  const done = (saved: KbFaq) => setNotice(`${label} → ${faqStatusLabel(saved.status)}.`);
  const approve = useFaqApprove(row, {
    onDone: done,
    onError: (failure) => (failure.gate ? setGate(failure.gate) : setError(failure.message)),
  });

  const busy = approve.isPending;
  const reset = () => { setError(""); setNotice(""); };

  // Cấp 2 duyệt ở Mở = "Duyệt thẳng" (vào Đã duyệt) — biết được nhờ server trao
  // `override_gate` (chỉ người giữ bước cuối có), không nhờ đoán vai.
  const approveText = finalStage ? t(MSG.approvePublish)
    : state === "open" && has("override_gate") ? t(MSG.approveDirect) : faqActionLabel("approve");
  const approveAria = finalStage ? t(MSG.approvePublishAria) : approveText;

  const btn = (kind: string, text: string, onClick: () => void,
    variant: "ghost" | "danger" | "primary" = "ghost", aria = text) => (
    <Button key={kind} variant={variant} className={BTN} disabled={busy}
      onClick={() => { reset(); onClick(); }}
      aria-label={t(MSG.actionAria, { action: aria, id: String(row.id) })} data-testid={`faq-action-${kind}-${row.id}`}>
      {text}
    </Button>
  );

  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap gap-1">
        {has("approve") && btn("approve", approveText, () => approve.mutate(undefined), "primary", approveAria)}
        {has("edit") && onEdit && btn("edit", faqActionLabel("edit"), () => onEdit(row.id, row))}
        {has("cancel") && btn("cancel", faqActionLabel("cancel"), () => setDialog("cancel"), "danger")}
        {has("remove") && btn("remove", faqActionLabel("remove"), () => setDialog("remove"), "danger")}
      </div>
      {error && <p className="max-w-xs text-xs text-status-err" role="alert">{error}</p>}
      {notice && <p className="max-w-xs text-xs text-status-ok" role="status">{notice}</p>}

      {gate && (
        <FaqGateDialog row={row} gate={gate} code={label} onClose={() => setGate(null)}
          onEdit={onEdit ? () => onEdit(row.id, row) : undefined} onDone={done} />
      )}
      {dialog === "cancel" && (
        <FaqCancelDialog row={row} code={label} state={state} onClose={() => setDialog(null)} />
      )}
      {dialog === "remove" && (
        <FaqRemoveDialog row={row} code={label} onClose={() => setDialog(null)} />
      )}
    </div>
  );
}
