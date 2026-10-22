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
import { kbFaqApi, faqErrorMessage, faqSectionLabel } from "@/lib/kbFaqApi";
import { MAX_PARAPHRASES, type KbFaq } from "@/lib/kbFaqTypes";
import { Button, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { FaqParaphraseSuggest } from "@/components/kb/FaqParaphraseSuggest";

/** Ô "Cách hỏi khác" là một chuỗi phân tách bằng `|` — một chỗ tách, một chỗ ghép. */
function splitParaphrases(raw: string): string[] {
  return raw.split("|").map((s) => s.trim()).filter(Boolean);
}

interface Props {
  /** `null` ⇒ thêm mới (cần chọn văn bản nguồn). */
  faqId: number | null;
  /** Văn bản nguồn mặc định khi thêm mới. */
  defaultDocumentId?: number | null;
  /**
   * R-26b — câu hỏi điền sẵn khi tạo FAQ từ một câu chưa trả lời. Chỉ là GIÁ TRỊ
   * ĐẦU của ô nhập: người soạn sửa lại thoải mái trước khi lưu.
   */
  defaultQuestion?: string;
  /**
   * R-26b — id dòng `kb_unanswered` mà FAQ này trả lời. Gửi kèm lúc tạo để backend
   * nối hai thứ lại; dòng backlog CHỈ chuyển "đã xử lý" sau bước duyệt cuối.
   */
  sourceUnansweredId?: number | null;
  onClose: () => void;
  onSaved?: (faq: KbFaq) => void;
}

const TEXTAREA_CLS =
  "w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function FaqEditDialog({
  faqId, defaultDocumentId, defaultQuestion, sourceUnansweredId, onClose, onSaved,
}: Props) {
  const qc = useQueryClient();
  const isNew = faqId === null;

  const detail = useQuery({
    queryKey: ["kb", "faq", faqId],
    queryFn: () => kbFaqApi.getFaq(faqId as number),
    enabled: !isNew,
  });

  // Câu hỏi điền sẵn là GIÁ TRỊ ĐẦU (R-26b), không phải giá trị bị khoá: dùng làm
  // state ban đầu nên người soạn sửa được, và không có effect nào ghi đè lại nó.
  const [question, setQuestion] = useState(defaultQuestion ?? "");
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
      const list = splitParaphrases(paraphrases);
      if (isNew) {
        return kbFaqApi.createFaq({
          question: question.trim(),
          answer: answer.trim(),
          source_document_id: Number(documentId),
          paraphrases: list,
          source_unanswered_id: sourceUnansweredId ?? undefined,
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
   * Nối các cách hỏi người duyệt vừa chọn từ gợi ý (R-11): bỏ trùng (so không phân
   * biệt hoa-thường) và cắt theo trần 10 của backend, để lưu không bị 422 vì một
   * việc FE biết trước.
   */
  const addParaphrases = (chosen: string[]) => {
    const current = splitParaphrases(paraphrases);
    const seen = new Set(current.map((p) => p.toLowerCase()));
    for (const item of chosen) {
      const key = item.toLowerCase();
      if (!seen.has(key) && current.length < MAX_PARAPHRASES) {
        current.push(item);
        seen.add(key);
      }
    }
    setParaphrases(current.join(" | "));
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
  const sourceSection = faqSectionLabel(
    detail.data?.source_section_label, detail.data?.source_section_path);

  return (
    // Overlay chung (Modal: focus-trap, Esc, aria-modal) như mọi hộp thoại KB khác.
    // Trước đây là Card nằm giữa trang: mở từ hàng chờ duyệt dài thì form hiện
    // ngoài màn hình ⇒ người duyệt bấm "Sửa" mà không thấy gì (CI 19/10).
    <Modal open onClose={onClose} size="lg"
      title={isNew ? "Thêm FAQ thủ công" : `Sửa FAQ #${faqId}`}>
      <div className="flex flex-col gap-4">
        <p className="text-xs text-muted">
          Đáp án được sửa tay không cần trích nguyên văn, nhưng mọi số và ngày trong đáp
          án phải có trong mục văn bản nguồn — nếu không, hệ thống sẽ không cho lưu.
        </p>

        {!isNew && detail.isLoading && <Spinner label="Đang tải FAQ…" />}
        {!isNew && detail.isError && <ErrorNote message="Không tải được FAQ này." />}
        {error && <ErrorNote message={error} />}

        {/* R-26b — nói rõ hai điều người soạn hay hiểu sai: FAQ này KHÔNG trả lời
            ngay (phải qua chuỗi duyệt), và câu chưa trả lời chỉ hết nằm trong backlog
            sau bước duyệt CUỐI, không phải khi lưu. */}
        {isNew && sourceUnansweredId != null && (
          <div className="rounded-xl bg-status-info-bg px-4 py-3 text-sm text-status-info" role="status">
            Tạo từ câu chưa trả lời #{sourceUnansweredId}. FAQ mới vào hàng chờ duyệt như mọi
            FAQ khác — câu hỏi này chỉ được đánh dấu “đã xử lý” sau khi FAQ qua bước duyệt cuối.
          </div>
        )}

        {!isNew && detail.data?.needs_review && (
          <ErrorNote
            message={
              "Mục văn bản nguồn đã thay đổi nên FAQ này đang tạm bị gỡ khỏi câu trả lời " +
              "nhanh. Sửa lại cho khớp nguồn rồi lưu, hoặc bấm “Xác nhận vẫn đúng”."
            }
          />
        )}

        {/* R-6: người soạn phải thấy ĐÚNG yêu cầu của người duyệt ngay trên form sửa. */}
        {!isNew && detail.data?.status === "changes_requested" && detail.data.review_note && (
          <div className="rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="status">
            <span className="font-semibold">Người duyệt yêu cầu chỉnh sửa: </span>
            {detail.data.review_note}
            <span className="mt-1 block text-xs">
              Lưu lại sẽ đưa FAQ về hàng chờ duyệt (không tự xuất bản).
            </span>
          </div>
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

            {/* R-11: Tím ĐỀ XUẤT, người chốt — chỉ có ở FAQ đã tồn tại (cần nội
                dung đã lưu để sinh gợi ý). Chọn xong mới nối vào ô trên, lưu mới có
                hiệu lực: không có chữ nào vào khoá tìm kiếm mà không qua con người. */}
            {!isNew && (
              <FaqParaphraseSuggest
                faqId={faqId as number}
                existingCount={splitParaphrases(paraphrases).length}
                onAdd={addParaphrases}
              />
            )}
          </>
        )}

        {!isNew && detail.data && (
          <section className="rounded-xl border border-line-soft bg-card-2 p-3">
            <h4 className="text-xs font-semibold uppercase text-muted">
              {/* Nhãn mục nguồn ĐÃ RESOLVE của backend (`source_section_label`) — không
                  phải thang mục thô, và không phải nhãn của dòng FAQ (mục có thể đã
                  được gắn lại, hoặc xác thực rơi về cả văn bản). */}
              Mục văn bản nguồn{sourceSection ? ` · ${sourceSection}` : ""}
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
      </div>
    </Modal>
  );
}
