/**
 * Bộ lọc vòng đời của cây Văn bản → FAQ (spec kb-doc-faq-lifecycle R-20 / mục 10).
 * Trạng thái văn bản, đang tra cứu, phòng ban, "Cần tôi duyệt", "Thiếu FAQ" lọc ở SERVER
 * (`serverDocFilters`); trục mức FAQ lọc trên FAQ của văn bản; "Ẩn trạng thái cuối" và
 * "AI không sinh FAQ" lọc trên trang đang hiện — màn nói rõ.
 *
 * Presentational: chỉ báo giá trị ra; `DocumentsTab` quyết định dữ liệu.
 */
import { useId } from "react";
import { useQuery } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import {
  DOC_LIFECYCLE_STATES, FAQ_LIFECYCLE_STATES, docLifecycleLabel, faqLifecycleLabel,
  faqOriginKindLabel,
} from "@/lib/kbFaqLabels";
import { cn } from "@/lib/format";
import { useDepartmentOptions } from "@/components/kb/LifecycleConfigShared";
import { QUICK_CHIPS, type DocTreeFilter, type QuickId } from "@/components/kb/DocTreeState";

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none " +
  "focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";
const ORIGIN_KINDS = ["AI", "LEAD", "MANUAL_AUTHOR", "MANUAL_LEAD"];

function Select({ label, value, onChange, options }: {
  label: string; value: string; onChange: (v: string) => void; options: [string, string][];
}) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs font-medium text-ink">{label}</label>
      <select id={id} className={SELECT_CLS} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Tất cả</option>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </div>
  );
}

export function DocTreeFilters({ value, onChange, mineCount }: {
  value: DocTreeFilter;
  onChange: (next: DocTreeFilter) => void;
  /** Số văn bản có FAQ chờ chính người xem duyệt (server, `needs_my_review`). */
  mineCount?: number;
}) {
  const hideId = useId();
  const departments = useDepartmentOptions();
  const reasons = useQuery({
    queryKey: ["kb", "admin", "cancel-reasons"],
    queryFn: () => kbLifecycleApi.listCancelReasons(),
    staleTime: 60_000,
  });
  const set = (patch: Partial<DocTreeFilter>) => onChange({ ...value, ...patch });
  const toggleQuick = (id: QuickId) => set({
    quick: value.quick.includes(id) ? value.quick.filter((q) => q !== id) : [...value.quick, id],
  });

  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-line bg-card p-4" data-testid="doc-tree-filters">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
        <Select label="Trạng thái văn bản" value={value.lifecycle} onChange={(v) => set({ lifecycle: v })}
          options={DOC_LIFECYCLE_STATES.map((s) => [s, docLifecycleLabel(s)])} />
        <Select label="Trạng thái FAQ" value={value.faqState}
          onChange={(v) => set({ faqState: v as DocTreeFilter["faqState"] })}
          options={FAQ_LIFECYCLE_STATES.map((s) => [s, faqLifecycleLabel(s)])} />
        <Select label="Đang tra cứu" value={value.serving}
          onChange={(v) => set({ serving: v as DocTreeFilter["serving"] })}
          options={[["yes", "Có"], ["no", "Không"]]} />
        <Select label="Phòng ban" value={value.department} onChange={(v) => set({ department: v })}
          options={departments.map((d) => [d, d])} />
        <Select label="Nguồn sinh" value={value.originKind} onChange={(v) => set({ originKind: v })}
          options={ORIGIN_KINDS.map((k) => [k, faqOriginKindLabel(k)])} />
        <Select label="Mã lý do huỷ" value={value.reasonCode} onChange={(v) => set({ reasonCode: v })}
          options={(reasons.data?.reasons ?? []).map((r) => [r.code, `${r.code} · ${r.label}`])} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Lọc nhanh" className="flex flex-wrap gap-1">
          {QUICK_CHIPS.map((c) => {
            const on = value.quick.includes(c.id);
            return (
              <button key={c.id} type="button" aria-pressed={on} onClick={() => toggleQuick(c.id)}
                data-testid={`quick-${c.id}`}
                className={cn(
                  "rounded-full border px-3 py-1 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                  on ? "border-accent bg-accent/10 text-accent" : "border-line bg-card text-ink",
                )}>
                {c.label}
                {c.id === "mine" && mineCount != null && (
                  <span className={cn("ml-1", mineCount > 0 ? "text-status-warn" : "text-muted")}>
                    {mineCount}
                  </span>
                )}
              </button>
            );
          })}
        </div>
        <label htmlFor={hideId} className="ml-auto flex items-center gap-2 text-xs text-ink">
          <input id={hideId} type="checkbox" checked={value.hideTerminal}
            onChange={(e) => set({ hideTerminal: e.target.checked })} />
          Ẩn văn bản ở trạng thái cuối
        </label>
      </div>
      <p className="text-xs text-muted">
        “Ẩn văn bản ở trạng thái cuối” và “AI không sinh FAQ” áp trên trang đang xem; bộ lọc mức FAQ
        (trạng thái FAQ, nguồn sinh, mã huỷ, nghi trùng, vượt cổng) mở các văn bản có FAQ và chỉ hiện FAQ khớp.
      </p>
    </div>
  );
}
