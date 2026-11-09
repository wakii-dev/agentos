/** Economy tab building blocks: token economics · digital salary · model mix. */
import type { WorkerEconomy } from "@/domain/economics";
import { MODEL_PRICING, totalTokens } from "@/domain/pricing";
import { reportedStat, type TokenUsage, type Worker } from "@/domain/types";
import { COMMON, fmt, t } from "@/i18n";
import { Metric, Provenance } from "@/ui/common";
import { money } from "@/ui/shell/money";
import { allSelfHosted, SELF_HOSTED } from "@/ui/shell/selfHosted";
import { Row, Section } from "./Section";
import { PROFILE_MSG as MSG } from "./messages";

const moneyOrNull = (n: number | null) => (n === null ? null : money(n));
const isSelfHosted = (w: Worker) => !!w.model && allSelfHosted([w.model]);

/**
 * What the profile shows for a worker's tokens (owner 2026-11-08: "con nào thuần máy không có AI thì token free đồng
 * nghiệp"). PURE. "free": an automation worker whose kind is known (Demo: from its skill types, which use no language
 * model), shown as a token-free colleague and never with a token number. "count": an AI worker of the Demo, with its
 * simulated tokens. "na": Live Mode (`source` undefined), where the roster reports no tokens per worker and the kind is
 * only a guess from names: N/A, and nothing special.
 */
export type TokenView = "count" | "free" | "na";
export function tokenView(w: Worker): TokenView {
  if (w.source === undefined) return "na";
  return w.kind === "automation" ? "free" : "count";
}

/** The token-free label, as a chip. */
export function TokenFree() {
  return <span data-testid="token-free" className="inline-flex w-fit items-center rounded-full border border-line-soft bg-card-2/60 px-2 py-0.5 text-xs font-medium text-ink">{t(MSG.tokenFree)}</span>;
}

export function TokenEconomics({ worker, e }: { worker: Worker; e: WorkerEconomy }) {
  const p = e.provenance;
  const view = tokenView(worker);
  // No tokens by construction: a grid of zeros and N/A would read as missing data. Its costs are below.
  if (view === "free") {
    return (
      <Section title={t(MSG.tokenEconomics)} testId="token-economics">
        <TokenFree />
        <p className="m-0 text-sm text-ink-2 [text-wrap:pretty]">{t(MSG.noTokens)}</p>
      </Section>
    );
  }
  if (view === "na") {
    return (
      <Section title={t(MSG.tokenEconomics)} testId="token-economics">
        <Metric label={t(MSG.billable)} value={null} hint={t(MSG.tokensNotReported)} size="sm" />
      </Section>
    );
  }
  const u = e.tokens;
  return (
    <Section title={t(MSG.tokenEconomics)} testId="token-economics">
      <div className="flex flex-col gap-1 rounded-xl border border-line-soft bg-card-2/60 px-3 py-2">
        <Row label={t(MSG.inputTokens)} value={fmt.tokens(u.input)} />
        <Row label={t(MSG.outputTokens)} value={fmt.tokens(u.output)} />
        <Row label={t(MSG.cachedTokens)} value={fmt.tokens(u.cached)} />
        {u.reasoning !== undefined && u.reasoning > 0 && <Row label={t(MSG.reasoningTokens)} value={fmt.tokens(u.reasoning)} />}
        <Row label={t(MSG.billable)} value={fmt.tokens(totalTokens(u))} strong hint={t(MSG.billableHint)} />
      </div>
      <div className="grid grid-cols-2 gap-2">
        <Metric label={t(MSG.llmCost)} value={money(e.llmCostUsd)} hint={isSelfHosted(worker) ? t(SELF_HOSTED.tag) : undefined} provenance={p} size="sm" />
        <Metric label={t(MSG.costPerTask)} value={moneyOrNull(e.costPerTask)} size="sm" />
        <Metric label={t(MSG.valuePer1k)} value={moneyOrNull(e.valuePer1kTokens)} size="sm" />
      </div>
    </Section>
  );
}

/**
 * The digital salary. A number the source did not report (Live: the roster has no cost, value or hours per worker,
 * `reportedStat`) is N/A, never a placeholder $0 (R-28).
 */
export function SalaryBreakdown({ worker, e }: { worker: Worker; e: WorkerEconomy }) {
  const na = t(COMMON.na);
  const cost = reportedStat(worker.stats, "cost");
  const value = reportedStat(worker.stats, "value");
  const tasks = reportedStat(worker.stats, "tasks");
  const costOf = (n: number) => (cost ? money(n) : na);
  return (
    <Section title={t(MSG.salary)} actions={<Provenance kind={e.provenance} />} testId="salary-breakdown">
      <div className="flex flex-col gap-1 rounded-xl border border-line-soft bg-card-2/60 px-3 py-2">
        <Row label={t(MSG.salaryLlm)} value={costOf(e.llmCostUsd)} hint={cost && isSelfHosted(worker) ? t(SELF_HOSTED.hint) : undefined} />
        <Row label={t(MSG.salaryInfra)} value={costOf(e.infraCostUsd)} />
        <Row label={t(MSG.salaryTool)} value={costOf(e.toolCostUsd)} />
        <Row label={t(MSG.salaryPlatform)} value={costOf(e.platformCostUsd)} />
        <Row label={t(MSG.salaryTotal)} value={costOf(e.totalCostUsd)} strong />
      </div>
      <div className="grid grid-cols-2 gap-2">
        <Metric label={t(MSG.businessValue)} value={value ? money(e.businessValueUsd) : null} provenance={e.provenance} size="sm" />
        <Metric label={t(MSG.roi)} value={!value || !cost || e.roiPercent === null ? null : `${fmt.int(e.roiPercent)}%`} size="sm" />
        <Metric label={t(MSG.valuePerTask)} value={value && tasks ? moneyOrNull(e.valuePerTask) : null} size="sm" />
        <Metric label={t(MSG.costPerTask)} value={cost && tasks ? moneyOrNull(e.costPerTask) : null} size="sm" />
        <Metric label={t(MSG.timeSaved)} value={reportedStat(worker.stats, "hoursSaved") ? fmt.hours(e.humanHoursSaved) : null} provenance={e.provenance} size="sm" />
      </div>
    </Section>
  );
}

export function ModelMix({ worker, missionTokens, missionCostUsd }: { worker: Worker; missionTokens: TokenUsage | undefined; missionCostUsd: number }) {
  const pricing = worker.model ? MODEL_PRICING[worker.model] : undefined;
  const mt = missionTokens ? totalTokens(missionTokens) : 0;
  return (
    <Section title={t(MSG.modelMix)} hint={worker.kind === "ai" ? t(MSG.modelMixSingle) : undefined} testId="model-mix">
      {worker.kind === "automation" ? (
        <p className="m-0 text-sm text-automation">{t(MSG.noLlm)}</p>
      ) : !worker.model ? (
        // Live: the roster names no model, and the kind is not known, so neither a model nor "no model" is claimed.
        <p className="m-0 text-sm text-muted">{t(COMMON.unavailable)}</p>
      ) : (
        <div className="flex flex-col gap-1">
          <div className="flex items-baseline justify-between text-sm">
            <span className="text-ink">{pricing?.label ?? worker.model}</span>
            <span className="tabular-nums text-ink-2">100%</span>
          </div>
          <div aria-hidden className="h-1.5 w-full overflow-hidden rounded-full bg-card-2"><div className="h-full w-full rounded-full bg-ai" /></div>
        </div>
      )}
      <Row
        label={t(MSG.missionTokens)}
        value={tokenView(worker) === "free" ? <TokenFree /> : mt > 0 ? `${fmt.tokens(mt)} · ${money(missionCostUsd)}` : t(MSG.noMissionTokens)}
      />
    </Section>
  );
}
