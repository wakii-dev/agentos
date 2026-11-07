/**
 * Executive headline numbers over the stage (meta-prompt §12) — five tiles, each opening the panel
 * with the detail; the other period metrics live in those panels (tasks and failures: Performance;
 * LLM cost: Economy, Tokens; cost per task, value per 1K tokens: Tokens; roster size: Colleagues).
 * LLM cost is deliberately not a headline: on self-hosted models it is $0 by design, so total cost is
 * the number that moves, and its hint says where the LLM went.
 * Every number is about digital workers only (`store.workers`): human colleagues are never in a total.
 * Live Mode shows only what the platform measured and N/A for the rest — never a demo number.
 * A DEMO mission that completes grows the period: when its reveal leaves the stage, the value and hours
 * tiles count up to the new totals, the value tile pulses once and says what just arrived
 * (shell/reveal/useValueLanding). While the coordinator mobilises a team, the last tile counts the
 * roll call, the same number the mobilisation panel shows.
 */
import { useMemo } from "react";
import { selectActiveCount, selectMission, useStore, type AppState, type LiveSummary } from "@/engine/store";
import { roiPercent, type WorkforceKpis } from "@/domain/economics";
import type { Worker } from "@/domain/types";
import { COMMON, defineMessages, fmt, intlTag, t, useLocale, type Message } from "@/i18n";
import { Provenance } from "@/ui/common";
import { rollCallOrder } from "@/ui/mission/commissionSequence";
import { KpiCard, type KpiTone } from "./shell/KpiCard";
import { KPI_H } from "./shell/layout";
import { money } from "./shell/money";
import { periodKpis } from "./shell/reveal/periodTotals";
import { REVEAL_COUNT_MS } from "./shell/reveal/timing";
import { useValueLanding } from "./shell/reveal/useValueLanding";
import { allSelfHosted, SELF_HOSTED } from "./shell/selfHosted";
import { useCountUp } from "./shell/useCountUp";

const MSG = defineMessages({
  bar: { vi: "Chỉ số điều hành", en: "Executive KPIs" },
  businessValue: { vi: "Giá trị kinh doanh", en: "Business value" },
  hoursSaved: { vi: "Giờ tiết kiệm", en: "Hours saved" },
  totalCost: { vi: "Tổng chi phí", en: "Total cost" },
  measuredCost: { vi: "Chi phí đo được", en: "Measured cost" },
  successRate: { vi: "Tỉ lệ thành công", en: "Success rate" },
  activeWorkers: { vi: "Nhân viên số đang làm", en: "Digital workers on a mission" },
  mobilising: { vi: "Nhân viên số được huy động", en: "Digital workers mobilised" },
  workforce: { vi: "Nhân viên số", en: "Digital workers" },
  hintRoi: { vi: "ROI {pct}", en: "ROI {pct}" },
  hintLlmShare: { vi: "LLM chiếm {pct}", en: "LLM share {pct}" },
  hintFailed: { vi: "{n} việc lỗi trong kỳ", en: "{n} failed tasks in the period" },
  hintKinds: { vi: "{ai} AI · {auto} tự động hoá", en: "{ai} AI · {auto} automation" },
  hintHumans: { vi: "cùng {n} nhân viên", en: "alongside {n} employees" },
  hintTokens: { vi: "{n} token", en: "{n} tokens" },
  hintRollCall: { vi: "Điều phối viên AI đang gọi đội", en: "The AI coordinator is calling the team" },
});

interface Tile { id: string; label: Message; value: string | null; hint?: string; tone?: KpiTone; to: string }
/** The roll call while the coordinator mobilises: called so far / team size. */
interface RollCall { summoned: number; total: number }

const active = (count: number, total: number) => `${fmt.int(count)}/${fmt.int(total)}`;

function demoTiles(k: WorkforceKpis, workers: Worker[], humanCount: number, running: boolean, valueUsd: number, hours: number, rollCall: RollCall | null): Tile[] {
  const ai = workers.filter((w) => w.kind === "ai").length;
  const failed = workers.reduce((acc, w) => acc + w.stats.tasksFailed, 0);
  const models = workers.flatMap((w) => (w.model ? [w.model] : []));
  const costHint = allSelfHosted(models)
    ? t(SELF_HOSTED.hint)
    : k.totalCostUsd > 0 ? t(MSG.hintLlmShare, { pct: fmt.pct(k.llmCostUsd / k.totalCostUsd, 0) }) : undefined;
  const roi = roiPercent(valueUsd, k.totalCostUsd);
  const activeTile: Tile = rollCall
    // During the roll call the busy fraction would contradict the panel ("1/14" beside "1/4"): count the team being called.
    ? { id: "active", label: MSG.mobilising, value: active(rollCall.summoned, rollCall.total), hint: t(MSG.hintRollCall), tone: "ai", to: "/mission" }
    // How many are busy only means something while a mission runs. At rest: how many there are.
    : { id: "active", label: running ? MSG.activeWorkers : MSG.workforce, value: running ? active(k.activeWorkers, k.totalWorkers) : fmt.int(k.totalWorkers), hint: [t(MSG.hintKinds, { ai, auto: workers.length - ai }), humanCount > 0 ? t(MSG.hintHumans, { n: humanCount }) : ""].filter(Boolean).join(" · "), tone: running ? "ai" : "neutral", to: "/colleagues" };
  return [
    { id: "value", label: MSG.businessValue, value: money(valueUsd), hint: roi === null ? undefined : t(MSG.hintRoi, { pct: `${fmt.int(roi)}%` }), tone: "ok", to: "/economy" },
    { id: "hours", label: MSG.hoursSaved, value: fmt.hours(hours), tone: "ok", to: "/performance" },
    { id: "cost", label: MSG.totalCost, value: money(k.totalCostUsd), hint: costHint, to: "/economy" },
    { id: "success", label: MSG.successRate, value: k.successRate === null ? null : fmt.pct(k.successRate), hint: t(MSG.hintFailed, { n: fmt.int(failed) }), tone: k.successRate !== null && k.successRate < 0.95 ? "warn" : "neutral", to: "/performance" },
    activeTile,
  ];
}

/** Only platform numbers: the summary and, once connected, the roster the adapter delivered. */
function liveTiles(summary: LiveSummary | null, connected: boolean, workerCount: number, activeCount: number): Tile[] {
  const unavailable = t(COMMON.unavailable);
  return [
    { id: "value", label: MSG.businessValue, value: summary?.valueUsd != null ? money(summary.valueUsd) : null, hint: summary?.valueUsd != null ? undefined : unavailable, tone: "ok", to: "/economy" },
    { id: "hours", label: MSG.hoursSaved, value: summary?.hoursSaved != null ? fmt.hours(summary.hoursSaved) : null, hint: summary?.hoursSaved != null ? undefined : unavailable, tone: "ok", to: "/performance" },
    { id: "cost", label: MSG.measuredCost, value: summary ? money(summary.costUsd) : null, hint: summary ? t(MSG.hintTokens, { n: fmt.tokens(summary.inputTokens + summary.outputTokens) }) : unavailable, to: "/economy" },
    { id: "success", label: MSG.successRate, value: null, hint: unavailable, to: "/performance" },
    { id: "active", label: MSG.activeWorkers, value: connected ? active(activeCount, workerCount) : null, hint: connected ? undefined : unavailable, tone: "ai", to: "/colleagues" },
  ];
}

/** Dates are compared and shown in UTC: `2026-10-01` must not become September west of Greenwich. */
function periodLabel(from: string, to: string): string {
  const a = new Date(from);
  const b = new Date(to);
  if (a.getUTCFullYear() === b.getUTCFullYear() && a.getUTCMonth() === b.getUTCMonth()) {
    return new Intl.DateTimeFormat(intlTag(), { month: "2-digit", year: "numeric", timeZone: "UTC" }).format(a);
  }
  const short = new Intl.DateTimeFormat(intlTag(), { day: "2-digit", month: "2-digit", timeZone: "UTC" });
  return `${short.format(a)} → ${short.format(b)}`;
}

/** The roll call the mobilisation panel shows, while it is on the stage (another slice's phase machine; read only). */
function selectRollCall(s: AppState): RollCall | null {
  const phase = s.commission.phase;
  if (phase !== "planning" && phase !== "mobilizing") return null;
  return { summoned: s.commission.workerIds.length, total: rollCallOrder(selectMission(s)).length };
}

export function KpiBar() {
  const locale = useLocale();
  const mode = useStore((s) => s.mode);
  const workers = useStore((s) => s.workers);
  const humanCount = useStore((s) => s.humans.length);
  const running = useStore((s) => s.snapshot.status === "running");
  const activeCount = useStore(selectActiveCount);
  const liveSummary = useStore((s) => s.liveSummary);
  const connected = useStore((s) => s.live.state === "connected");
  const rollCallSummoned = useStore((s) => selectRollCall(s)?.summoned ?? -1);
  const rollCallTotal = useStore((s) => selectRollCall(s)?.total ?? 0);
  const landing = useValueLanding();

  const k = useMemo(() => periodKpis(workers, activeCount), [workers, activeCount]);
  // The period grows with every completed run; the growth is counted up when the reveal leaves.
  const valueUsd = useCountUp(k.businessValueUsd + landing.shown.valueUsd, landing.animate, REVEAL_COUNT_MS, k.businessValueUsd + landing.from.valueUsd);
  const hours = useCountUp(k.humanHoursSaved + landing.shown.hours, landing.animate, REVEAL_COUNT_MS, k.humanHoursSaved + landing.from.hours);
  const rollCall = rollCallSummoned >= 0 ? { summoned: rollCallSummoned, total: rollCallTotal } : null;

  const tiles = useMemo(
    () => (mode === "live" ? liveTiles(liveSummary, connected, workers.length, activeCount) : demoTiles(k, workers, humanCount, running, Math.round(valueUsd), hours, rollCall)),
    // `locale` is a dependency because tile hints are translated strings.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [mode, liveSummary, connected, k, workers, humanCount, running, activeCount, valueUsd, hours, rollCallSummoned, rollCallTotal, locale],
  );

  const period = mode === "live" ? liveSummary?.window : workers[0]?.stats.period;
  const measured = mode === "live" && liveSummary !== null;

  return (
    <section data-testid="kpi-bar" aria-label={t(MSG.bar)} className="glass pointer-events-auto inline-flex items-center gap-0.5 rounded-2xl px-1" style={{ height: KPI_H }}>
      {tiles.map((c) => (
        <KpiCard key={c.id} testId={`kpi-${c.id}`} label={t(c.label)} value={c.value} hint={c.hint} tone={c.tone} to={c.to} landing={mode === "demo" && c.id === "value" ? landing.chip : null} />
      ))}
      <div data-testid="kpi-provenance" className="ml-1 flex flex-col items-start gap-0.5 whitespace-nowrap border-l border-line-soft py-1 pl-2.5 pr-2">
        {mode === "demo" || measured
          ? <Provenance kind={measured ? "measured" : "simulated"} />
          : <span className="text-[10px] leading-4 text-muted">{t(COMMON.unavailable)}</span>}
        {period && <span className="text-[10px] leading-3 tabular-nums text-muted">{periodLabel(period.from, period.to)}</span>}
      </div>
    </section>
  );
}
