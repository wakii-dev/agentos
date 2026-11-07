/** Economy tab building blocks: token economics · digital salary · model mix. */
import type { WorkerEconomy } from "@/domain/economics";
import { MODEL_PRICING, totalTokens } from "@/domain/pricing";
import type { TokenUsage, Worker } from "@/domain/types";
import { fmt, t } from "@/i18n";
import { Metric, Provenance } from "@/ui/common";
import { money } from "@/ui/shell/money";
import { allSelfHosted, SELF_HOSTED } from "@/ui/shell/selfHosted";
import { Row, Section } from "./Section";
import { PROFILE_MSG as MSG } from "./messages";

const moneyOrNull = (n: number | null) => (n === null ? null : money(n));
const isSelfHosted = (w: Worker) => !!w.model && allSelfHosted([w.model]);

export function TokenEconomics({ worker, e }: { worker: Worker; e: WorkerEconomy }) {
  const p = e.provenance;
  // No tokens by construction: a grid of zeros and N/A would read as missing data. Its costs are below.
  if (worker.kind === "automation") {
    return (
      <Section title={t(MSG.tokenEconomics)} testId="token-economics">
        <p className="m-0 text-sm text-ink-2 [text-wrap:pretty]">{t(MSG.noTokens)}</p>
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

export function SalaryBreakdown({ worker, e }: { worker: Worker; e: WorkerEconomy }) {
  return (
    <Section title={t(MSG.salary)} actions={<Provenance kind={e.provenance} />} testId="salary-breakdown">
      <div className="flex flex-col gap-1 rounded-xl border border-line-soft bg-card-2/60 px-3 py-2">
        <Row label={t(MSG.salaryLlm)} value={money(e.llmCostUsd)} hint={isSelfHosted(worker) ? t(SELF_HOSTED.hint) : undefined} />
        <Row label={t(MSG.salaryInfra)} value={money(e.infraCostUsd)} />
        <Row label={t(MSG.salaryTool)} value={money(e.toolCostUsd)} />
        <Row label={t(MSG.salaryPlatform)} value={money(e.platformCostUsd)} />
        <Row label={t(MSG.salaryTotal)} value={money(e.totalCostUsd)} strong />
      </div>
      <div className="grid grid-cols-2 gap-2">
        <Metric label={t(MSG.businessValue)} value={money(e.businessValueUsd)} provenance={e.provenance} size="sm" />
        <Metric label={t(MSG.roi)} value={e.roiPercent === null ? null : `${fmt.int(e.roiPercent)}%`} size="sm" />
        <Metric label={t(MSG.valuePerTask)} value={moneyOrNull(e.valuePerTask)} size="sm" />
        <Metric label={t(MSG.costPerTask)} value={moneyOrNull(e.costPerTask)} size="sm" />
        <Metric label={t(MSG.timeSaved)} value={fmt.hours(e.humanHoursSaved)} provenance={e.provenance} size="sm" />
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
        value={mt > 0 ? `${fmt.tokens(mt)} · ${money(missionCostUsd)}` : t(MSG.noMissionTokens)}
      />
    </Section>
  );
}
