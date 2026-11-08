/**
 * Where a forecast number came from, beside it (spec R-28, R-32): "theo giả định · bản n · ngày" when an input
 * came from the assumption table (always on, whatever the DEMO switch says), "ước tính" for an estimate from
 * totals. Demo numbers carry their section's DEMO badge instead; measured numbers need no tag.
 */
import type { AssumptionSet, Provenance } from "@/domain/types";
import { t } from "@/i18n";
import { Chip } from "@/ui/common";
import { assumedLabel } from "@/ui/common/provenanceLabels";
import { FORECAST } from "./messages";

/** A tag in a narrow cell wraps instead of running out of it. */
const WRAP = "max-w-full whitespace-normal leading-tight";

export function SourceTag({ provenance, assumptions }: { provenance: Provenance; assumptions: AssumptionSet | null }) {
  if (provenance === "assumed" && assumptions) return <Chip tone="info" className={WRAP} testId="assumed-label">{assumedLabel(assumptions)}</Chip>;
  if (provenance === "estimated") return <Chip tone="warn" className={WRAP} testId="estimated-label">{t(FORECAST.estimated)}</Chip>;
  return null;
}
