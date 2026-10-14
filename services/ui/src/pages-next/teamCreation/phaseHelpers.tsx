// ── Shared helpers for the Propose + Orchestrate wizard phases ───────────────
// Extracted VERBATIM out of TeamCreation.tsx (TD-0092) so the two phase
// components (ProposePhase / OrchestratePhase) and the host can share them
// without duplication. Everything here is PRESENTATIONAL or pure: no durable
// state, no reducer access (INV-1); the ONE op-chain edit surface is untouched
// (INV-2) — this module carries the badge/label helpers, the teach-gate notice,
// and the run-mode control/edge helpers, and RE-EXPORTS the classic
// OrchestrationDiagram from its own module (split out for the React LOC budget).
// The host re-exports OrchestrationDiagram / currentRunMode / edgeOpsForRunMode /
// RunMode so existing test importers keep resolving them from
// '@/pages-next/TeamCreation'.
import { useMemo } from 'react';
import { FormattedMessage, useIntl, type IntlShape } from 'react-intl';
import { Link } from 'react-router-dom';
import { AlertTriangle, Check as CheckIcon, Loader2 } from 'lucide-react';
import { type GraphOperation } from '@/lib/api';
import { type AgentData } from './draftReducer';

// R-24/T-24: archetype → semantic color class (Tailwind tokens already defined in theme).
// P5 FE re-wire: the archetype *set* is now sourced from the DB/registry via
// useAgentTypes() (GET /archetypes). These maps are presentation-only styling kept
// local and keyed by archetype id, with a neutral/default fallback so a newly-
// registered archetype renders gracefully without an FE deploy.
const ARCHETYPE_BADGE_CLASS: Record<string, string> = {
  fetch: 'bg-info-bg text-info-text border-info-border',
  transform: 'bg-accent-soft text-accent border-accent/30',
  reconcile: 'bg-status-warn-bg text-status-warn-text border-status-warn-border',
  detect: 'bg-status-warn-bg text-status-warn-text border-status-warn-border',
  mapping: 'bg-accent-soft text-accent border-accent/30',
  report: 'bg-status-ok-bg text-status-ok-text border-status-ok-border',
  notify: 'bg-status-warn-bg text-status-warn-text border-status-warn-border',
  approval: 'bg-status-err-bg text-status-err-text border-status-err-border',
};
export function archetypeBadgeClass(archetype: string): string {
  return ARCHETYPE_BADGE_CLASS[archetype] ?? '';
}

// Humanise a snake/kebab capability or type slug ("price_crawler" → "Price
// crawler") for display when there is no i18n/registry label. Kept presentation-
// only; the canonical id is still passed through to the proposals queue.
export function humanizeTypeId(id: string): string {
  const words = id.replace(/[._-]+/g, ' ').trim();
  if (!words) return id;
  return words.charAt(0).toUpperCase() + words.slice(1);
}

// A fetch op's data-source → its user-facing label (matches FetchSourcePicker +
// AgentProfilePanel). Used for the neutral source chip on a non-recording fetch
// agent's proposal card.
const FETCH_SOURCE_LABEL: Record<string, { id: string; defaultMessage: string }> = {
  recording: { id: 'fetch_source.recording', defaultMessage: 'Ghi & phát lại trình duyệt' },
  upload: { id: 'fetch_source.upload', defaultMessage: 'Người dùng tải tệp lên' },
  api: { id: 'fetch_source.api', defaultMessage: 'Gọi API' },
  live: { id: 'fetch_source.live', defaultMessage: 'Kết nối trực tiếp' },
};
export function fetchSourceLabel(source: string | null, intl: IntlShape): string {
  if (!source) return '';
  const meta = FETCH_SOURCE_LABEL[source];
  return meta ? intl.formatMessage({ id: meta.id, defaultMessage: meta.defaultMessage }) : source;
}

// ── Orchestration Diagram (classic @xyflow view) ─────────────────────────────
// Split into its own module for the React 300-LOC budget; re-exported here so the
// existing importers (OrchestratePhase + the TeamCreation host re-export) are
// unaffected.
export { OrchestrationDiagram } from './OrchestrationDiagram';

/** Persistent reason banner shown above a wizard "Tiếp" button when advancing is
 *  GATED by untaught browser-recording agents. The block previously fired only a
 *  transient toast, so a user who clicked Next saw nothing happen and thought the
 *  page had frozen — this keeps the WHY (+ a "Dạy ngay" link) on screen. */
export function GateNotice({ untaught, sessionId, firstAgentId }: {
  untaught: number; sessionId: string | null; firstAgentId?: string;
}) {
  if (untaught <= 0 || !firstAgentId) return null;
  const ctx = sessionId ? `?from=teams&session=${encodeURIComponent(sessionId)}` : '';
  return (
    <div
      data-testid="gate-needs-teaching"
      role="status"
      className="mt-4 rounded-md border border-status-warn-border bg-status-warn-bg/30 px-3 py-2 text-sm text-status-warn-text flex items-start gap-2"
    >
      <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" aria-hidden="true" />
      <span>
        <FormattedMessage
          id="team_creation.proceed.needs_teaching"
          defaultMessage="{n} tác nhân nguồn “ghi trình duyệt” cần được dạy trước khi tiếp."
          values={{ n: untaught }}
        />{' '}
        <Link to={`/builder/agents/${firstAgentId}/recording-studio${ctx}`} className="font-medium underline">
          <FormattedMessage id="team_creation.proceed.teach_now" defaultMessage="Dạy ngay" />
        </Link>
      </span>
    </div>
  );
}

// ── R-08: parallel / sequential authoring (writes EDGES only) ────────────────
// The user picks how the team RUNS; the control only ever ghi EDGES (depends_on) —
// the runtime `_run_frontier` already executes independent branches concurrently, so
// "song song" = REMOVE the edges between agents (siblings, no edge → frontier runs them
// together) and "nối tiếp" = ADD an A→B→C chain in node order. `parallel_groups` is
// re-derived server-side from the edge topology (we never compute it client-side).

export type RunMode = 'sequential' | 'parallel' | 'mixed';

/** Edges strictly BETWEEN two agents in the roster (ignores edges to/from gate or
 *  non-agent nodes — those are barriers the R-09 backend assertion governs, not this
 *  friendly authoring control). */
function agentAgentEdges(
  agentIds: Set<string>,
  edges: Array<{ source: string; target: string }>,
): Array<{ source: string; target: string }> {
  return edges.filter((e) => agentIds.has(e.source) && agentIds.has(e.target));
}

/** Classify the team's current shape from its agent-agent edges:
 *  • 'parallel'   — NO edge between any two agents (all independent → frontier runs together)
 *  • 'sequential' — the edges form ONE simple chain visiting every agent exactly once
 *  • 'mixed'      — anything else (a partial DAG the user built by hand). */
export function currentRunMode(
  agents: Array<{ id: string }>,
  edges: Array<{ source: string; target: string }>,
): RunMode {
  if (agents.length <= 1) return 'sequential';
  const ids = new Set(agents.map((a) => a.id));
  const aa = agentAgentEdges(ids, edges);
  if (aa.length === 0) return 'parallel';
  // A single chain over N agents has exactly N-1 edges, every node out-degree ≤1 and
  // in-degree ≤1, with one source (in-deg 0) and one sink (out-deg 0).
  if (aa.length !== agents.length - 1) return 'mixed';
  const outDeg = new Map<string, number>();
  const inDeg = new Map<string, number>();
  for (const e of aa) {
    outDeg.set(e.source, (outDeg.get(e.source) ?? 0) + 1);
    inDeg.set(e.target, (inDeg.get(e.target) ?? 0) + 1);
  }
  for (const id of ids) {
    if ((outDeg.get(id) ?? 0) > 1 || (inDeg.get(id) ?? 0) > 1) return 'mixed';
  }
  const sources = [...ids].filter((id) => (inDeg.get(id) ?? 0) === 0);
  const sinks = [...ids].filter((id) => (outDeg.get(id) ?? 0) === 0);
  return sources.length === 1 && sinks.length === 1 ? 'sequential' : 'mixed';
}

/** The minimal GraphOperation batch to move the team INTO `target` (idempotent —
 *  emits no ops when the team is already in that shape). Only the agent-agent edges
 *  are touched; barrier/gate edges are left intact for the backend coherence gate. */
export function edgeOpsForRunMode(
  agents: Array<{ id: string }>,
  edges: Array<{ source: string; target: string }>,
  target: 'sequential' | 'parallel',
): GraphOperation[] {
  const ids = new Set(agents.map((a) => a.id));
  const existing = agentAgentEdges(ids, edges);
  const ops: GraphOperation[] = [];
  // Drop every current agent-agent edge first (both modes rebuild from a clean slate).
  for (const e of existing) ops.push({ type: 'remove_edge', source: e.source, target: e.target });
  if (target === 'sequential') {
    // Chain the agents in roster order: A→B→C.
    const order = agents.map((a) => a.id);
    for (let i = 0; i < order.length - 1; i++) {
      ops.push({ type: 'add_edge', source: order[i], target: order[i + 1] });
    }
  }
  // 'parallel' just removes the inter-agent edges (siblings → frontier runs concurrently).
  // Idempotency: if the resulting add/remove set is a no-op for the current shape, callers
  // (the control) gate on currentRunMode so this never fires a redundant batch.
  return ops;
}

/** Friendly "chạy song song / nối tiếp" control (R-08). Renders two radio-style
 *  cards; choosing one writes EDGES via onApply(ops) (the shared graph/directive path).
 *  A GRAPH_INVALID refusal from the backend (R-09 barrier coherence) is surfaced by the
 *  parent as a GateNotice-style reason — this control just reports the chosen ops. */
export function RunModeControl({
  agents, edges, onApply, disabled,
}: {
  agents: AgentData[];
  edges: Array<{ source: string; target: string }>;
  onApply: (mode: 'sequential' | 'parallel', ops: GraphOperation[]) => void;
  disabled?: boolean;
}) {
  const intl = useIntl();
  const mode = useMemo(() => currentRunMode(agents, edges), [agents, edges]);
  if (agents.length < 2) return null;
  const choose = (target: 'sequential' | 'parallel') => {
    if (disabled) return;
    const ops = edgeOpsForRunMode(agents, edges, target);
    onApply(target, ops);
  };
  const OPTIONS: Array<{ value: 'sequential' | 'parallel'; titleId: string; titleDefault: string; descId: string; descDefault: string }> = [
    {
      value: 'sequential',
      titleId: 'team_creation.orchestrate.run_mode.sequential',
      titleDefault: 'Chạy nối tiếp',
      descId: 'team_creation.orchestrate.run_mode.sequential_desc',
      descDefault: 'Các đồng đội chạy lần lượt, người sau dùng kết quả người trước.',
    },
    {
      value: 'parallel',
      titleId: 'team_creation.orchestrate.run_mode.parallel',
      titleDefault: 'Chạy song song',
      descId: 'team_creation.orchestrate.run_mode.parallel_desc',
      descDefault: 'Các đồng đội độc lập chạy cùng lúc cho nhanh.',
    },
  ];
  return (
    <fieldset data-testid="run-mode-control" data-current-mode={mode} className="mt-4">
      <legend className="text-sm font-medium mb-1.5">
        <FormattedMessage id="team_creation.orchestrate.run_mode.legend" defaultMessage="Cách chạy đội" />
      </legend>
      <div role="radiogroup" aria-label={intl.formatMessage({ id: 'team_creation.orchestrate.run_mode.legend', defaultMessage: 'Cách chạy đội' })} className="flex flex-col gap-2 sm:flex-row sm:gap-3">
        {OPTIONS.map((opt) => {
          const selected = mode === opt.value;
          return (
            <button
              key={opt.value}
              type="button"
              role="radio"
              aria-checked={selected}
              data-testid={`run-mode-${opt.value}`}
              onClick={() => choose(opt.value)}
              disabled={disabled}
              className={`flex-1 text-left rounded-lg border px-3 py-2.5 transition-colors disabled:opacity-60 ${
                selected ? 'border-accent bg-accent-soft ring-1 ring-accent' : 'border-line-soft bg-paper hover:border-accent/50'
              }`}
            >
              <span className="flex items-center gap-2 text-sm font-medium text-ink">
                {selected && <CheckIcon className="h-3.5 w-3.5 text-accent" aria-hidden="true" />}
                <FormattedMessage id={opt.titleId} defaultMessage={opt.titleDefault} />
              </span>
              <span className="mt-0.5 block text-xs text-muted-foreground">
                <FormattedMessage id={opt.descId} defaultMessage={opt.descDefault} />
              </span>
            </button>
          );
        })}
      </div>
      {mode === 'mixed' && (
        <p data-testid="run-mode-mixed-hint" className="mt-1.5 text-xs text-muted-foreground">
          <FormattedMessage
            id="team_creation.orchestrate.run_mode.mixed_hint"
            defaultMessage="Đội đang có sơ đồ tuỳ chỉnh. Chọn một cách chạy ở trên để xếp lại, hoặc chỉnh trực tiếp trên sơ đồ."
          />
        </p>
      )}
    </fieldset>
  );
}

// W2 T-2.1 (moved from TeamCreation.tsx, TD-0092 recruit split): a determinate
// 3-step checklist shown during the long POST /propose await. `stage` = the ACTIVE
// step index (0..2); step < stage = done (✓), step === stage spins, > stage pending;
// stage === 3 → all done. Sole consumer is now RecruitAnalysisCard's compose line.
const PROPOSE_CHECKLIST_STEPS = [
  'team_creation.propose.checklist.analyze',
  'team_creation.propose.checklist.recruit',
  'team_creation.propose.checklist.wire',
] as const;

export function ProposeChecklist({ stage }: { stage: number }) {
  const intl = useIntl();
  return (
    <ul
      data-testid="propose-checklist"
      className="mt-3 space-y-1.5"
      aria-live="polite"
      aria-label={intl.formatMessage({ id: 'team_creation.propose.checklist.aria', defaultMessage: 'Tiến trình dựng đội' })}
    >
      {PROPOSE_CHECKLIST_STEPS.map((id, i) => {
        const done = i < stage;
        const active = i === stage;
        const state = done ? 'done' : active ? 'active' : 'pending';
        return (
          <li
            key={id}
            data-testid={`propose-checklist-step-${i}`}
            data-state={state}
            className={`flex items-center gap-2 text-xs ${done ? 'text-status-ok-text' : active ? 'text-ink' : 'text-muted-foreground'}`}
          >
            {done ? (
              <CheckIcon className="h-3.5 w-3.5 shrink-0 text-status-ok-text" aria-hidden="true" />
            ) : active ? (
              <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden="true" />
            ) : (
              <span className="h-3.5 w-3.5 shrink-0 rounded-full border border-line-soft" aria-hidden="true" />
            )}
            <FormattedMessage id={id} />
          </li>
        );
      })}
    </ul>
  );
}
