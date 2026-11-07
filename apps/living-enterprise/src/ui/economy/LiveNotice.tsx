/**
 * Live Mode honesty layer: the roster endpoint leaves most per-worker metrics at 0
 * (src/adapters/liveMapping.ts), so panels show the measured tenant totals and N/A instead of
 * presenting those zeros as measurements.
 */
import { fmt, t } from "@/i18n";
import { useStore } from "@/engine/store";
import { Metric } from "@/ui/common";
import { usd } from "@/ui/charts";
import { ECON, LIVE_NOTE } from "./messages";

export function LiveNotice({ children }: { children: string }) {
  return (
    <p data-testid="live-notice" className="rounded-lg bg-status-info-bg px-2.5 py-1.5 text-[11px] leading-snug text-status-info">
      <strong>{t(LIVE_NOTE.title)}: </strong>{children}
    </p>
  );
}

export function LiveTenantTotals() {
  const s = useStore((x) => x.liveSummary);
  return (
    <div className="space-y-2">
      <LiveNotice>{t(LIVE_NOTE.roster)}</LiveNotice>
      {!s && <p className="text-[11px] text-muted">{t(LIVE_NOTE.noSummary)}</p>}
      <div className="grid grid-cols-2 gap-1.5">
        <Metric label={t(ECON.totalCost)} value={s?.costUsd != null ? usd(s.costUsd, 0) : null} provenance="measured" />
        <Metric label={t(ECON.businessValue)} value={s?.valueUsd != null ? usd(s.valueUsd, 0) : null} provenance="measured" />
        <Metric label={t(ECON.net)} value={s?.netValueUsd != null ? usd(s.netValueUsd, 0) : null} provenance="measured" />
        <Metric label={t(ECON.roi)} value={s?.roiRatio != null ? fmt.pct(s.roiRatio, 0) : null} provenance="measured" />
        <Metric label={t(LIVE_NOTE.hoursSaved)} value={s?.hoursSaved != null ? fmt.hours(s.hoursSaved) : null} provenance="measured" />
      </div>
    </div>
  );
}

export function LiveTokenTotals() {
  const s = useStore((x) => x.liveSummary);
  return (
    <div className="space-y-2" data-testid="tokens-period">
      <LiveNotice>{t(LIVE_NOTE.tokens)}</LiveNotice>
      <div className="grid grid-cols-2 gap-1.5">
        <Metric size="sm" label={t(LIVE_NOTE.inputTokens)} value={s?.inputTokens != null ? fmt.tokens(s.inputTokens) : null} provenance="measured" />
        <Metric size="sm" label={t(LIVE_NOTE.outputTokens)} value={s?.outputTokens != null ? fmt.tokens(s.outputTokens) : null} provenance="measured" />
        <Metric size="sm" label={t(LIVE_NOTE.llmCost)} value={s?.costUsd != null ? usd(s.costUsd) : null} provenance="measured" />
      </div>
    </div>
  );
}
