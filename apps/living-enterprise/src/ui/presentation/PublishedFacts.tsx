/**
 * FPT Retail's published network scale, kept apart from everything simulated: its own box, its own
 * as-of line, no DEMO styling, and only values read from src/demo/company.ts (never retyped here).
 */
import { fmt, t } from "@/i18n";
import { COMPANY, COMPANY_COPY } from "@/demo/company";
import { Chip } from "@/ui/common";

const PUBLISHED = { vi: "Công bố", en: "Published" };

export function PublishedFacts() {
  const items = [
    { n: COMPANY.network.fptShopStores, label: COMPANY_COPY.fptShop },
    { n: COMPANY.network.longChauPharmacies, label: COMPANY_COPY.longChau },
    { n: COMPANY.network.vaccinationCentres, label: COMPANY_COPY.vaccine },
  ];
  return (
    <section data-testid="presentation-published" aria-label={t(COMPANY_COPY.asOf)} className="rounded-xl border border-line px-3 py-2">
      <div className="flex items-center justify-between gap-2">
        <p className="text-[11px] text-muted">{t(COMPANY_COPY.name)} · {t(COMPANY_COPY.asOf)}</p>
        <Chip tone="info" className="shrink-0 whitespace-nowrap">{t(PUBLISHED)}</Chip>
      </div>
      <dl className="mt-1 grid grid-cols-3 gap-3">
        {items.map((it) => (
          <div key={it.label.en} className="flex flex-col justify-start">
            <dt className="order-2 text-[11px] leading-snug text-ink-2">{t(it.label)}</dt>
            <dd className="order-1 m-0 text-xl font-semibold text-ink">{fmt.int(it.n)}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
