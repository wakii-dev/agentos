/**
 * Dải độ phủ của tab "Thẻ năng lực" (#1691): nêu SỐ quy trình thiếu thẻ đã duyệt / thiếu câu ví dụ,
 * còn danh sách mã quy trình (có thể hàng chục) chỉ hiện vài mã đầu + "Xem thêm" mở vùng cuộn có
 * giới hạn chiều cao — không dán cả khối id vào câu, không che danh sách thẻ bên dưới.
 */
import { useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ErrorNote } from "@/components/ui";
import { SavedNote } from "@/components/admin/adminUi";
import { capabilitiesApi, capabilityErrorMessage, capabilityKeys } from "@/lib/capabilitiesApi";
import { t } from "@/lib/i18n";
import { CAP_MSG as M } from "./capabilities.messages";

/** Số mã quy trình hiện sẵn trước khi phải bấm "Xem thêm". */
export const COVERAGE_PREVIEW = 3;

function CoverageIdList({ ids }: { ids: readonly string[] }) {
  const [open, setOpen] = useState(false);
  const listId = useId();
  const extra = ids.length - COVERAGE_PREVIEW;
  const visible = open || extra <= 0 ? ids : ids.slice(0, COVERAGE_PREVIEW);
  return (
    <div className="mt-1 flex flex-col gap-1">
      <ul
        id={listId}
        aria-label={t(M.coverageIdsLabel)}
        tabIndex={open ? 0 : undefined}
        className={open ? "scrollbar-ui flex max-h-48 flex-wrap gap-1.5 overflow-y-auto" : "flex flex-wrap gap-1.5"}
      >
        {visible.map((id) => (
          <li key={id}><code className="rounded bg-card-2 px-1.5 py-0.5 font-mono text-xs text-ink">{id}</code></li>
        ))}
      </ul>
      {extra > 0 && (
        <button
          type="button"
          aria-expanded={open}
          aria-controls={listId}
          onClick={() => setOpen(!open)}
          className="w-fit rounded text-xs font-semibold underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          {open ? t(M.coverageCollapse) : t(M.coverageMore, { n: extra })}
        </button>
      )}
    </div>
  );
}

export function CoverageBanner() {
  const q = useQuery({ queryKey: capabilityKeys.coverage, queryFn: () => capabilitiesApi.coverage() });
  if (q.isError) return <ErrorNote message={capabilityErrorMessage(q.error, t(M.coverageError))} />;
  if (!q.data) return null;
  const { missing_examples: missing, uncovered_cards: uncovered } = q.data;
  if (missing.length === 0 && uncovered.length === 0) {
    return <SavedNote message={t(M.coverageOk)} />;
  }
  return (
    <div role="status" className="flex flex-col gap-3 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn">
      {uncovered.length > 0 && (
        <section>
          <p>{t(M.uncovered, { n: uncovered.length })}</p>
          <CoverageIdList ids={uncovered} />
        </section>
      )}
      {missing.length > 0 && (
        <section>
          <p>{t(M.missingExamples, { n: missing.length })}</p>
          <CoverageIdList ids={missing} />
        </section>
      )}
    </div>
  );
}
