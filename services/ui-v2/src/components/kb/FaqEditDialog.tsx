/**
 * Sửa FAQ (spec kb-doc-faq-lifecycle R-10 / UC9, R-10b, R-17; ADR-0055 §6b).
 *
 *  - Mỗi lần lưu là một PHIÊN BẢN mới (bản N → N+1); màn nói trước hiệu lực của bản sửa
 *    (Đã duyệt ⇒ áp dụng tra cứu ngay; Mở / Chờ duyệt ⇒ giữ nguyên trạng thái).
 *  - Gửi `row_version` của bản đang xem; 409 ⇒ "Đã được X xử lý lúc T" + tải lại, KHÔNG
 *    ghi đè chữ người dùng đang sửa.
 *  - 422 cổng bám văn bản ⇒ hiện chỗ lệch; người được server trao `override_gate` nhập
 *    lý do rồi "Vượt cổng & lưu" (D-14). Bản cũ vẫn phục vụ tới khi lưu được.
 *  - Nguyên văn mục văn bản nguồn nằm ngay dưới để đối chiếu số/ngày.
 *
 * `faqId = null` (thêm mới — nơi gọi cũ, vd tạo từ câu chưa trả lời) chuyển sang
 * `FaqAddDialog`: một form thêm, không hai.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { kbFaqApi, faqSectionLabel } from "@/lib/kbFaqApi";
import { MAX_PARAPHRASES, type KbFaq, type KbFaqAction, type KbGateBlocked } from "@/lib/kbFaqTypes";
import { Button, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { FaqParaphraseSuggest } from "@/components/kb/FaqParaphraseSuggest";
import { FaqAddDialog } from "@/components/kb/FaqAddDialog";
import { FaqGatePanel } from "@/components/kb/FaqGatePanel";
import { readWriteError, useFaqRefresh } from "@/components/kb/FaqGateFlow";

/** Ô "Cách hỏi khác" là một chuỗi phân tách bằng `|` — một chỗ tách, một chỗ ghép. */
function splitParaphrases(raw: string): string[] {
  return raw.split("|").map((s) => s.trim()).filter(Boolean);
}

interface Props {
  /** `null` ⇒ thêm mới (`FaqAddDialog`). */
  faqId: number | null;
  /** `allowed_actions` của hàng đang xem — `override_gate` mở lối vượt cổng. */
  allowedActions?: KbFaqAction[];
  /** Chỉ dùng khi thêm mới. */
  defaultDocumentId?: number | null;
  defaultQuestion?: string;
  sourceUnansweredId?: number | null;
  onClose: () => void;
  onSaved?: (faq: KbFaq) => void;
}

const TEXTAREA_CLS =
  "w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function FaqEditDialog(props: Props) {
  if (props.faqId === null) {
    return (
      <FaqAddDialog defaultDocumentId={props.defaultDocumentId} defaultQuestion={props.defaultQuestion}
        sourceUnansweredId={props.sourceUnansweredId} onClose={props.onClose} onSaved={props.onSaved} />
    );
  }
  return <EditExisting {...props} faqId={props.faqId} />;
}

function EditExisting({ faqId, allowedActions, onClose, onSaved }: Props & { faqId: number }) {
  const refresh = useFaqRefresh();
  const detail = useQuery({ queryKey: ["kb", "faq", faqId], queryFn: () => kbFaqApi.getFaq(faqId) });

  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [paraphrases, setParaphrases] = useState("");
  const [error, setError] = useState("");
  const [gate, setGate] = useState<{ blocked: KbGateBlocked; answer: string } | null>(null);
  const [reason, setReason] = useState("");
  // Nạp vào ô nhập MỘT lần cho mỗi bản: lần tải lại sau 409 không xoá chữ đang sửa.
  const [loadedFor, setLoadedFor] = useState<number | null>(null);

  useEffect(() => {
    const row = detail.data;
    if (!row || loadedFor === row.id) return;
    setLoadedFor(row.id);
    setQuestion(row.question);
    setAnswer(row.answer);
    setParaphrases((row.paraphrases ?? []).join(" | "));
  }, [detail.data, loadedFor]);

  const canOverride = (allowedActions ?? []).includes("override_gate");
  const gateStillApplies = !!gate && gate.answer === answer.trim();

  const save = useMutation({
    mutationFn: (): Promise<KbFaq> => kbFaqApi.patchFaq(faqId, {
      question: question.trim(), answer: answer.trim(), paraphrases: splitParaphrases(paraphrases),
      row_version: detail.data?.row_version,
      ...(gateStillApplies && canOverride ? { override_gate: true, override_reason: reason.trim() } : {}),
    }),
    onSuccess: (row) => { refresh(); onSaved?.(row); onClose(); },
    onError: (err) => {
      const failure = readWriteError(err, "Không lưu được FAQ. Kiểm tra lại câu hỏi và đáp án.");
      if (failure.stale) void detail.refetch();
      if (failure.gate) setGate({ blocked: failure.gate, answer: answer.trim() });
      else setError(failure.message);
    },
  });

  const submit = () => {
    setError("");
    if (!question.trim() || !answer.trim()) return setError("Câu hỏi và đáp án không được để trống.");
    if (gateStillApplies && canOverride && !reason.trim()) return setError("Nhập lý do vượt cổng.");
    if (!gateStillApplies) setGate(null);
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
   * Biểu mẫu chỉ hiện sau khi đã nạp xong FAQ: hiện ô nhập lúc còn tải thì dữ liệu về
   * sẽ ghi đè chữ người dùng vừa gõ — chặn ở chỗ render là cách không có cửa sổ đua.
   */
  const row = detail.data;
  const sourceSection = faqSectionLabel(row?.source_section_label, row?.source_section_path);
  const effect = row?.status === "published"
    ? "Áp dụng vào tra cứu ngay, không qua duyệt lại — cổng bám văn bản vẫn kiểm."
    : "FAQ giữ nguyên trạng thái, không trả về người soạn.";

  return (
    <Modal open onClose={onClose} size="lg" title={`Sửa FAQ #${faqId}`}>
      <div className="flex flex-col gap-4">
        {row && (
          <p className="text-xs text-muted">
            Đang sửa bản <strong>{row.revision}</strong> → lưu thành bản {row.revision + 1}. {effect}
          </p>
        )}
        {detail.isLoading && <Spinner label="Đang tải FAQ…" />}
        {detail.isError && <ErrorNote message="Không tải được FAQ này." />}

        {row?.needs_review && (
          <ErrorNote message={"Mục văn bản nguồn đã thay đổi nên FAQ này đang tạm bị gỡ khỏi câu "
            + "trả lời nhanh. Sửa lại cho khớp nguồn rồi lưu, hoặc bấm “Xác nhận vẫn đúng”."} />
        )}

        {row && (
          <>
            <Field id="faq-question" label="Câu hỏi" hint="Chỉ dùng làm khoá tìm kiếm, không hiện như một khẳng định.">
              <TextInput id="faq-question" value={question} onChange={(e) => setQuestion(e.target.value)} />
            </Field>
            <Field id="faq-answer" label="Đáp án">
              <textarea id="faq-answer" className={TEXTAREA_CLS} rows={6} value={answer}
                onChange={(e) => setAnswer(e.target.value)} />
            </Field>
            <Field id="faq-paraphrases" label="Cách hỏi khác" hint="Phân tách bằng dấu |. Chỉ để tìm kiếm.">
              <TextInput id="faq-paraphrases" value={paraphrases}
                onChange={(e) => setParaphrases(e.target.value)}
                placeholder="nghỉ phép mấy ngày | số ngày phép năm" />
            </Field>
            {/* R-11: Tím ĐỀ XUẤT, người chốt — chọn xong mới nối vào ô trên. */}
            <FaqParaphraseSuggest faqId={faqId}
              existingCount={splitParaphrases(paraphrases).length} onAdd={addParaphrases} />
          </>
        )}

        {gate && (
          <FaqGatePanel gate={gate.blocked} canOverride={canOverride} reason={reason} onReason={setReason} />
        )}
        {error && <ErrorNote message={error} />}

        {row && (
          <section className="rounded-xl border border-line-soft bg-card-2 p-3">
            <h4 className="text-xs font-semibold uppercase text-muted">
              Mục văn bản nguồn{sourceSection ? ` · ${sourceSection}` : ""}
            </h4>
            <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap break-words text-xs text-ink">
              {row.source_section_text || "(không lấy được nội dung mục nguồn)"}
            </pre>
            <p className="mt-2 text-xs text-muted">
              {row.unhelpful_in_window}/{row.retract_threshold} lượt 👎 trong{" "}
              {row.retract_window_days} ngày · bản {row.revision}
            </p>
          </section>
        )}

        <div className="flex gap-2">
          {row && (
            <Button onClick={submit} disabled={save.isPending}>
              {save.isPending ? "Đang lưu…" : gateStillApplies && canOverride ? "Vượt cổng & lưu" : "Lưu"}
            </Button>
          )}
          <Button variant="ghost" onClick={onClose}>Huỷ</Button>
        </div>
      </div>
    </Modal>
  );
}
