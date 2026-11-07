/**
 * 2D workflow DAG in SVG: nodes = steps (worker initials + name + status stroke), edges = inputs.
 * Active handoffs (`snapshot.links`) run a dash + travelling dot along the matching edge; the
 * current step pulses; the selected worker's nodes/edges are highlighted (the 3D scene follows
 * through the same store).
 */
import { useMemo } from "react";
import { t } from "@/i18n";
import { selectMission, useStore } from "@/engine/store";
import type { StepStatus } from "@/domain/types";
import { STEP_LABEL } from "@/ui/labels";
import { charsFor, ellipsize, useMeasuredWidth } from "@/ui/charts";
import { initialsOf as initials } from "@/ui/shell/AvatarDisc";
import { layoutDag, pointOnEdge } from "./dagLayout";
import { COLLAB, PEOPLE } from "./messages";
import { gateApprovers, resolveActor } from "./people";

const STATUS_STROKE: Record<StepStatus, string> = {
  pending: "var(--color-status-idle)", running: "var(--color-status-info)", awaiting_approval: "var(--color-status-warn)", succeeded: "var(--color-status-ok)", failed: "var(--color-status-err)",
};

const NODE_H = 34;
/** Room for the status word on the right of a node; narrow parallel nodes rely on the status stroke. */
const STATUS_W = 66;

export function WorkflowDag() {
  const mission = useStore(selectMission);
  const steps = useStore((s) => s.snapshot.steps);
  const links = useStore((s) => s.snapshot.links);
  const currentStepId = useStore((s) => s.snapshot.currentStepId);
  const selectedWorkerId = useStore((s) => s.selectedWorkerId);
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const reducedMotion = useStore((s) => s.reducedMotion);
  const focusWorker = useStore((s) => s.focusWorker);
  const selectWorker = useStore((s) => s.selectWorker);
  const [ref, width] = useMeasuredWidth<HTMLDivElement>();
  const layout = useMemo(() => layoutDag(mission.steps, { minWidth: width, fitWidth: width, nodeW: 120, nodeH: NODE_H, gapY: 18, padding: 8 }), [mission, width]);
  const byId = useMemo(() => new Map(workers.map((w) => [w.id, w])), [workers]);
  const stepById = useMemo(() => new Map(mission.steps.map((s) => [s.id, s])), [mission]);
  const showStatus = layout.nodeW >= 190;
  const gates = useMemo(() => gateApprovers(mission), [mission]);
  const pick = (workerId: string) => { selectWorker(workerId); focusWorker(workerId); };

  const activeEdges = links.map((l) => {
    const edge = layout.edges.find((e) => e.to === l.stepId && stepById.get(e.from)?.workerId === l.from) ?? layout.edges.find((e) => e.to === l.stepId);
    return edge ? { edge, progress: l.progress } : null;
  }).filter((x): x is { edge: (typeof layout.edges)[number]; progress: number } => x !== null);

  const isSelected = (stepId: string) => selectedWorkerId !== null && stepById.get(stepId)?.workerId === selectedWorkerId;

  return (
    <div ref={ref} className="scroll-thin overflow-x-auto">
      <svg data-testid="workflow-dag" viewBox={`0 0 ${layout.width} ${layout.height}`} width={layout.width} height={layout.height} role="group" aria-label={t(COLLAB.dag)} className="block overflow-visible">
        {layout.edges.map((e) => {
          const hot = selectedWorkerId !== null && (isSelected(e.from) || isSelected(e.to));
          return <path key={`${e.from}-${e.to}`} d={e.path} fill="none" stroke={hot ? "var(--color-accent)" : "var(--color-line-strong)"} strokeWidth={hot ? 2 : 1.5} opacity={selectedWorkerId !== null && !hot ? 0.4 : 1} />;
        })}
        {activeEdges.map(({ edge, progress }) => {
          const p = pointOnEdge(edge, progress);
          return (
            <g key={`live-${edge.from}-${edge.to}`} aria-label={t(COLLAB.handoffFlow)}>
              <path d={edge.path} fill="none" stroke="var(--color-ai)" strokeWidth={2.5} strokeDasharray="8 6" strokeDashoffset={-progress * 84} strokeLinecap="round" />
              <circle cx={p.x} cy={p.y} r={4} fill="var(--color-ai)" stroke="var(--color-card-solid)" strokeWidth={2} />
            </g>
          );
        })}
        {layout.nodes.map((n) => {
          const step = stepById.get(n.id);
          if (!step) return null;
          const snap = steps[n.id];
          const worker = byId.get(step.workerId);
          const sel = isSelected(n.id);
          const dim = selectedWorkerId !== null && !sel;
          const name = t(step.name);
          const gateId = gates.get(n.id);
          const gate = gateId ? t(PEOPLE.gateBy, { who: resolveActor(gateId, workers, humans).name }) : null;
          const label = `${name} — ${worker?.name ?? step.workerId}, ${t(STEP_LABEL[snap.status])}${gate ? `. ${gate}` : ""}`;
          return (
            <g key={n.id} data-testid={`dag-node-${n.id}`} role="button" tabIndex={0} aria-label={label} aria-pressed={sel}
              transform={`translate(${n.x},${n.y})`} style={{ cursor: "pointer" }} opacity={dim ? 0.55 : 1}
              onClick={() => pick(step.workerId)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(step.workerId); } }}>
              <title>{label}</title>
              {gate && <text data-testid={`dag-gate-${n.id}`} x={layout.nodeW / 2 + 8} y={-3} fontSize={8.5} fill="var(--color-status-warn)">{ellipsize(gate, charsFor(layout.nodeW / 2 - 12, 8.5))}</text>}
              {currentStepId === n.id && <rect x={-3} y={-3} width={layout.nodeW + 6} height={layout.nodeH + 6} rx={11} fill="none" stroke="var(--color-status-info)" strokeWidth={2} className={reducedMotion ? undefined : "animate-pulse-soft"} />}
              <rect width={layout.nodeW} height={layout.nodeH} rx={9} fill="var(--color-card-solid)" stroke={sel ? "var(--color-accent)" : STATUS_STROKE[snap.status]} strokeWidth={sel ? 2.5 : 1.5} />
              <circle cx={17} cy={layout.nodeH / 2} r={10} fill={worker?.look.accent ?? "var(--color-muted)"} />
              <text x={17} y={layout.nodeH / 2 + 3} textAnchor="middle" fontSize={8.5} fontWeight={600} fill="var(--color-bg)">{initials(worker?.name ?? "?")}</text>
              <text x={32} y={layout.nodeH / 2 + 3.5} fontSize={10.5} fontWeight={500} fill="var(--color-ink)">{ellipsize(name, charsFor(layout.nodeW - 38 - (showStatus ? STATUS_W : 0), 10.5))}</text>
              {showStatus && <text x={layout.nodeW - 8} y={layout.nodeH / 2 + 3.5} textAnchor="end" fontSize={9} fill="var(--color-muted)">{t(STEP_LABEL[snap.status])}</text>}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
