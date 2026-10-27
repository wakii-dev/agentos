/**
 * Thêm lẻ FAQ (spec kb-doc-faq-lifecycle R-9 / UC13, BR-18; R-26b khi tạo từ câu chưa
 * trả lời).
 *
 *  - **Chỉ văn bản đủ điều kiện**: Chờ hiệu lực / Hiệu lực (hoặc văn bản trước vòng đời)
 *    đã xử lý xong (`status = ready`). Backend vẫn là chốt (409 `DOCUMENT_NOT_ELIGIBLE`).
 *  - **Kết quả theo vai do server quyết**: Cấp 1 thêm ⇒ Chờ duyệt, Cấp 2 ⇒ Đã duyệt; màn
 *    báo đúng trạng thái của hàng server trả.
 *  - **Nghi trùng không chặn**: `warnings[]` hiện sau khi lưu, FAQ vẫn được tạo.
 *  - **Cổng bám văn bản** (422) hiện chỗ lệch; vượt cổng chỉ khi người này giữ bước cuối
 *    của chuỗi duyệt danh mục văn bản đó (`can_act` của bước `is_final` — dữ liệu server).
 */
import { useEffect, useId, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { faqStatusLabel, kbFaqApi } from "@/lib/kbFaqApi";
import { kbApi } from "@/lib/kbApi";
import type { KbFaq, KbFaqCreated, KbGateBlocked } from "@/lib/kbFaqTypes";
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { FaqGatePanel } from "@/components/kb/FaqGatePanel";
import { readWriteError, useFaqRefresh } from "@/components/kb/FaqGateFlow";

const FIELD_CLS =
  "w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
const DEBOUNCE_MS = 300;

/**
 * BR-18 — văn bản NGƯỜI XEM thêm FAQ được: server trao `add_faq` trong `allowed_actions`
 * (cùng luật cửa `POST /kb/faq` — trạng thái, phòng ban, cấp, có phạm vi áp dụng).
 */
export const isAddEligible = (d: KbLifecycleDocument) => (d.allowed_actions ?? []).includes("add_faq");

const docLine = (d: KbLifecycleDocument) =>
  [d.display_code || d.doc_code, d.title].filter(Boolean).join(" · ") + (d.serving ? " (đang tra cứu)" : "");

export function FaqAddDialog({
  defaultDocumentId, defaultQuestion, sourceUnansweredId, onClose, onSaved,
}: {
  defaultDocumentId?: number | null;
  defaultQuestion?: string;
  sourceUnansweredId?: number | null;
  onClose: () => void;
  onSaved?: (faq: KbFaq) => void;
}) {
  const refresh = useFaqRefresh();
  const searchId = useId();
  const docId = useId();
  const [term, setTerm] = useState("");
  const [debounced, setDebounced] = useState("");
  const [documentId, setDocumentId] = useState(defaultDocumentId ? String(defaultDocumentId) : "");
  const [question, setQuestion] = useState(defaultQuestion ?? "");
  const [answer, setAnswer] = useState("");
  const [error, setError] = useState("");
  const [gate, setGate] = useState<{ blocked: KbGateBlocked; answer: string } | null>(null);
  const [reason, setReason] = useState("");
  const [created, setCreated] = useState<KbFaqCreated | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(term.trim()), DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [term]);

  const docs = useQuery({
    queryKey: ["kb", "documents", "faq-add", debounced],
    queryFn: () => kbApi.listDocuments({ status: "ready", q: debounced || undefined, limit: 50 }),
  });
  const eligible = (docs.data?.documents ?? []).filter(isAddEligible);
  const picked = eligible.find((d) => String(d.id) === documentId);
  const chain = useQuery({
    queryKey: ["kb", "approval", "chain", picked?.category_slug ?? ""],
    queryFn: () => kbFaqApi.approvalChain(picked?.category_slug ?? ""),
    enabled: !!gate && !!picked,
  });
  const canOverride = (chain.data?.stages ?? []).some((s) => s.is_final && s.can_act);

  const save = useMutation({
    mutationFn: (override: boolean) => kbFaqApi.createFaq({
      question: question.trim(), answer: answer.trim(), source_document_id: Number(documentId),
      source_unanswered_id: sourceUnansweredId ?? undefined,
      ...(override ? { override_gate: true, override_reason: reason.trim() } : {}),
    }),
    onSuccess: (row) => {
      refresh();
      onSaved?.(row);
      if ((row.warnings ?? []).length > 0) setCreated(row);
      else onClose();
    },
    onError: (err) => {
      const failure = readWriteError(err, "Không thêm được FAQ.");
      if (failure.gate) setGate({ blocked: failure.gate, answer: answer.trim() });
      else setError(failure.message);
    },
  });

  const submit = () => {
    setError("");
    if (!/^\d+$/.test(documentId)) return setError("Chọn văn bản gốc — FAQ thêm lẻ luôn phải dẫn nguồn.");
    if (!question.trim() || !answer.trim()) return setError("Câu hỏi và câu trả lời đều bắt buộc.");
    const gateStillApplies = gate && gate.answer === answer.trim();
    if (gateStillApplies && canOverride && !reason.trim()) return setError("Nhập lý do vượt cổng.");
    if (!gateStillApplies) setGate(null);
    save.mutate(!!gateStillApplies && canOverride);
  };

  if (created) {
    return (
      <Modal open onClose={onClose} title="Đã thêm FAQ"
        footer={<Button onClick={onClose}>Đóng</Button>}>
        <div className="flex flex-col gap-2 text-sm" role="status">
          <p className="text-ink">FAQ #{created.id} → <strong>{faqStatusLabel(created.status)}</strong>.</p>
          {(created.warnings ?? []).map((w) => (
            <p key={`${w.code}-${w.faq_id}`} className="rounded-xl bg-status-warn-bg px-3 py-2 text-status-warn">
              Nghi trùng: {w.message_vi} (FAQ #{w.faq_id}). Không chặn lưu.
            </p>
          ))}
        </div>
      </Modal>
    );
  }

  return (
    <Modal open onClose={onClose} size="lg" title="Thêm FAQ"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Huỷ bỏ</Button>
          <Button onClick={submit} disabled={save.isPending}>
            {gate && canOverride ? "Vượt cổng & lưu" : "Lưu"}
          </Button>
        </>
      }>
      <div className="flex flex-col gap-4">
        <p className="text-xs text-muted">
          Nhân viên soạn thêm: FAQ vào Chờ duyệt. Trưởng bộ phận thêm: FAQ vào thẳng Đã duyệt
          (qua cổng bám văn bản).
        </p>
        {sourceUnansweredId != null && (
          <div className="rounded-xl bg-status-info-bg px-4 py-3 text-sm text-status-info" role="status">
            Tạo từ câu chưa trả lời #{sourceUnansweredId}. Câu hỏi này chỉ được đánh dấu “đã xử lý”
            sau khi FAQ qua bước duyệt cuối.
          </div>
        )}
        <Field id={searchId} label="Tìm văn bản gốc">
          <TextInput id={searchId} type="search" value={term} onChange={(e) => setTerm(e.target.value)}
            placeholder="Gõ mã hoặc tên văn bản" />
        </Field>
        <Field id={docId} label="Văn bản gốc"
          hint="Chỉ hiện văn bản Chờ hiệu lực / Hiệu lực đã xử lý xong.">
          <select id={docId} className={FIELD_CLS} value={documentId}
            onChange={(e) => { setDocumentId(e.target.value); setGate(null); }}>
            <option value="">— Chọn văn bản —</option>
            {documentId && !picked && <option value={documentId}>Văn bản #{documentId}</option>}
            {eligible.map((d) => <option key={d.id} value={String(d.id)}>{docLine(d)}</option>)}
          </select>
        </Field>
        <Field id="faq-add-question" label="Câu hỏi">
          <TextInput id="faq-add-question" value={question} onChange={(e) => setQuestion(e.target.value)} />
        </Field>
        <Field id="faq-add-answer" label="Câu trả lời">
          <textarea id="faq-add-answer" className={FIELD_CLS} rows={5} value={answer}
            onChange={(e) => setAnswer(e.target.value)} />
        </Field>
        {gate && (
          <FaqGatePanel gate={gate.blocked} canOverride={canOverride} reason={reason} onReason={setReason} />
        )}
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
