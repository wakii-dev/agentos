/**
 * Self-hosted models have no per-token price (domain/pricing.ts), so an LLM cost of $0 is correct,
 * not missing. Every place that shows that number says why, or it reads as a broken counter: the
 * number itself reads "$0 (mô hình tự vận hành)" (`selfHostedCost`).
 */
import { MODEL_PRICING } from "@/domain/pricing";
import { defineMessages, t } from "@/i18n";
import { money } from "./money";

export const SELF_HOSTED = defineMessages({
  tag: { vi: "tự vận hành", en: "self-hosted" },
  note: { vi: "mô hình tự vận hành", en: "self-hosted" },
  aiCost: { vi: "Chi phí AI", en: "AI cost" },
  hint: { vi: "Mô hình tự vận hành: không có phí theo token, chi phí nằm ở hạ tầng.", en: "Self-hosted models: no per-token fees, the cost sits in infrastructure." },
});

/** True only when there is at least one model and all are known to be self-hosted. */
export function allSelfHosted(models: readonly string[]): boolean {
  return models.length > 0 && models.every((m) => MODEL_PRICING[m]?.kind === "self-hosted");
}

/** The AI cost as text: "$0 (mô hình tự vận hành)" on self-hosted models, the plain amount otherwise. */
export function aiCostText(llmCostUsd: number, selfHosted: boolean): string {
  return selfHosted ? `${money(llmCostUsd)} (${t(SELF_HOSTED.note)})` : money(llmCostUsd);
}
