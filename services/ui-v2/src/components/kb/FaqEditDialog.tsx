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
import { cancelProposalText } from "@/components/kb/FaqCancelProposalBadge";
import { readWriteError, requireFaqRowVersion, saveErrorText, useFaqRefresh } from "@/components/kb/FaqGateFlow";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  saveError: { id: "kb.faq-edit-dialog.save-error", defaultMessage: "Không lưu được FAQ. Kiểm tra lại câu hỏi và đáp án.", description: "Lỗi lưu FAQ" },
  empty: { id: "kb.faq-edit-dialog.empty", defaultMessage: "Câu hỏi và đáp án không được để trống.", description: "Lỗi kiểm tra: thiếu câu hỏi/đáp án" },
  needReason: { id: "kb.faq-edit-dialog.need-reason", defaultMessage: "Nhập lý do vượt cổng.", description: "Lỗi kiểm tra: thiếu lý do vượt cổng" },
  effectPublished: { id: "kb.faq-edit-dialog.effect-published", defaultMessage: "Áp dụng vào tra cứu ngay, không qua duyệt lại — cổng bám văn bản vẫn kiểm.", description: "Hệ quả khi sửa FAQ đã duyệt" },
  effectOther: { id: "kb.faq-edit-dialog.effect-other", defaultMessage: "FAQ giữ nguyên trạng thái, không trả về người soạn.", description: "Hệ quả khi sửa FAQ chưa duyệt" },
  title: { id: "kb.faq-edit-dialog.title", defaultMessage: "Sửa FAQ #{id}", description: "Tiêu đề hộp thoại sửa; {id} = số FAQ" },
  editing: { id: "kb.faq-edit-dialog.editing", defaultMessage: "Đang sửa bản <b>{rev}</b> → lưu thành bản {next}.", description: "Dòng phiên bản đang sửa; {rev}/{next} = số bản, <b> in đậm" },
  loading: { id: "kb.faq-edit-dialog.loading", defaultMessage: "Đang tải FAQ…", description: "Spinner" },
  loadError: { id: "kb.faq-edit-dialog.load-error", defaultMessage: "Không tải được FAQ này.", description: "Lỗi tải FAQ" },
  needsReview: { id: "kb.faq-edit-dialog.needs-review", defaultMessage: "Mục văn bản nguồn đã thay đổi nên FAQ này đang tạm bị gỡ khỏi câu trả lời nhanh. Sửa lại cho khớp nguồn rồi lưu, hoặc bấm “Xác nhận vẫn đúng”.", description: "Cảnh báo FAQ cần xem lại" },
  question: { id: "kb.faq-edit-dialog.question", defaultMessage: "Câu hỏi", description: "Nhãn ô câu hỏi" },
  questionHint: { id: "kb.faq-edit-dialog.question-hint", defaultMessage: "Chỉ dùng làm khoá tìm kiếm, không hiện như một khẳng định.", description: "Gợi ý ô câu hỏi" },
  answer: { id: "kb.faq-edit-dialog.answer", defaultMessage: "Đáp án", description: "Nhãn ô đáp án" },
  paraphrases: { id: "kb.faq-edit-dialog.paraphrases", defaultMessage: "Cách hỏi khác", description: "Nhãn ô cách hỏi khác" },
  paraphrasesHint: { id: "kb.faq-edit-dialog.paraphrases-hint", defaultMessage: "Phân tách bằng dấu |. Chỉ để tìm kiếm.", description: "Gợi ý ô cách hỏi khác" },
  paraphrasesPh: { id: "kb.faq-edit-dialog.paraphrases-ph", defaultMessage: "nghỉ phép mấy ngày | số ngày phép năm", description: "Ví dụ cách hỏi khác" },
  sourceSection: { id: "kb.faq-edit-dialog.source-section", defaultMessage: "Mục văn bản nguồn", description: "Tiêu đề khối mục nguồn" },
  levelsFull: { id: "kb.faq-edit-dialog.levels-full", defaultMessage: "Đáp án đủ các mức theo bảng nguồn", description: "#2789: đáp án chép đủ mọi dòng của bảng/danh sách mức trong mục nguồn" },
  levelsSingleRow: { id: "kb.faq-edit-dialog.levels-single-row", defaultMessage: "Đáp án chỉ có một mức — câu hỏi chưa nêu dòng đó của bảng nguồn", description: "#2789: FAQ (cũ/nhập/sửa tay) trích một dòng của bảng mức mà câu hỏi chưa nêu tên dòng" },
  levelsPartial: { id: "kb.faq-edit-dialog.levels-partial", defaultMessage: "Đáp án chỉ có một phần các mức trong bảng nguồn — kiểm tra câu hỏi và đáp án", description: "#2789: đáp án trích một phần bảng/danh sách có các mức khác nhau nhưng bảng không đều (ô khác kiểu, trùng giá trị…)" },
  levelsOverCap: { id: "kb.faq-edit-dialog.levels-over-cap", defaultMessage: "Đáp án chỉ có một mức trong bảng nguồn (bảng quá dài để chép đủ) — câu hỏi nên nêu đúng dòng đó", description: "#2789: ghi chú khi bảng mức quá trần dòng" },
  levelsSection: { id: "kb.faq-edit-dialog.levels-section", defaultMessage: "Mục văn bản nguồn có nhiều mức khác nhau — kiểm tra câu hỏi và đáp án đã nêu đúng, đủ đối tượng", description: "#2813: ghi chú khi mục nguồn có ≥2 con số cùng loại khác nhau mà luật bảng không đọc được dạng của nó" },
  levelsProse: { id: "kb.faq-edit-dialog.levels-prose", defaultMessage: "Đáp án chỉ có một mức trong câu nguồn nêu nhiều mức — kiểm tra câu hỏi đã nêu đúng đối tượng", description: "#2789: ghi chú khi các mức viết thành câu văn" },
  noSection: { id: "kb.faq-edit-dialog.no-section", defaultMessage: "(không lấy được nội dung mục nguồn)", description: "Khi không lấy được nội dung mục nguồn" },
  feedback: { id: "kb.faq-edit-dialog.feedback", defaultMessage: "{down}/{threshold} lượt 👎 trong {days} ngày · bản {rev}", description: "Thống kê 👎; {down}/{threshold} = số lượt/ngưỡng, {days} = số ngày, {rev} = bản" },
  saving: { id: "kb.faq-edit-dialog.saving", defaultMessage: "Đang lưu…", description: "Nút lưu khi đang lưu" },
  overrideSave: { id: "kb.faq-edit-dialog.override-save", defaultMessage: "Vượt cổng & lưu", description: "Nút lưu kèm vượt cổng" },
  save: { id: "kb.faq-edit-dialog.save", defaultMessage: "Lưu", description: "Nút lưu" },
  cancel: { id: "kb.faq-edit-dialog.cancel", defaultMessage: "Huỷ", description: "Nút huỷ" },
});

/** #2789 — `KbFaqDetail.answer_levels` → its label (`faq_levels.REVIEW_STATES`). */
const LEVELS_MSG = {
  full_block: MSG.levelsFull, single_row: MSG.levelsSingleRow, over_cap: MSG.levelsOverCap,
  prose: MSG.levelsProse, partial: MSG.levelsPartial, section_levels: MSG.levelsSection,
} as const;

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
  const [loaded, setLoaded] = useState<Pick<KbFaq, "id" | "revision" | "row_version"> | null>(null);

  useEffect(() => {
    const row = detail.data;
    if (!row || loaded?.id === row.id) return;
    setLoaded({ id: row.id, revision: row.revision, row_version: row.row_version });
    setQuestion(row.question);
    setAnswer(row.answer);
    setParaphrases((row.paraphrases ?? []).join(" | "));
  }, [detail.data, loaded]);

  const canOverride = (allowedActions ?? []).includes("override_gate");
  const gateStillApplies = !!gate && gate.answer === answer.trim();

  const save = useMutation({
    mutationFn: (override: boolean): Promise<KbFaq> => kbFaqApi.patchFaq(faqId, {
      question: question.trim(), answer: answer.trim(), paraphrases: splitParaphrases(paraphrases),
      row_version: requireFaqRowVersion(loaded?.id === faqId ? loaded.row_version : undefined),
      ...(override ? { override_gate: true, override_reason: reason.trim() } : {}),
    }),
    onSuccess: (row) => { refresh(); onSaved?.(row); onClose(); },
    onError: (err, override) => {
      const failure = readWriteError(err, t(MSG.saveError));
      if (failure.stale) {
        void detail.refetch().then(({ data, isSuccess }) => {
          if (isSuccess && data) setLoaded({ id: data.id, revision: data.revision, row_version: data.row_version });
        });
      }
      if (failure.gate) setGate({ blocked: failure.gate, answer: answer.trim() });
      setError(saveErrorText(failure, override) ?? "");
    },
  });

  const submit = () => {
    setError("");
    if (!question.trim() || !answer.trim()) return setError(t(MSG.empty));
    if (gateStillApplies && canOverride && !reason.trim()) return setError(t(MSG.needReason));
    if (!gateStillApplies) setGate(null);
    save.mutate(gateStillApplies && canOverride);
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
    ? t(MSG.effectPublished)
    : t(MSG.effectOther);

  return (
    <Modal open onClose={onClose} size="lg" title={t(MSG.title, { id: faqId })}>
      <div className="flex flex-col gap-4">
        {row && (
          <p className="text-xs text-muted">
            {tNode(MSG.editing, { rev: loaded?.revision ?? row.revision, next: (loaded?.revision ?? row.revision) + 1, b: (c) => <strong>{c}</strong> })} {effect}
          </p>
        )}
        {detail.isLoading && <Spinner label={t(MSG.loading)} />}
        {detail.isError && <ErrorNote message={t(MSG.loadError)} />}

        {row?.needs_review && (
          <ErrorNote message={row.cancel_proposal ? cancelProposalText(row) : t(MSG.needsReview)} />
        )}

        {row && (
          <>
            <Field id="faq-question" label={t(MSG.question)} hint={t(MSG.questionHint)}>
              <TextInput id="faq-question" value={question} onChange={(e) => setQuestion(e.target.value)} />
            </Field>
            <Field id="faq-answer" label={t(MSG.answer)}>
              <textarea id="faq-answer" className={TEXTAREA_CLS} rows={6} value={answer}
                onChange={(e) => setAnswer(e.target.value)} />
            </Field>
            <Field id="faq-paraphrases" label={t(MSG.paraphrases)} hint={t(MSG.paraphrasesHint)}>
              <TextInput id="faq-paraphrases" value={paraphrases}
                onChange={(e) => setParaphrases(e.target.value)}
                placeholder={t(MSG.paraphrasesPh)} />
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
              {t(MSG.sourceSection)}{sourceSection ? ` · ${sourceSection}` : ""}
            </h4>
            {row.answer_levels && (
              <p className="mt-1 text-xs font-medium text-ink">{t(LEVELS_MSG[row.answer_levels])}</p>
            )}
            <pre className="mt-2 max-h-56 scrollbar-ui overflow-auto whitespace-pre-wrap break-words text-xs text-ink" data-i18n="user-content">
              {row.source_section_text || t(MSG.noSection)}
            </pre>
            <p className="mt-2 text-xs text-muted">
              {t(MSG.feedback, {
                down: row.unhelpful_in_window, threshold: row.retract_threshold,
                days: row.retract_window_days, rev: row.revision,
              })}
            </p>
          </section>
        )}

        <div className="flex gap-2">
          {row && (
            <Button onClick={submit} disabled={save.isPending}>
              {save.isPending ? t(MSG.saving) : gateStillApplies && canOverride ? t(MSG.overrideSave) : t(MSG.save)}
            </Button>
          )}
          <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
        </div>
      </div>
    </Modal>
  );
}
