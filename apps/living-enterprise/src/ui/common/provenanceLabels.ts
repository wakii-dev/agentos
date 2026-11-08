/**
 * Round 3 labels that several features must show identically (spec R-32, R-25, R-26), in one place so
 * they cannot drift: the "theo giả định · bản n · ngày" tag next to any number with an input from the
 * assumption table (HUD, X-Ray, What-If, answer card, proposal card), and the forecast label. Neither
 * follows the "Hiện nhãn DEMO" switch (common/demoLabels.ts): both are always on.
 */
import type { AssumptionSet } from "@/domain/types";
import { defineMessages, t } from "@/i18n";

export const PROVENANCE_COPY = defineMessages({
  assumed: { vi: "theo giả định · bản {version} · {date}", en: "assumed · version {version} · {date}" },
  assumedSource: { vi: "Bảng giả định bản {version}, {date}", en: "Assumption table version {version}, {date}" },
  forecast: { vi: "Mô phỏng dự báo, không phải kết quả thực tế", en: "Forecast simulation, not an actual result" },
  forecastShort: { vi: "Mô phỏng dự báo", en: "Forecast simulation" },
});

/** The tag next to a number derived from the table. */
export function assumedLabel(set: Pick<AssumptionSet, "version" | "savedAt">): string {
  return t(PROVENANCE_COPY.assumed, { version: set.version, date: set.savedAt });
}

/** The "Nguồn" line of an answer derived from the table (R-19). */
export function assumedSource(set: Pick<AssumptionSet, "version" | "savedAt">): string {
  return t(PROVENANCE_COPY.assumedSource, { version: set.version, date: set.savedAt });
}
