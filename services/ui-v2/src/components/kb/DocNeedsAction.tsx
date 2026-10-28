/**
 * Chip "Cần xử lý · n" của tab Văn bản (spec kb-doc-faq-lifecycle v2 R-48, R-49): thay tab
 * "Cảnh báo" cũ, dùng lại `GET /kb/warnings` (R-15 vẫn đạt bằng chính chip + danh sách này).
 *
 * n = số VĂN BẢN khác nhau có ít nhất một cảnh báo (server tính cảnh báo, FE chỉ đếm khác
 * nhau). Bật chip ⇒ danh sách cảnh báo (`WarningsList`) thay bảng văn bản: `GET /kb/documents`
 * không lọc được theo danh sách id, nên lọc trang hiện tại sẽ sót văn bản ở trang khác.
 */
import { useQuery } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { cn } from "@/lib/format";
import { ErrorNote, Spinner } from "@/components/ui";
import { WarningsList } from "@/components/kb/WarningsList";

/** Cùng khoá với danh sách cảnh báo không lọc — làm tươi chung với mọi lần ghi văn bản. */
const WARNINGS_KEY = ["kb", "warnings", "list", ""] as const;

function useWarnings() {
  return useQuery({ queryKey: WARNINGS_KEY, queryFn: () => kbLifecycleApi.listWarnings({}) });
}

export function DocNeedsActionChip({ on, onToggle }: { on: boolean; onToggle: () => void }) {
  const w = useWarnings();
  const n = w.data ? new Set(w.data.items.map((it) => it.document_id)).size : null;
  return (
    <button type="button" aria-pressed={on} onClick={onToggle} data-testid="doc-needs-action"
      className={cn(
        "rounded-full border px-3 py-1 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
        on ? "border-accent bg-accent/10 text-accent" : "border-line bg-card text-ink",
      )}>
      Cần xử lý · <span className={n ? "text-status-warn" : "text-muted"}>{n ?? "…"}</span>
    </button>
  );
}

export function DocNeedsActionList() {
  const w = useWarnings();
  if (w.isLoading) return <Spinner label="Đang tải văn bản cần xử lý…" />;
  if (w.isError) {
    return <ErrorNote message={faqErrorMessage(w.error, "Không tải được danh sách cần xử lý — vui lòng thử lại.")} />;
  }
  return <WarningsList items={w.data?.items ?? []} />;
}
