/**
 * Time Travel (meta-prompt §13): pick a past execution, scrub it, step between events, and
 * read the whole workforce state at that instant — the 3D office follows the same snapshot.
 */
import { useEffect, useMemo, useRef } from "react";
import { AlertTriangle, History, ShieldCheck } from "lucide-react";
import clsx from "clsx";
import type { WorkerState } from "@/domain/types";
import { effectiveWorkerState, isEnded, missionRunMs, selectMissionPhase } from "@/ui/shell/missionStatus";
import { COMMON, defineMessages, fmt, intlTag, t, useLocale } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import { totalTokens } from "@/domain/pricing";
import { Chip, DemoBadge, Metric, Panel } from "@/ui/common";
import { ChartFrame, costUsd as usd, Disclosure, Sparkline, useTooltip } from "@/ui/charts";
import { DEPARTMENT_SHORT, STATE_LABEL, STATE_TONE } from "@/ui/labels";
import { EventList } from "@/ui/collab/EventList";
import { EventJumps } from "@/ui/collab/Transport";
import { DECISION, INSIGHT, PEOPLE } from "@/ui/collab/messages";
import { actorText, approverOf } from "@/ui/collab/people";
import { InsightCards } from "@/ui/collab/InsightCards";
import { missionFailed } from "@/ui/collab/insights";
import { cumulativeCostFromEvents, sumUsage } from "@/ui/tokens/series";
import { DEPARTMENT_BY_ID } from "@/demo/departments";

const TT = defineMessages({
  title: { vi: "Du hành thời gian", en: "Time Travel" },
  pick: { vi: "Chọn lần thực thi", en: "Select an execution" },
  outcome: { vi: "Kết quả", en: "Outcome" },
  stepsCount: { vi: "{n} bước", en: "{n} steps" },
  hint: { vi: "Cả văn phòng 3D đi theo thanh thời gian bên dưới.", en: "The whole 3D office follows the timeline below." },
  events: { vi: "Sự kiện", en: "Events" },
  stateAt: { vi: "Trạng thái tại thời điểm", en: "State at this moment" },
  cumulative: { vi: "Tích luỹ tới thời điểm này", en: "Cumulative up to now" },
  costOverTime: { vi: "Chi phí AI tích luỹ", en: "Cumulative AI cost" },
  tokensOverTime: { vi: "Token tích luỹ theo thời gian", en: "Cumulative tokens over time" },
  tokensCum: { vi: "Token tích luỹ", en: "Cumulative tokens" },
  approvals: { vi: "Phê duyệt", en: "Approvals" },
  failures: { vi: "Lỗi & thử lại", en: "Failures & retries" },
  surfaced: { vi: "Phê duyệt và lỗi", en: "Approvals and failures" },
  none: { vi: "Không có", en: "None" },
  pending: { vi: "đang chờ", en: "pending" },
  retried: { vi: "đã thử lại ×{n}", en: "retried ×{n}" },
  time: { vi: "Thời điểm", en: "Time" },
  cost: { vi: "Chi phí", en: "Cost" },
});

function ExecutionList() {
  const missions = useStore((s) => s.missions);
  const missionId = useStore((s) => s.missionId);
  const selectMissionAction = useStore((s) => s.selectMission);
  // A replay at a moment before the run's end has no outcome yet: "Hoàn tất" would stand beside the status bar's "Đang chạy".
  const ended = useStore((s) => isEnded(selectMissionPhase(s)));
  const seek = useStore((s) => s.seek);
  const pick = (id: string) => { selectMissionAction(id); seek(0); };
  return (
    <ul className="space-y-1" aria-label={t(TT.pick)}>
      {[...missions].sort((a, b) => Date.parse(b.startedAt) - Date.parse(a.startedAt)).map((m) => {
        const last = m.events[m.events.length - 1];
        const outcome = last?.type === "mission.completed" ? t(last.outcome) : "";
        const active = m.id === missionId;
        const startedDate = new Intl.DateTimeFormat(intlTag(), { day: "2-digit", month: "2-digit", year: "numeric" }).format(new Date(m.startedAt));
        return (
          <li key={m.id}>
            <button type="button" aria-pressed={active} onClick={() => pick(m.id)} data-testid={`execution-${m.id}`}
              className={clsx("flex w-full flex-col gap-0.5 rounded-lg border px-2.5 py-1.5 text-left transition hover:bg-card-2", active ? "border-accent/60 bg-accent-soft" : "border-line-soft")}>
              <span className="flex items-center gap-2"><History size={13} aria-hidden className="shrink-0 text-muted" /><span title={t(m.title)} className="min-w-0 flex-1 truncate text-xs font-medium text-ink">{t(m.title)}</span><Chip tone={missionFailed(m) ? "err" : "ok"} className="shrink-0 whitespace-nowrap">{t(missionFailed(m) ? INSIGHT.outcomeFailed : INSIGHT.outcomeDone)}</Chip></span>
              <span className="flex flex-wrap items-center gap-x-2 text-[11px] text-muted">
                <span className="tabular-nums">{startedDate} {fmt.clock(m.startedAt, 0)}</span>
                <span>{fmt.duration(missionRunMs(m))}</span>
                <span>{t(TT.stepsCount, { n: m.steps.length })}</span>
                <span aria-hidden title={t(DEPARTMENT_SHORT[m.department])} className="h-2 w-2 rounded-full" style={{ background: DEPARTMENT_BY_ID[m.department].color }} />
                <span className="sr-only">{t(DEPARTMENT_SHORT[m.department])}</span>
              </span>
              {active && ended && outcome && <span className="text-[11px] leading-snug text-ink-2">{outcome}</span>}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/** A replay shows the state at tMs, never today's live status, with an approval already given read the same as everywhere else. */
function StateChip({ id, base }: { id: string; base: WorkerState }) {
  const st = useStore((s) => effectiveWorkerState(s, id, s.snapshot.workerStates[id] ?? base));
  return <Chip tone={STATE_TONE[st]} pulse={st === "WORKING" || st === "COLLABORATING"} className="shrink-0 whitespace-nowrap">{t(STATE_LABEL[st])}</Chip>;
}

function StateGrid() {
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const focusWorker = useStore((s) => s.focusWorker);
  return (
    <div className="space-y-2">
      <ul className="grid grid-cols-1 gap-1" data-testid="time-travel-state-grid" aria-label={t(PEOPLE.digital)}>
        {workers.map((w) => (
          <li key={w.id}>
            <button type="button" onClick={() => focusWorker(w.id)} className="flex w-full items-center justify-between gap-1 rounded-lg bg-card-2/50 px-2 py-1 text-left hover:bg-card-2">
              <span title={w.name} className="truncate text-[11px] text-ink">{w.name}</span>
              <StateChip id={w.id} base={w.baseState} />
            </button>
          </li>
        ))}
      </ul>
      {humans.length > 0 && (
        <div data-testid="time-travel-people">
          <h4 className="mb-1 text-[11px] text-muted">{t(PEOPLE.people)}</h4>
          <ul className="grid grid-cols-1 gap-1" aria-label={t(PEOPLE.people)}>
            {humans.map((h) => (
              <li key={h.id} className="flex items-center justify-between gap-1 rounded-lg border border-line-soft px-2 py-1">
                <span className="min-w-0 text-[11px] leading-snug text-ink-2">{t(h.role)}</span>
                <StateChip id={h.id} base={h.baseState} />
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function Cumulative() {
  const mission = useStore(selectMission);
  const passed = useStore((s) => s.snapshot.passed);
  const llmCostUsd = useStore((s) => s.snapshot.llmCostUsd);
  const tokensByWorker = useStore((s) => s.snapshot.tokensByWorker);
  const tt = useTooltip();
  const cum = useMemo(() => cumulativeCostFromEvents(mission, passed), [mission, passed]);
  // Self-hosted models bill no tokens: a flat $0 line says nothing, so plot usage.
  const byCost = llmCostUsd > 0;
  const chartTitle = t(byCost ? TT.costOverTime : TT.tokensOverTime);
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-2 gap-1.5">
        <Metric size="sm" label={t(TT.tokensCum)} value={fmt.tokens(totalTokens(sumUsage(tokensByWorker)))} />
        <Metric size="sm" label={t(TT.costOverTime)} value={usd(llmCostUsd)} />
      </div>
      <ChartFrame title={chartTitle} provenance="simulated" tooltip={tt.tip} empty={cum.values.length === 0} testId="chart-timetravel-cumulative"
        table={{ caption: chartTitle, columns: [t(TT.time), t(COMMON.tokens), t(TT.cost)], rows: cum.labels.map((l, i) => [l, fmt.tokens(cum.tokens[i]), usd(cum.values[i])]) }}>
        {(width) => <Sparkline values={byCost ? cum.values : cum.tokens} labels={cum.labels} format={byCost ? usd : fmt.tokens} width={width} height={48} tone="accent" area label={chartTitle} tooltipApi={tt} />}
      </ChartFrame>
    </div>
  );
}

function Surfaced() {
  const mission = useStore(selectMission);
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const approverLabel = (a: { approverId?: string; by?: string }) => { const who = approverOf(a, workers, humans); return who ? actorText(who) : ""; };
  const steps = useStore((s) => s.snapshot.steps);
  const approvals = mission.steps.filter((s) => steps[s.id]?.approval);
  const failures = mission.steps.filter((s) => steps[s.id]?.status === "failed" || (steps[s.id]?.retries ?? 0) > 0);
  return (
    <div className="grid grid-cols-1 gap-2">
      <div>
        <h4 className="mb-1 text-[11px] uppercase tracking-wide text-muted">{t(TT.approvals)}</h4>
        {approvals.length === 0 ? <p className="text-[11px] text-muted">{t(TT.none)}</p> : (
          <ul className="space-y-1">{approvals.map((s) => { const a = steps[s.id].approval!; return (
            <li key={s.id} className="flex items-center gap-2 text-[11px] text-ink-2"><ShieldCheck size={13} aria-hidden className={"shrink-0 " + (a.decision === "rejected" ? "text-status-err" : a.decision ? "text-status-ok" : "text-status-warn")} /><span className="min-w-0 leading-snug">{t(a.title)} · {a.decision ? `${t(DECISION[a.decision])} · ${approverLabel(a)}` : t(TT.pending)}</span></li>
          ); })}</ul>
        )}
      </div>
      <div>
        <h4 className="mb-1 text-[11px] uppercase tracking-wide text-muted">{t(TT.failures)}</h4>
        {failures.length === 0 ? <p className="text-[11px] text-muted">{t(TT.none)}</p> : (
          <ul className="space-y-1">{failures.map((s) => { const st = steps[s.id]; return (
            <li key={s.id} className="flex items-center gap-2 text-[11px] text-ink-2"><AlertTriangle size={13} aria-hidden className={"shrink-0 " + (st.status === "failed" ? "text-status-err" : "text-status-warn")} /><span className="truncate">{t(s.name)} · {st.error ? t(st.error) : t(TT.retried, { n: st.retries })}</span></li>
          ); })}</ul>
        )}
      </div>
    </div>
  );
}

function EventsAtTime() {
  const mission = useStore(selectMission);
  const workers = useStore((s) => s.workers);
  const eventIndex = useStore((s) => s.snapshot.eventIndex);
  const seek = useStore((s) => s.seek);
  const listRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // Set scrollTop on this list only: scrollIntoView would also move the panel while scrubbing.
    const list = listRef.current;
    const row = list?.querySelector<HTMLElement>('[aria-current="step"]');
    if (list && row) list.scrollTop = row.offsetTop - list.clientHeight / 2;
  }, [eventIndex, mission]);
  return <div ref={listRef} className="scroll-thin relative max-h-64 overflow-y-auto"><EventList events={mission.events} mission={mission} workers={workers} onJump={seek} activeIndex={eventIndex} testId="time-travel-events" /></div>;
}

const H3 = "mb-1.5 text-[11px] uppercase tracking-wide text-muted";

export function TimeTravelPanel() {
  useLocale();
  const llmCostUsd = useStore((s) => s.snapshot.llmCostUsd);
  const tokens = totalTokens(sumUsage(useStore((s) => s.snapshot.tokensByWorker)));
  const passedCount = useStore((s) => s.snapshot.eventIndex + 1);
  const totalEvents = useStore((s) => selectMission(s).events.length);
  return (
    <Panel title={t(TT.title)} actions={<DemoBadge />} testId="time-travel-panel">
      <div className="space-y-4">
        {/* The two questions a rewind is for come first: above the fold, on any run. */}
        <section><h3 className={H3}>{t(INSIGHT.section)}</h3><InsightCards /></section>
        <section className="space-y-1.5">
          <h3 className={H3}>{t(TT.pick)}</h3>
          <ExecutionList />
          <EventJumps />
          <p className="text-[11px] text-muted">{t(TT.hint)}</p>
        </section>
        <section><h3 className={H3}>{t(TT.stateAt)}</h3><StateGrid /></section>
        <Disclosure title={t(TT.events)} meta={`${fmt.int(passedCount)}/${fmt.int(totalEvents)}`} defaultOpen><EventsAtTime /></Disclosure>
        <Disclosure title={t(TT.cumulative)} meta={llmCostUsd > 0 ? usd(llmCostUsd) : `${fmt.tokens(tokens)} ${t(COMMON.tokens).toLowerCase()}`}><Cumulative /></Disclosure>
        <Disclosure title={t(TT.surfaced)}><Surfaced /></Disclosure>
      </div>
    </Panel>
  );
}
