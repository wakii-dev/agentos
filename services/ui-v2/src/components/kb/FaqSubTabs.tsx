/**
 * Tab con Cấp 1 / Cấp 2 / Tất cả của tab FAQ, có số đếm (spec kb-doc-faq-lifecycle R-50).
 * Nhãn vai lấy từ cấu hình theo phòng ban (R-27, `role_label_author` / `role_label_lead`).
 */
import { FAQ_SUB_TABS, type FaqRoleLabels, type FaqSubTab, subTabText } from "@/lib/kbFaqLabels";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  queue: { id: "kb.faq-sub-tabs.queue", defaultMessage: "Hàng chờ duyệt", description: "aria-label thanh tab con hàng chờ" },
});

const TAB = "flex items-center gap-2 rounded-full border px-4 py-1.5 text-sm font-semibold transition " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function FaqSubTabs({ value, onChange, counts, labels }: {
  value: FaqSubTab;
  onChange: (next: FaqSubTab) => void;
  counts: Record<FaqSubTab, number>;
  labels: FaqRoleLabels;
}) {
  return (
    <div className="flex flex-col gap-2">
      <div role="tablist" aria-label={t(MSG.queue)} className="flex flex-wrap gap-2">
        {FAQ_SUB_TABS.map((sub) => {
          const selected = sub === value;
          return (
            <button key={sub} type="button" role="tab" aria-selected={selected}
              id={`faq-sub-${sub}`} data-testid={`faq-sub-${sub}`}
              onClick={() => onChange(sub)}
              className={`${TAB} ${selected
                ? "border-transparent bg-gradient-ai text-on-ai"
                : "border-line bg-card-2 text-ink hover:border-accent"}`}>
              {subTabText(sub, labels).label}
              <span className={`rounded-full px-1.5 text-xs ${selected ? "bg-on-ai/25" : "bg-status-info-bg text-status-info"}`}
                data-testid={`faq-sub-count-${sub}`}>
                {counts[sub]}
              </span>
            </button>
          );
        })}
      </div>
      <p className="text-xs text-muted">{subTabText(value, labels).desc}</p>
    </div>
  );
}
