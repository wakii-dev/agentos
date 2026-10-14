/**
 * Form sửa / thêm FAQ (spec R-28 · T-21; ADR-0055 §6b).
 *
 * Hai điều người sửa PHẢI thấy, nên đều nằm trên cùng một màn:
 *  1. **nguyên văn mục văn bản nguồn** — để đối chiếu số/ngày trước khi lưu;
 *  2. **lý do không lưu được** — backend kiểm số/ngày bằng cùng verifier với T2 và
 *     trả 422 kèm câu tiếng Việt; ở đây hiện NGUYÊN VĂN, không rút gọn, vì đó là
 *     thông tin hành động được (sửa lại số cho khớp nguồn).
 *
 * Lưu xong ⇒ `origin='manual'`: lần sinh lại tự động sẽ KHÔNG ghi đè nữa.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { kbFaqApi, faqErrorMessage } from "@/lib/kbFaqApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import { Button, Card, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";

interface Props {
  /** `null` ⇒ thêm mới (cần chọn văn bản nguồn). */
  faqId: number | null;
  /** Văn bản nguồn mặc định khi thêm mới. */
  defaultDocumentId?: number | null;
  onClose: () => void;
  onSaved?: (faq: KbFaq) => void;
}

const TEXTAREA_CLS =
  "w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function FaqEditDialog({ faqId, defaultDocumentId, onClose, onSaved }: Props) {
  const qc = useQueryClient();
  const isNew = faqId === null;

  const detail = useQuery({
    queryKey: ["kb", "faq", faqId],
    queryFn: () => kbFaqApi.getFaq(faqId as number),
    enabled: !isNew,
  });

  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [paraphrases, setParaphrases] = useState("");
  const [documentId, setDocumentId] = useState(String(defaultDocumentId ?? ""));
  const [error, setError] = useState("");

  useEffect(() => {
    const row = detail.data;
    if (!row) return;
    setQuestion(row.question);
    setAnswer(row.answer);
    setParaphrases((row.paraphrases ?? []).join(" | "));
    setDocumentId(String(row.source_document_id ?? ""));
  }, [detail.data]);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["kb", "faq"] });
    qc.invalidateQueries({ queryKey: ["kb", "gate-log"] });
  };

  const save = useMutation({
    mutationFn: async (): Promise<KbFaq> => {
      const list = paraphrases.split("|").map((s) => s.trim()).filter(Boolean);
      if (isNew) {
        return kbFaqApi.createFaq({
          question: question.trim(),
          answer: answer.trim(),
          source_document_id: Number(documentId),
          paraphrases: list,
        });
      }
      return kbFaqApi.patchFaq(faqId as number, {
        question: question.trim(),
        answer: answer.trim(),
        paraphrases: list,
      });
    },
    onSuccess: (row) => {
      refresh();
      onSaved?.(row);
      onClose();
    },
    onError: (err) =>
      setError(faqErrorMessage(err, "Không lưu được FAQ. Kiểm tra lại câu hỏi và đáp án.")),
  });

  const submit = () => {
    setError("");
    if (!question.trim() || !answer.trim()) {
      setError("Câu hỏi và đáp án không được để trống.");
      return;
    }
    if (isNew && !/^\d+$/.test(documentId.trim())) {
      setError("Nhập mã văn bản nguồn (số) — FAQ thủ công luôn phải dẫn nguồn.");
      return;
    }
    save.mutate();
  };

  /**
   * Khi SỬA, biểu mẫu chỉ được hiện sau khi đã nạp xong FAQ.
   *
   * Nếu hiện ô nhập ngay lúc còn đang tải thì `useEffect` ở trên sẽ ghi đè chữ
   * người dùng vừa gõ khi dữ liệu về (tệ hơn: gõ đúng lúc nạp xong thì chữ mới
   * bị NỐI vào câu cũ). Chặn ở ngay chỗ render là cách duy nhất không có cửa sổ
   * đua — không phải nhắc người dùng "chờ một chút".
   */
  const ready = isNew || !!detail.data;

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-ink">
            {isNew ? "Thêm FAQ thủ công" : `Sửa FAQ #${faqId}`}
          </h3>
          <p className="mt-1 text-xs text-muted">
            Đáp án được sửa tay không cần trích nguyên văn, nhưng mọi số và ngày trong đáp
            án phải có trong mục văn bản nguồn — nếu không, hệ thống sẽ không cho lưu.
          </p>
        </div>
        <Button variant="ghost" onClick={onClose} className="shrink-0">Đóng</Button>
      </div>

      {!isNew && detail.isLoading && <Spinner label="Đang tải FAQ…" />}
      {!isNew && detail.isError && <ErrorNote message="Không tải được FAQ này." />}
      {error && <ErrorNote message={error} />}

      {!isNew && detail.data?.needs_review && (
        <ErrorNote
          message={
            "Mục văn bản nguồn đã thay đổi nên FAQ này đang tạm bị gỡ khỏi câu trả lời " +
            "nhanh. Sửa lại cho khớp nguồn rồi lưu, hoặc bấm “Xác nhận vẫn đúng”."
          }
        />
      )}

      {isNew && (
        <Field id="faq-doc-id" label="Mã văn bản nguồn" hint="Bắt buộc — FAQ phải dẫn được về văn bản.">
          <TextInput
            id="faq-doc-id"
            value={documentId}
            onChange={(e) => setDocumentId(e.target.value)}
            inputMode="numeric"
            placeholder="ví dụ: 12"
          />
        </Field>
      )}

      {ready && (
        <>
          <Field id="faq-question" label="Câu hỏi" hint="Chỉ dùng làm khoá tìm kiếm, không hiện như một khẳng định.">
            <TextInput id="faq-question" value={question} onChange={(e) => setQuestion(e.target.value)} />
          </Field>

          <Field id="faq-answer" label="Đáp án">
            <textarea
              id="faq-answer"
              className={TEXTAREA_CLS}
              rows={6}
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
            />
          </Field>

          <Field id="faq-paraphrases" label="Cách hỏi khác" hint="Phân tách bằng dấu |. Chỉ để tìm kiếm.">
            <TextInput
              id="faq-paraphrases"
              value={paraphrases}
              onChange={(e) => setParaphrases(e.target.value)}
              placeholder="nghỉ phép mấy ngày | số ngày phép năm"
            />
          </Field>
        </>
      )}

      {!isNew && detail.data && (
        <section className="rounded-xl border border-line-soft bg-card-2 p-3">
          <h4 className="text-xs font-semibold uppercase text-muted">
            Mục văn bản nguồn{detail.data.source_section_path ? ` · ${detail.data.source_section_path}` : ""}
          </h4>
          <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap break-words text-xs text-ink">
            {detail.data.source_section_text || "(không lấy được nội dung mục nguồn)"}
          </pre>
          <p className="mt-2 text-xs text-muted">
            {detail.data.unhelpful_in_window}/{detail.data.retract_threshold} lượt 👎 trong{" "}
            {detail.data.retract_window_days} ngày · bản {detail.data.revision}
          </p>
        </section>
      )}

      <div className="flex gap-2">
        {ready && (
          <Button onClick={submit} disabled={save.isPending}>
            {save.isPending ? "Đang lưu…" : "Lưu"}
          </Button>
        )}
        <Button variant="ghost" onClick={onClose}>Huỷ</Button>
      </div>
    </Card>
  );
}
