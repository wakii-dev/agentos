/**
 * Final results: value, hours, tokens, AI cost and success first, and each figure opens the events
 * behind it. A mission with a failed step says so and shows no value, whatever came before it.
 */
import { useMemo, useState, type ReactNode } from "react";
import { ShieldCheck } from "lucide-react";
import clsx from "clsx";
import { COMMON, fmt, t } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import { missionEconomy } from "@/domain/economics";
import { totalTokens } from "@/domain/pricing";
import { Chip, Metric } from "@/ui/common";
import { BarChart, CHART, costUsd, Disclosure, Donut, usd } from "@/ui/charts";
import { DECISION, RISK } from "@/ui/collab/messages";
import { ActorName } from "@/ui/collab/HumanTag";
import { approverOf } from "@/ui/collab/people";
import { valueBasis } from "@/ui/economy/valueBasis";
import { basisText, BasisNote } from "@/ui/economy/ValueBasisLine";
import { InitialsDisc } from "./StepRow";
import { TraceView } from "./TraceView";
import type { TraceKind } from "./trace";
import { useDiscreteSnapshot } from "./useDiscreteSnapshot";
import { MISSION } from "./messages";

const orNa = (v: number | null, f: (n: number) => string) => (v === null ? null : f(v));

function TraceTile({ kind, open, onToggle, className, children }: { kind: TraceKind; open: TraceKind | null; onToggle: (k: TraceKind) => void; className?: string; children: ReactNode }) {
  return (
    <button type="button" aria-expanded={open === kind} aria-controls="mission-trace" data-testid={`trace-${kind}`} title={t(MISSION.traceOpen)} onClick={() => onToggle(kind)} className={clsx("block w-full rounded-xl text-left transition hover:brightness-125", open === kind && "ring-1 ring-accent", className)}>
      {children}
    </button>
  );
}

export function ResultsView() {
  const mission = useStore(selectMission);
  const snapshot = useDiscreteSnapshot();
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const focusWorker = useStore((s) => s.focusWorker);
  const [trace, setTrace] = useState<TraceKind | null>(null);
  const byId = useMemo(() => new Map(workers.map((w) => [w.id, w])), [workers]);
  const econ = missionEconomy(mission, snapshot);
  const finished = snapshot.status === "finished";
  const failed = finished && snapshot.failedSteps > 0;
  const succeeded = finished && !failed;
  const failedStep = mission.steps.find((s) => snapshot.steps[s.id]?.status === "failed");
  const outcome = [...snapshot.passed].reverse().find((e) => e.type === "mission.completed");
  // Same reading as MissionHud: a percentage of a near-zero mission cost is unreadable.
  const multiple = succeeded && econ.totalCostUsd > 0 ? `×${fmt.int(econ.valueUsd / econ.totalCostUsd)}` : null;
  // Over every step of the mission: steps a failure left unfinished did not succeed either.
  const success = mission.steps.length > 0 ? snapshot.completedSteps / mission.steps.length : null;

  const outputsByWorker = useMemo(() => {
    const m = new Map<string, { step: string; text: string }[]>();
    for (const step of mission.steps) {
      const outs = snapshot.steps[step.id]?.outputs ?? [];
      if (!outs.length) continue;
      const list = m.get(step.workerId) ?? [];
      for (const o of outs) list.push({ step: t(step.name), text: t(o) });
      m.set(step.workerId, list);
    }
    return m;
  }, [mission, snapshot]);

  const approvals = mission.steps.map((s) => ({ step: s, approval: snapshot.steps[s.id]?.approval })).filter((x) => x.approval);
  const tokenIds = workers.filter((w) => snapshot.tokensByWorker[w.id]).map((w) => w.id);
  const costIds = tokenIds.filter((id) => (snapshot.llmCostByWorker[id] ?? 0) > 0);
  const nameOf = (id: string) => byId.get(id)?.name ?? id;
  const basis = succeeded ? basisText(valueBasis(econ.timeSavedHours, econ.savingsUsd, econ.revenueUsd), "mission") : null;
  const toggle = (k: TraceKind) => setTrace((cur) => (cur === k ? null : k));

  return (
    <div className="space-y-3" data-testid="mission-results">
      {!finished && <p className="rounded-lg bg-status-info-bg px-2.5 py-1.5 text-[11px] text-status-info">{t(MISSION.notFinished)}</p>}
      {failed && (
        <div role="status" data-testid="mission-failed" className="rounded-lg bg-status-err-bg px-2.5 py-1.5 text-xs leading-snug text-status-err">
          <p className="font-medium">{t(MISSION.failedStatus, { step: failedStep ? t(failedStep.name) : "" })}</p>
          {failedStep && snapshot.steps[failedStep.id]?.error && <p className="mt-0.5">{t(snapshot.steps[failedStep.id].error ?? { vi: "", en: "" })}</p>}
        </div>
      )}
      {succeeded && <p className="text-xs leading-relaxed text-ink-2">{t(mission.summary)}</p>}
      {failed && outcome?.type === "mission.completed" && <p className="text-xs leading-relaxed text-ink-2">{t(outcome.outcome)}</p>}
      <div className="grid grid-cols-2 gap-1.5">
        <TraceTile kind="value" open={trace} onToggle={toggle} className="col-span-2"><Metric size="sm" label={t(MISSION.businessValue)} value={succeeded ? usd(econ.valueUsd, 0) : null} hint={succeeded ? basis : undefined} provenance={succeeded ? "estimated" : undefined} /></TraceTile>
        <TraceTile kind="hours" open={trace} onToggle={toggle}><Metric size="sm" label={t(MISSION.hoursSaved)} value={succeeded ? fmt.hours(econ.timeSavedHours) : null} provenance={succeeded ? "estimated" : undefined} /></TraceTile>
        <Metric size="sm" label={t(MISSION.valueCostMultiple)} value={multiple} hint={multiple ? `${t(MISSION.multipleBase, { cost: costUsd(econ.totalCostUsd) })} · ${t(COMMON.estimated)}` : undefined} />
        <TraceTile kind="tokens" open={trace} onToggle={toggle}><Metric size="sm" label={t(COMMON.tokens)} value={fmt.tokens(econ.totalTokens)} provenance="simulated" /></TraceTile>
        <TraceTile kind="cost" open={trace} onToggle={toggle}><Metric size="sm" label={t(MISSION.aiCost)} value={costUsd(econ.llmCostUsd)} provenance="simulated" /></TraceTile>
        <div className="col-span-2"><Metric size="sm" label={t(MISSION.successRate)} value={orNa(success, (v) => fmt.pct(v, 0))} hint={t(MISSION.stepsOutcome, { done: snapshot.completedSteps, total: mission.steps.length })} provenance="simulated" /></div>
      </div>
      {succeeded && <BasisNote />}
      {econ.totalTokens > 0 && econ.llmCostUsd <= 0 && <p data-testid="zero-cost-why" className="text-[11px] leading-snug text-muted">{t(CHART.selfHostedWhy)}</p>}
      {trace && <TraceView kind={trace} />}
      <Disclosure title={t(MISSION.moreMetrics)}>
        <div className="grid grid-cols-2 gap-1.5">
          <Metric size="sm" label={t(MISSION.savings)} value={succeeded ? usd(econ.savingsUsd, 0) : null} provenance={succeeded ? "estimated" : undefined} />
          <Metric size="sm" label={t(MISSION.revenue)} value={succeeded ? usd(econ.revenueUsd, 0) : null} provenance={succeeded ? "estimated" : undefined} />
          <Metric size="sm" label={t(MISSION.totalCost)} value={costUsd(econ.totalCostUsd)} provenance="simulated" />
          <Metric size="sm" label={t(MISSION.costPerTask)} value={orNa(econ.costPerTask, costUsd)} provenance="simulated" />
          <div className="col-span-2"><Metric size="sm" label={t(MISSION.valuePer1k)} value={succeeded ? orNa(econ.valuePer1kTokens, (v) => usd(v)) : null} provenance={succeeded ? "estimated" : undefined} /></div>
        </div>
      </Disclosure>
      <Disclosure title={t(MISSION.approvals)} meta={fmt.int(approvals.length)}>
        {approvals.length === 0 ? <p className="text-xs text-muted">{t(MISSION.noApprovals)}</p> : (
          <ul className="space-y-1">
            {approvals.map(({ step, approval }) => approval && (
              <li key={step.id} className="flex items-start gap-2 text-xs">
                <ShieldCheck size={14} aria-hidden className={`shrink-0 ${approval.decision === "rejected" ? "text-status-err" : approval.decision ? "text-status-ok" : "text-status-warn"}`} />
                <span className="min-w-0 flex-1">
                  <span className="block text-ink">{t(approval.title)}</span>
                  <span className="block text-[11px] text-muted">{t(step.name)} · {t(MISSION.risk)} {t(RISK[approval.risk])} · {approval.decision ? t(DECISION[approval.decision]) : t(MISSION.pendingDecision)}</span>
                  {approverOf(approval, workers, humans) && <span className="mt-0.5 block text-[11px] text-ink-2"><ActorName actor={approverOf(approval, workers, humans) ?? { name: "", human: true }} /></span>}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Disclosure>
      <Disclosure title={t(MISSION.outputsByWorker)} meta={fmt.int(outputsByWorker.size)}>
        <ul className="space-y-2">
          {[...outputsByWorker.entries()].map(([wid, items]) => {
            const w = byId.get(wid);
            return (
              <li key={wid}>
                <button type="button" onClick={() => focusWorker(wid)} className="flex w-full items-center gap-2 text-left">
                  <InitialsDisc name={w?.name ?? wid} color={w?.look.accent ?? "var(--color-muted)"} size={20} />
                  <span title={w?.name ?? wid} className="truncate text-xs font-medium text-ink">{w?.name ?? wid}</span>
                  <Chip tone="neutral" className="ml-auto">{items.length}</Chip>
                </button>
                <ul className="mt-1 space-y-1 pl-7 text-[11px] leading-snug text-ink-2">
                  {items.map((it, i) => <li key={i}><span className="text-muted">{it.step}: </span>{it.text}</li>)}
                </ul>
              </li>
            );
          })}
        </ul>
      </Disclosure>
      <Disclosure title={t(MISSION.chartsTitle)}>
        {costIds.length > 0 && <Donut title={t(MISSION.costByWorker)} slices={costIds.map((id) => ({ id, label: nameOf(id), value: snapshot.llmCostByWorker[id] }))} format={costUsd} hero={{ value: costUsd(econ.llmCostUsd), label: t(MISSION.llmCost) }} provenance="simulated" onSelect={(id) => { if (id !== "__other") focusWorker(id); }} testId="chart-results-cost" />}
        <BarChart title={t(MISSION.tokensByWorker)} categories={tokenIds.map(nameOf)} series={[{ id: "tokens", label: t(COMMON.tokens), values: tokenIds.map((id) => totalTokens(snapshot.tokensByWorker[id])) }]} format={fmt.tokens} labels="all" provenance="simulated" onSelect={(i) => focusWorker(tokenIds[i])} testId="chart-results-tokens" />
      </Disclosure>
    </div>
  );
}
