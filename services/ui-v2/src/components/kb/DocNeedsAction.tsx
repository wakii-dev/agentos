/**
 * Chip "Cần xử lý · n" của tab Văn bản (spec kb-doc-faq-lifecycle v2 R-48, R-49): thay tab
 * "Cảnh báo" cũ, dùng lại `GET /kb/warnings` (R-15 vẫn đạt bằng chính chip + danh sách này).
 *
 * n = số VĂN BẢN khác nhau có ít nhất một cảnh báo (server tính cảnh báo, FE chỉ đếm khác
 * nhau). Bật chip ⇒ danh sách cảnh báo (`WarningsList`) thay bảng văn bản: `GET /kb/documents`
 * không lọc được theo danh sách id, nên lọc trang hiện tại sẽ sót văn bản ở trang khác.
 *
 * Chip "Chờ duyệt OCR · n" (#3123): n là CHÍNH số trên badge của tab Văn bản (cùng truy vấn
 * `/kb/worklist/counts`); bấm ⇒ ô lọc Trạng thái = Chờ duyệt OCR, tức đúng điều kiện server
 * dùng để đếm. Không có việc (n = 0) và không đang lọc ⇒ không hiện chip.
 */
import { useQuery } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { kbWorklistApi } from "@/lib/kbWorklistApi";
import { docLifecycleLabel } from "@/lib/kbLabels";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { cn } from "@/lib/format";
import { ErrorNote, Spinner } from "@/components/ui";
import { WarningsList } from "@/components/kb/WarningsList";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  chip: { id: "kb.doc-needs-action.chip", defaultMessage: "Cần xử lý", description: "Chip lọc" },
  loading: { id: "kb.doc-needs-action.loading", defaultMessage: "Đang tải văn bản cần xử lý…", description: "Spinner" },
  error: { id: "kb.doc-needs-action.error", defaultMessage: "Không tải được danh sách cần xử lý — vui lòng thử lại.", description: "Lỗi" },
});

/** Cùng khoá với danh sách cảnh báo không lọc — làm tươi chung với mọi lần ghi văn bản. */
const WARNINGS_KEY = ["kb", "warnings", "list", ""] as const;

function useWarnings() {
  return useQuery({ queryKey: WARNINGS_KEY, queryFn: () => kbLifecycleApi.listWarnings({}) });
}

const chipClass = (on: boolean) => cn(
  "cursor-pointer rounded-full border px-3 py-1.5 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
  on ? "border-accent bg-accent/10 text-accent" : "border-line bg-card text-ink hover:border-accent/35",
);

/** Trạng thái văn bản mà badge của tab đếm. */
export const DOC_WORK_STATE = "ocr_review";

export function DocOcrReviewChip({ on, onToggle }: { on: boolean; onToggle: () => void }) {
  // Cùng khoá với dải tab (`KbAdmin`) ⇒ một lần gọi, chip và badge không lệch nhau.
  const counts = useQuery({ queryKey: ["kb", "worklist", "counts"], queryFn: () => kbWorklistApi.counts() });
  const n = counts.data?.documents ?? 0;
  if (!n && !on) return null;
  return (
    <button type="button" aria-pressed={on} onClick={onToggle} data-testid="doc-ocr-review-chip" className={chipClass(on)}>
      {docLifecycleLabel(DOC_WORK_STATE).text} · <span className={n ? "text-status-warn" : "text-muted"}>{n}</span>
    </button>
  );
}

export function DocNeedsActionChip({ on, onToggle }: { on: boolean; onToggle: () => void }) {
  const w = useWarnings();
  const n = w.data ? new Set(w.data.items.map((it) => it.document_id)).size : null;
  return (
    <button type="button" aria-pressed={on} onClick={onToggle} data-testid="doc-needs-action"
      className={chipClass(on)}>
      {t(MSG.chip)} · <span className={n ? "text-status-warn" : "text-muted"}>{n ?? "…"}</span>
    </button>
  );
}

export function DocNeedsActionList() {
  const w = useWarnings();
  if (w.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (w.isError) {
    return <ErrorNote message={faqErrorMessage(w.error, t(MSG.error))} />;
  }
  return <WarningsList items={w.data?.items ?? []} unavailable={w.data?.unavailable} />;
}
