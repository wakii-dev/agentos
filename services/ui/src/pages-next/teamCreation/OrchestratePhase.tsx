// ── Orchestrate step panel (Phase 3 of the ONE wizard workflow) ──────────────
// recruit → propose → orchestrate → trial → activate. Moved VERBATIM out of
// TeamCreation.tsx (TD-0092; whitespace-only re-indent). Presentational: every
// value arrives as a prop; the durable graph lives in `DraftState` and every edit
// round-trips through the host's dispatch-backed handlers passed here (INV-1). The
// diagram + run-mode surface reuse the EXISTING shared components
// (NeonOrchestrationDiagram / OrchestrationDiagram / RunModeControl / DirectivePanel)
// — no new op-chain editor is introduced (INV-2).
import type { Dispatch, MutableRefObject, SetStateAction } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { ArrowRight, Sparkles, LayoutGrid } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { ErrorMessage } from '@/components/composite/ErrorMessage';
import { DirectivePanel } from '@/components/builder/DirectivePanel';
import { NeonOrchestrationDiagram } from '@/components/neon-flow';
import { type GraphOperation } from '@/lib/api';
import { ApiError } from '@/lib/api-errors';
import { type AgentData, type GraphData } from './draftReducer';
import { GateNotice, OrchestrationDiagram, RunModeControl } from './phaseHelpers';

export interface OrchestratePhaseProps {
  agents: AgentData[];
  graph: GraphData;
  sessionId: string | null;
  loading: boolean;
  orchNeon: boolean;
  /** Archetype ids from the registry — the neon diagram's "add node" menu. */
  archetypeIds: string[];
  runModeError: string[] | null;
  untaughtRecordingAgents: AgentData[];
  setOrchNeon: Dispatch<SetStateAction<boolean>>;
  /** Apply a deterministic graph-op batch (drag/connect/delete/add) — host callback. */
  handleGraphOps: (ops: GraphOperation[]) => Promise<void>;
  /** Open the profile panel for a clicked node — host callback. */
  handleNodeClick: (agentId: string) => void;
  /** Apply a directive-panel graph change (round-trips through the reducer). */
  handleGraphUpdate: (newGraph: { nodes: unknown[]; edges: unknown[]; parallel_groups?: string[][] }) => void;
  /** Apply a parallel/sequential run-mode change (writes EDGES) — host callback. */
  handleRunModeApply: (mode: 'sequential' | 'parallel', ops: GraphOperation[]) => Promise<void>;
  /** Shared phase-advance handler — step 3 → step 4 (unchanged host logic). */
  goNextGated: () => void;
  /** Remember the trigger element so focus can restore when the profile sheet closes. */
  panelTriggerRef: MutableRefObject<HTMLElement | null>;
}

export function OrchestratePhase({
  agents,
  graph,
  sessionId,
  loading,
  orchNeon,
  archetypeIds,
  runModeError,
  untaughtRecordingAgents,
  setOrchNeon,
  handleGraphOps,
  handleNodeClick,
  handleGraphUpdate,
  handleRunModeApply,
  goNextGated,
  panelTriggerRef,
}: OrchestratePhaseProps) {
  const intl = useIntl();
  return (
            <section aria-labelledby="orchestrate-heading">
              <h2 id="orchestrate-heading" className="text-lg font-medium mb-3"><FormattedMessage id="team_creation.orchestrate.title" /></h2>
              <p className="text-xs text-muted-foreground mb-2"><FormattedMessage id="team_creation.orchestrate.clickNode" /></p>
              <div data-testid="phase-3-graph" className="rounded-lg border border-line-soft bg-paper-2 overflow-hidden">
                <div className="flex justify-end gap-1 p-2">
                  <Button size="sm" variant={orchNeon ? 'secondary' : 'ghost'} onClick={() => setOrchNeon(true)} aria-pressed={orchNeon}>
                    <Sparkles size={14} aria-hidden="true" />
                    {intl.formatMessage({ id: 'run.dag.view.neon', defaultMessage: 'Neon' })}
                  </Button>
                  <Button size="sm" variant={!orchNeon ? 'secondary' : 'ghost'} onClick={() => setOrchNeon(false)} aria-pressed={!orchNeon}>
                    <LayoutGrid size={14} aria-hidden="true" />
                    {intl.formatMessage({ id: 'run.dag.view.classic', defaultMessage: 'Cổ điển' })}
                  </Button>
                </div>
                {orchNeon ? (
                  <div className="w-full h-[480px]">
                    <NeonOrchestrationDiagram
                      agents={agents}
                      orchestration={{
                        nodes: graph.nodes || [],
                        edges: graph.edges || [],
                        parallel_groups: graph.parallel_groups || [],
                      }}
                      onGraphOps={handleGraphOps}
                      addNodeArchetypes={archetypeIds}
                      onNodeClick={(id) => {
                      panelTriggerRef.current = null;
                      handleNodeClick(id);
                    }} />
                  </div>
                ) : (
                  <OrchestrationDiagram agents={agents} orchestration={{ edges: graph.edges || [], parallel_groups: graph.parallel_groups || [] }} onNodeClick={(id) => {
                    panelTriggerRef.current = null; // graph node — no row to restore focus to
                    handleNodeClick(id);
                  }} />
                )}
              </div>
              {sessionId && (
                <div data-testid="directive-panel-sticky" className="sticky bottom-2 mt-4 z-10 bg-paper rounded-lg shadow-2">
                  <DirectivePanel sessionId={sessionId} currentGraph={graph} onApplied={handleGraphUpdate} onUndone={handleGraphUpdate} />
                </div>
              )}
              {/* R-08: friendly parallel/sequential authoring (writes EDGES only; the
                  runtime frontier already runs independent branches concurrently). ON for
                  all tenants (OQ-2). */}
              <RunModeControl
                agents={agents}
                edges={graph.edges || []}
                onApply={handleRunModeApply}
                disabled={loading}
              />
              {/* R-09: a barrier-coherence refusal (GRAPH_INVALID) surfaces via the shared
                  ErrorMessage presenter so the user sees what/where/fix consistently with
                  other canonical errors. The graph is unchanged on a refusal. */}
              {runModeError !== null && (
                <ErrorMessage
                  data-testid="run-mode-graph-invalid"
                  error={new ApiError(422, 'Graph Invalid', JSON.stringify({
                    type: '/problems/workflow-contract-invalid',
                    title: intl.formatMessage({ id: 'errors.title.workflow_contract' }),
                    status: 422,
                    detail: intl.formatMessage({
                      id: 'team_creation.orchestrate.run_mode.graph_invalid',
                      defaultMessage: 'Chưa thể xếp song song — một bước kiểm duyệt cần chạy trước các bước nó canh. Hãy giữ bước đó nối tiếp trước các bước phụ thuộc.',
                    }),
                    instance: '/problem-instances/run-mode-invalid',
                    code: 'WORKFLOW_CONTRACT_INVALID',
                    category: 'workflow_contract',
                    retryable: false,
                    trace_id: 'run-mode-invalid',
                    location: { scope: 'team_graph', phase: 'orchestrate' },
                    context: {
                      phase_label: intl.formatMessage({ id: 'team_creation.phase.orchestrate' }),
                      step_name: intl.formatMessage({ id: 'team_creation.phase.orchestrate' }),
                      step_task: intl.formatMessage({
                        id: 'team_creation.orchestrate.run_mode.graph_invalid',
                        defaultMessage: 'Hãy giữ bước kiểm duyệt nối tiếp trước các bước phụ thuộc.',
                      }),
                    },
                    resolution: { detail: intl.formatMessage({
                      id: 'team_creation.orchestrate.run_mode.correction_hint',
                      defaultMessage: 'Hãy giữ bước kiểm duyệt nối tiếp trước các bước phụ thuộc rồi thử lại.',
                    }) },
                    errors: runModeError.map((msg, i) => ({
                      code: 'GRAPH_INVALID', detail: msg, pointer: `/graph/edges/${i}`,
                    })),
                  }))}
                  surface="team_creation.orchestrate"
                  className="mt-3"
                />
              )}
              <GateNotice untaught={untaughtRecordingAgents.length} sessionId={sessionId} firstAgentId={untaughtRecordingAgents[0]?.id} />
              <Button className="mt-4" data-testid="orchestrate-next" onClick={goNextGated}><FormattedMessage id="team_creation.next" /> <ArrowRight className="ml-1 h-4 w-4" /></Button>
            </section>
  );
}
