/**
 * The top of the reveal. Success: the mission's own achievement first (the converted value, very large
 * and centred, counting up to the exact number), then the contrast it is read against (what it cost →
 * what it brought, ×N), then time saved, steps succeeded, cost reconciled (AI + infrastructure =
 * total) and who approved. The period total, the "estimated" note and the DEMO badge are one footnote
 * line, so nothing beside the headline competes with it. Stopped: where and why, that no value is
 * recorded, and the cost that was incurred. Reduced motion shows the final numbers at once.
 */
import clsx from "clsx";
import { OctagonX, Sparkles } from "lucide-react";
import type { MissionEconomy } from "@/domain/economics";
import type { Mission, Worker } from "@/domain/types";
import { COMMON, fmt, t, useLocale } from "@/i18n";
import { usd } from "@/ui/charts";
import { DemoBadge } from "@/ui/common";
import { money } from "../money";
import { aiCostText, SELF_HOSTED } from "../selfHosted";
import { useCountUp } from "../useCountUp";
import { REVEAL_MSG as MSG } from "./messages";
import type { FailurePoint } from "./revealModel";
import { REVEAL_COUNT_MS } from "./timing";

/** Below this, "×N" says nothing worth saying; a $0 cost would divide by nothing. */
export const MIN_MULTIPLE = 2;

/** How many times the value exceeds the cost, or null when there is no honest multiple to show. */
export function valueMultiple(econ: MissionEconomy): number | null {
  if (econ.totalCostUsd <= 0 || econ.valueUsd <= 0) return null;
  const n = econ.valueUsd / econ.totalCostUsd;
  return n < MIN_MULTIPLE ? null : n;
}

/** "×400"; under ten, one decimal ("×2,5"), so a small multiple is not rounded into a bigger one. */
export function multipleText(n: number): string {
  return t(MSG.multipleTimes, { n: n >= 10 ? fmt.int(n) : fmt.num(n, 1) });
}

function Figure({ label, value, testId, valueClassName }: { label: string; value: React.ReactNode; testId: string; valueClassName?: string }) {
  return (
    <div className="min-w-0">
      <div className="text-[10px] uppercase leading-3 tracking-wide text-ink-2">{label}</div>
      <div data-testid={testId} className={clsx("mt-0.5 text-[15px] leading-5 tabular-nums [text-wrap:pretty]", valueClassName ?? "font-semibold text-ink")}>{value}</div>
    </div>
  );
}

/** "AI $0 (mô hình tự vận hành) + hạ tầng $1,60 = $1,60": the three numbers are on screen together, so the total is seen to add up. */
export function CostLine({ econ, selfHosted, testId }: { econ: MissionEconomy; selfHosted: boolean; testId: string }) {
  return (
    <span data-testid={testId} className="tabular-nums [text-wrap:pretty]" title={selfHosted ? t(SELF_HOSTED.hint) : undefined}>
      {t(MSG.costAi)} <span data-testid={`${testId}-ai`} className="whitespace-nowrap">{aiCostText(econ.llmCostUsd, selfHosted)}</span>
      {" + "}
      {t(MSG.costInfra)} <span data-testid={`${testId}-infra`}>{money(econ.infraCostUsd)}</span>
      {" = "}
      <span data-testid={`${testId}-total`} className="font-semibold text-ink">{money(econ.totalCostUsd)}</span>
    </span>
  );
}

/** Eyebrow and the mission's title on one line (wrapping when it must), so the headline keeps its room. */
function TitleRow({ tone, icon, label, title }: { tone: "ok" | "err"; icon: React.ReactNode; label: string; title: string }) {
  return (
    <div className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1">
      <span className={clsx("flex items-center gap-1.5 whitespace-nowrap text-[11px] font-semibold uppercase tracking-[0.14em]", tone === "ok" ? "text-status-ok" : "text-status-err")}>
        {icon}
        {label}
      </span>
      <h2 data-testid="reveal-title" className="m-0 min-w-0 text-[15px] font-medium leading-snug text-ink [text-wrap:balance]">{title}</h2>
    </div>
  );
}

/** Where the small print lives: the period total (success only), "estimated", and the DEMO badge. */
function Footnote({ periodTotalUsd }: { periodTotalUsd?: number }) {
  return (
    <div data-testid="reveal-footnote" className="mt-2.5 flex flex-wrap items-center justify-center gap-x-2 gap-y-1 text-[12px] text-ink-2">
      {periodTotalUsd !== undefined && (
        <>
          <span data-testid="reveal-period-total" className="tabular-nums">{t(MSG.periodTotal, { value: money(Math.round(periodTotalUsd)) })}</span>
          <span aria-hidden>·</span>
        </>
      )}
      <span>{t(COMMON.estimated)}</span>
      <DemoBadge />
    </div>
  );
}

/** Mounted the moment the number is due, so the count starts from 0 on screen, never behind a fade. */
function LiveValue({ econ, animate }: { econ: MissionEconomy; animate: boolean }) {
  const value = useCountUp(econ.valueUsd, animate, REVEAL_COUNT_MS);
  return <Headline value={usd(Math.round(value), 0)} />;
}

function Headline({ value, hidden }: { value: string; hidden?: boolean }) {
  return (
    <div
      data-testid="reveal-value"
      aria-hidden={hidden || undefined}
      className={clsx(
        "mx-auto w-fit max-w-full text-[96px] font-semibold leading-[1] tracking-tight tabular-nums text-status-ok [@media(max-height:800px)]:text-[72px]",
        hidden && "invisible",
      )}
    >
      {value}
    </div>
  );
}

/** The achievement in one line: what it cost → what it brought, and the multiple, large enough to be the second thing read. */
function Multiple({ econ }: { econ: MissionEconomy }) {
  const n = valueMultiple(econ);
  if (n === null) return null;
  return (
    <div data-testid="reveal-multiple" className="mx-auto mt-2 flex w-fit max-w-full flex-wrap items-baseline justify-center gap-x-2 text-[17px] leading-6 tabular-nums text-ink [text-wrap:balance]">
      <span>{t(MSG.multipleLead, { cost: money(econ.totalCostUsd), value: usd(econ.valueUsd, 0) })}</span>
      <span data-testid="reveal-multiple-times" className="rounded-lg bg-status-ok-bg px-2 py-0.5 text-[20px] font-bold leading-6 text-status-ok">{multipleText(n)}</span>
    </div>
  );
}

export function SuccessHeadline({ mission, econ, selfHosted, approvers, periodTotalUsd, animate, show }: {
  mission: Mission; econ: MissionEconomy; selfHosted: boolean; approvers: string[];
  /** The period's value with this run in it: the number the KPI strip counts up to after Tiếp tục. */
  periodTotalUsd: number;
  /** Count up (false with reduced motion). */
  animate: boolean;
  /** The number is due. Until then the layout keeps its place, invisible. */
  show: boolean;
}) {
  useLocale();
  const last = mission.events[mission.events.length - 1];
  return (
    <div className="text-center">
      <TitleRow tone="ok" icon={<Sparkles aria-hidden className="h-3.5 w-3.5" />} label={t(MSG.complete)} title={t(mission.title)} />
      <div className="mt-2 text-[11px] uppercase tracking-[0.14em] text-ink-2">{t(MSG.converted)}</div>
      {show ? <LiveValue econ={econ} animate={animate} /> : <Headline value={usd(econ.valueUsd, 0)} hidden />}
      <Multiple econ={econ} />
      {last?.type === "mission.completed" && (
        <p data-testid="reveal-outcome" className="mx-auto mb-0 mt-2 line-clamp-2 max-w-[720px] text-[13px] leading-snug text-ink [text-wrap:pretty]">{t(last.outcome)}</p>
      )}
      <div className="mt-3 grid grid-cols-2 gap-x-8 gap-y-2 border-t border-line pt-3 text-left sm:grid-cols-[auto_auto_auto_minmax(0,1fr)]">
        <Figure label={t(MSG.saved)} value={fmt.hours(econ.timeSavedHours)} testId="reveal-hours" />
        <Figure label={t(MSG.steps)} value={t(MSG.stepsOf, { done: econ.completedSteps, total: econ.totalSteps })} testId="reveal-steps" />
        <Figure label={t(MSG.cost)} value={<CostLine econ={econ} selfHosted={selfHosted} testId="reveal-cost" />} testId="reveal-cost-figure" valueClassName="font-medium text-ink-2" />
        <Figure label={t(MSG.approvedBy)} value={approvers.length > 0 ? approvers.join(" · ") : t(MSG.noApproval)} testId="reveal-approvers" valueClassName="font-medium text-human" />
      </div>
      <Footnote periodTotalUsd={periodTotalUsd} />
    </div>
  );
}

export function StoppedHeadline({ mission, econ, selfHosted, failure, workers }: {
  mission: Mission; econ: MissionEconomy; selfHosted: boolean; failure: FailurePoint | null; workers: readonly Worker[];
}) {
  useLocale();
  const worker = failure ? workers.find((w) => w.id === failure.step.workerId) : undefined;
  return (
    <div className="text-center">
      <TitleRow tone="err" icon={<OctagonX aria-hidden className="h-3.5 w-3.5" />} label={t(MSG.region)} title={t(mission.title)} />
      <div data-testid="reveal-stopped" className="mt-2 text-[72px] font-semibold leading-[1] tracking-tight text-status-err [@media(max-height:800px)]:text-[56px]">{t(MSG.stopped)}</div>
      {failure && (
        <p data-testid="reveal-stopped-at" className="mx-auto mb-0 mt-2 max-w-[720px] text-[14px] leading-snug text-ink [text-wrap:pretty]">
          {t(MSG.stoppedAt, { i: failure.index + 1, n: mission.steps.length, step: t(failure.step.name) })}
          {worker ? ` · ${worker.name}` : ""}
        </p>
      )}
      {failure?.error && <p data-testid="reveal-stopped-why" className="mx-auto mb-0 mt-0.5 line-clamp-2 max-w-[720px] text-[13px] leading-snug text-status-err [text-wrap:pretty]">{t(failure.error)}</p>}
      <div className="mt-3 grid grid-cols-2 gap-x-8 gap-y-2 border-t border-line pt-3 text-left sm:grid-cols-[auto_auto_minmax(0,1fr)]">
        <Figure label={t(MSG.costIncurred)} value={<CostLine econ={econ} selfHosted={selfHosted} testId="reveal-cost" />} testId="reveal-cost-figure" valueClassName="font-medium text-ink-2" />
        <Figure label={t(MSG.steps)} value={t(MSG.stepsOf, { done: econ.completedSteps, total: econ.totalSteps })} testId="reveal-steps" />
        <Figure label={t(MSG.converted)} value={t(MSG.noValue)} testId="reveal-no-value" valueClassName="font-normal text-ink-2" />
      </div>
      <Footnote />
    </div>
  );
}
