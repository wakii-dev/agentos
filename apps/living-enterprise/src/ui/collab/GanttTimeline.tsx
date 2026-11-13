/**
 * Gantt-style execution timeline: one row per step, bars started→finished (or →tMs while
 * running), approval waits hatched amber, failed windows red, a playhead at tMs. Hover = tooltip
 * (start/end/result/tokens/approval); click = seek to the step start + focus the worker.
 */
import { useMemo } from "react";
import { fmt, t } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import type { Mission, StepStatus } from "@/domain/types";
import { totalTokens } from "@/domain/pricing";
import { STEP_LABEL } from "@/ui/labels";
import { charsFor, ellipsize, INK, linearScale, TooltipPortal, useChartId, useMeasuredWidth, useTooltip } from "@/ui/charts";
import { MISSION } from "@/ui/mission/messages";
import { COLLAB, DECISION } from "./messages";
import { actorText, approverOf } from "./people";

interface StepWindows { startedAt?: number; finishedAt?: number; approvals: [number, number | undefined][]; failures: [number, number | undefined][] }

/** Static per-mission windows from the event script (independent of tMs; clipped at render). */
export function stepWindows(mission: Mission): Map<string, StepWindows> {
  const m = new Map<string, StepWindows>();
  const get = (id: string) => { let w = m.get(id); if (!w) { w = { approvals: [], failures: [] }; m.set(id, w); } return w; };
  for (const ev of mission.events) {
    if (!("stepId" in ev)) continue;
    const w = get(ev.stepId);
    if (ev.type === "step.started" && w.startedAt === undefined) w.startedAt = ev.t;
    else if (ev.type === "step.completed") w.finishedAt = ev.t;
    else if (ev.type === "approval.requested") w.approvals.push([ev.t, undefined]);
    else if (ev.type === "approval.decided") { const a = w.approvals[w.approvals.length - 1]; if (a) a[1] = ev.t; }
    else if (ev.type === "step.failed") w.failures.push([ev.t, undefined]);
    else if (ev.type === "step.retried") { const f = w.failures[w.failures.length - 1]; if (f) f[1] = ev.t; }
  }
  return m;
}

const BAR: Record<StepStatus, string> = {
  pending: "var(--color-status-idle)", running: "var(--color-status-info)", awaiting_approval: "var(--color-status-warn)", succeeded: "var(--color-status-ok)", failed: "var(--color-status-err)",
};
const ROW_H = 22;
const BAR_H = 10;

export function GanttTimeline() {
  const mission = useStore(selectMission);
  const tMs = useStore((s) => s.tMs);
  const steps = useStore((s) => s.snapshot.steps);
  const seek = useStore((s) => s.seek);
  const focusWorker = useStore((s) => s.focusWorker);
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const approverLabel = (a: { approverId?: string; by?: string }) => { const who = approverOf(a, workers, humans); return who ? actorText(who) : ""; };
  const [ref, width] = useMeasuredWidth<HTMLDivElement>();
  const tt = useTooltip();
  const id = useChartId();
  const windows = useMemo(() => stepWindows(mission), [mission]);
  const labelW = Math.min(118, Math.round(width * 0.32));
  const x = linearScale([0, mission.durationMs], [labelW + 6, width - 6]);
  const n = mission.steps.length;
  const height = n * ROW_H + 16;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * mission.durationMs);
  const labelledTicks = new Set([ticks[0], ticks[2], ticks[4]]);
  const clip = (a: number, b: number | undefined) => (a <= tMs ? [a, Math.min(tMs, b ?? tMs)] as const : null);

  return (
    <div ref={ref}>
      <svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} role="group" aria-label={t(COLLAB.timeline)} className="block overflow-visible">
        <defs>
          <pattern id={`${id}-hatch`} width={6} height={6} patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width={6} height={6} fill="var(--color-card-solid)" />
            <line x1={0} y1={0} x2={0} y2={6} stroke="var(--color-status-warn)" strokeWidth={2} />
          </pattern>
        </defs>
        {ticks.map((tk) => (
          <g key={tk}>
            <line x1={x(tk)} x2={x(tk)} y1={0} y2={n * ROW_H} stroke={INK.grid} strokeWidth={1} />
            {labelledTicks.has(tk) && <text x={x(tk)} y={n * ROW_H + 12} textAnchor={tk === 0 ? "start" : tk === mission.durationMs ? "end" : "middle"} fontSize={9} fill={INK.muted} className="tabular-nums">{fmt.clock(mission.startedAt, tk)}</text>}
          </g>
        ))}
        {mission.steps.map((step, i) => {
          const w = windows.get(step.id);
          const snap = steps[step.id];
          const y = i * ROW_H + (ROW_H - BAR_H) / 2;
          const base = w?.startedAt !== undefined ? clip(w.startedAt, w.finishedAt) : null;
          const worker = workers.find((k) => k.id === step.workerId);
          const name = t(step.name);
          const rows = [
            { key: "start", label: t(COLLAB.start), value: base ? fmt.clock(mission.startedAt, base[0]) : "—" },
            { key: "end", label: t(COLLAB.end), value: snap.finishedAt !== undefined ? fmt.clock(mission.startedAt, snap.finishedAt) : "—" },
            { key: "result", label: t(COLLAB.result), value: t(STEP_LABEL[snap.status]) },
            { key: "tokens", label: t(MISSION.tokensShort), value: fmt.tokens(totalTokens(snap.tokens)) },
            ...(snap.approval ? [{ key: "appr", label: t(MISSION.approvals), value: snap.approval.decision ? `${t(DECISION[snap.approval.decision])} · ${approverLabel(snap.approval)}` : t(MISSION.awaitingApproval) }] : []),
            ...(snap.retries ? [{ key: "retry", label: t(COLLAB.retries), value: String(snap.retries) }] : []),
          ];
          const show = (e: { clientX: number; clientY: number }) => tt.show(e, { title: `${name} · ${worker?.name ?? ""}`, rows });
          return (
            <g key={step.id}>
              <text x={labelW} y={i * ROW_H + ROW_H / 2 + 3.5} textAnchor="end" fontSize={10} fill={INK.text}>{ellipsize(name, charsFor(labelW, 10))}</text>
              {base && <rect x={x(base[0])} y={y} width={Math.max(2, x(base[1]) - x(base[0]))} height={BAR_H} rx={3} fill={BAR[snap.status === "awaiting_approval" ? "running" : snap.status]} opacity={0.9} />}
              {w?.approvals.map(([a, b], k) => { const c = clip(a, b); return c && <rect key={`a${k}`} x={x(c[0])} y={y} width={Math.max(2, x(c[1]) - x(c[0]))} height={BAR_H} fill={`url(#${id}-hatch)`} aria-label={t(COLLAB.approvalWait)} />; })}
              {w?.failures.map(([a, b], k) => { const c = clip(a, b); return c && <rect key={`f${k}`} x={x(c[0])} y={y} width={Math.max(2, x(c[1]) - x(c[0]))} height={BAR_H} fill="var(--color-status-err)" aria-label={t(COLLAB.failedSegment)} />; })}
              <rect x={labelW + 6} y={i * ROW_H} width={Math.max(0, width - labelW - 12)} height={ROW_H} fill="transparent" role="button" tabIndex={0}
                aria-label={`${name}: ${t(STEP_LABEL[snap.status])}`} style={{ cursor: base ? "pointer" : "default" }}
                onPointerMove={show} onPointerLeave={tt.hide} onFocus={(e) => tt.showAt(e.currentTarget, { title: name, rows })} onBlur={tt.hide}
                onClick={() => { if (w?.startedAt !== undefined) { seek(w.startedAt); focusWorker(step.workerId); } }}
                onKeyDown={(e) => { if ((e.key === "Enter" || e.key === " ") && w?.startedAt !== undefined) { e.preventDefault(); seek(w.startedAt); focusWorker(step.workerId); } }} />
            </g>
          );
        })}
        <line x1={x(tMs)} x2={x(tMs)} y1={-2} y2={n * ROW_H + 2} stroke="var(--color-accent)" strokeWidth={1.5} aria-label={t(COLLAB.playhead)} />
      </svg>
      {tt.tip && <TooltipPortal tip={tt.tip} />}
    </div>
  );
}
