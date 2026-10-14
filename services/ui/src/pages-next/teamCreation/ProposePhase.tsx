// ── Propose step panel (Phase 2 of the ONE wizard workflow) ──────────────────
// recruit → propose → orchestrate → trial → activate. Moved VERBATIM out of
// TeamCreation.tsx (TD-0092; whitespace-only re-indent). Presentational: every
// value arrives as a prop; durable draft state stays in `DraftState` and every
// write goes back through the host's dispatch-backed handlers passed here (INV-1).
// The op-chain edit surface is the EXISTING shared AgentOperationsList /
// ReuseAgentPicker / DirectivePanel — no new editor is introduced (INV-2).
import type { Dispatch, MutableRefObject, SetStateAction } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Link } from 'react-router-dom';
import { ArrowRight, Loader2, RotateCcw, ExternalLink, Check as CheckIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { EmptyState } from '@/components/composite/EmptyState';
import { EmptyIllustration } from '@/components/foundation';
import { DirectivePanel } from '@/components/builder/DirectivePanel';
import { ReuseAgentPicker } from '@/components/builder/ReuseAgentPicker';
import { initials, avatarColor } from '@/lib/avatarUtils';
import { archetypeGroupLabel } from '@/components/neon-flow/statusVisual';
import { type ReusableAgent } from '@/lib/api';
import type { ProposedNewType } from '@/types/api';
import { isTaught, fetchSource, effectiveFetchSource, type AgentData, type GraphData, type RuleCoverage } from './draftReducer';
import { AgentOperationsList } from './AgentOperationsList';
import { ActivityConfigEditor } from './ActivityConfigEditor';
import { GateNotice, humanizeTypeId, archetypeBadgeClass, fetchSourceLabel } from './phaseHelpers';
import type { UnsupportedReportFormat } from './reportFormats';

export interface ProposePhaseProps {
  agents: AgentData[];
  graph: GraphData;
  sessionId: string | null;
  loading: boolean;
  proposeStale: boolean;
  ruleCoverage: RuleCoverage;
  newTypesNeeded: ProposedNewType[];
  reuseApplyingId: string | null;
  untaughtRecordingAgents: AgentData[];
  reportFormatIssues: UnsupportedReportFormat[];
  /** type_id → display_name map from the archetype registry (group badge label). */
  archetypeDisplayName: Map<string, string>;
  agentInputColumns: Record<string, Array<{ column: string }>>;
  /** Build/refresh the proposed team (LLM compose) — the host callback (idempotent). */
  handlePropose: (opts?: { skipRestaleConfirm?: boolean }) => Promise<void>;
  /** Replace one proposed slot with a previously-built agent (persist→reload path). */
  handleReuseAgent: (agentId: string, candidate: ReusableAgent) => Promise<void>;
  /** Shared phase-advance handler — step 2 → step 3 (unchanged host logic). */
  goNextGated: () => void;
  /** Apply a directive-panel graph change (round-trips through the reducer). */
  handleGraphUpdate: (newGraph: { nodes: unknown[]; edges: unknown[]; parallel_groups?: string[][] }) => void;
  /** Reload the team after an inline spec edit (the RELOAD path — reducer owns merge). */
  reloadTeam: (opts?: { asBuild?: boolean }) => Promise<AgentData[] | undefined>;
  setSelectedAgent: Dispatch<SetStateAction<AgentData | null>>;
  setProfileOpen: Dispatch<SetStateAction<boolean>>;
  /** Remember the trigger element so focus can restore when the profile sheet closes. */
  panelTriggerRef: MutableRefObject<HTMLElement | null>;
}

export function ProposePhase({
  agents,
  graph,
  sessionId,
  loading,
  proposeStale,
  ruleCoverage,
  newTypesNeeded,
  reuseApplyingId,
  untaughtRecordingAgents,
  reportFormatIssues,
  archetypeDisplayName,
  agentInputColumns,
  handlePropose,
  handleReuseAgent,
  goNextGated,
  handleGraphUpdate,
  reloadTeam,
  setSelectedAgent,
  setProfileOpen,
  panelTriggerRef,
}: ProposePhaseProps) {
  const intl = useIntl();
  return (
            <section aria-labelledby="propose-heading">
              <h2 id="propose-heading" className="text-lg font-medium mb-3"><FormattedMessage id="team_creation.propose.title" /></h2>
              {/* W2 T-2.4: the analysis changed (re-analyze / domain / chat refine) but
                  this team is the OLD one. Surface it instead of letting the user act on
                  a stale proposal; one click rebuilds it (with the F-05 confirm). */}
              {proposeStale && agents.length > 0 && (
                <div data-testid="propose-stale-banner" className="mb-3 rounded-md bg-status-warn-bg p-3 text-sm flex items-center justify-between gap-3" role="status">
                  <span className="flex items-center gap-2">
                    <RotateCcw className="h-4 w-4 shrink-0 text-status-warn-text" strokeWidth={1.75} aria-hidden />
                    <FormattedMessage id="team_creation.propose.stale" defaultMessage="Phân tích đã thay đổi — đội bên dưới là bản cũ." />
                  </span>
                  <Button size="sm" variant="secondary" onClick={() => handlePropose()} disabled={loading}>
                    <FormattedMessage id="team_creation.propose.refresh" defaultMessage="Cập nhật đội" />
                  </Button>
                </div>
              )}
              {ruleCoverage.status !== 'covered' && agents.length > 0 && (
                <div data-testid="rule-coverage-warning" className="mb-3 rounded-md bg-status-warn-bg p-3 text-sm text-status-warn-text" role="alert">
                  <FormattedMessage
                    id="team_creation.propose.ruleCoverage"
                    defaultMessage="Đội hiện tại chưa thực thi đầy đủ yêu cầu nghiệp vụ: {rules}. Hãy cập nhật thao tác agent hoặc làm rõ yêu cầu trước khi kích hoạt."
                    values={{ rules: [...ruleCoverage.uncovered, ...ruleCoverage.ambiguous].join(', ') }}
                  />
                </div>
              )}
              {reportFormatIssues.length > 0 && (
                <div data-testid="report-format-warning" className="mb-3 rounded-md border border-status-warn-border bg-status-warn-bg p-3 text-sm text-status-warn-text" role="alert">
                  {reportFormatIssues.map((issue) => (
                    <p key={`${issue.agentId}-${issue.requestedFormat}`}>
                      <FormattedMessage
                        id="team_creation.report.unsupported_short"
                        defaultMessage={'Định dạng đầu ra “{format}” hiện chưa được hỗ trợ. Vui lòng sửa cấu hình output tại {agentName} bằng danh sách định dạng trong dropdown.'}
                        values={{ format: issue.requestedFormat, agentName: issue.agentName }}
                      />
                    </p>
                  ))}
                </div>
              )}
              {/* F-22 fix: render each missing-type proposal as a humanized id +
                  reason (not "[object Object]"), state that it's already queued for
                  review, and LINK to the /agent-type-proposals queue the composer
                  auto-submitted them to. */}
              {newTypesNeeded.length > 0 && (
                <div data-testid="propose-new-types-banner" className="mb-3 rounded-md bg-status-warn-bg p-3 text-sm space-y-2" role="status">
                  <p className="font-medium text-status-warn-text">
                    <FormattedMessage id="team_creation.propose.newTypes.title" defaultMessage="Cần vai trò mới chưa có sẵn" />
                  </p>
                  <ul className="space-y-1.5">
                    {newTypesNeeded.map((nt) => (
                      <li key={nt.proposed_id} data-testid={`new-type-${nt.proposed_id}`} className="text-status-warn-text">
                        <span className="font-medium text-ink">{humanizeTypeId(nt.proposed_id)}</span>
                        {nt.reason ? <span className="text-muted-foreground"> — {nt.reason}</span> : null}
                      </li>
                    ))}
                  </ul>
                  <p className="text-xs text-muted-foreground">
                    <FormattedMessage
                      id="team_creation.propose.newTypes.submitted"
                      defaultMessage="Các vai trò này đã được gửi vào hàng chờ duyệt để quản trị viên xem xét."
                    />
                  </p>
                  <Link
                    to="/agent-type-proposals"
                    data-testid="new-types-proposals-link"
                    className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                  >
                    <FormattedMessage id="team_creation.propose.newTypes.link" defaultMessage="Xem hàng chờ duyệt vai trò" />
                    <ExternalLink className="h-3 w-3" aria-hidden="true" />
                  </Link>
                </div>
              )}
              {agents.length === 0 ? (
                // Fix D (kills #9): NEVER a terminal dead-end. A propose view with zero
                // agents is recoverable in one click — surface an explicit "Dựng đội" CTA
                // wired to handlePropose (the deterministic build), not a bare illustration.
                <EmptyState
                  icon={<EmptyIllustration variant="list" />}
                  title={intl.formatMessage({ id: 'team_creation.propose.empty', defaultMessage: 'No agents proposed yet' })}
                  description={intl.formatMessage({
                    id: 'team_creation.propose.empty_hint',
                    defaultMessage: 'Chưa có đồng đội nào. Bấm "Dựng đội" để hệ thống đề xuất đội ngũ từ phân tích.',
                  })}
                  action={(
                    <Button onClick={() => handlePropose()} disabled={loading} data-testid="propose-empty-cta">
                      {loading ? (
                        <><Loader2 className="mr-1 h-4 w-4 animate-spin" aria-hidden="true" />
                          <FormattedMessage id="team_creation.loading.proposing" /></>
                      ) : (
                        <FormattedMessage id="team_creation.intake.build" defaultMessage="Dựng đội" />
                      )}
                    </Button>
                  )}
                />
              ) : (
              // T-3.3: dropped the hardcoded pb-[280px] — the DirectivePanel below
              // is a normal-flow sibling (sticky, not a fixed overlay), so it
              // reserves its own space and the last card is never obscured.
              <div data-testid="phase-2-agents" className={`space-y-3 ${proposeStale ? 'opacity-60' : ''}`}>
                {agents.map((a) => (
                  <div key={a.id} className="flex gap-3 p-4 rounded-lg border border-line-soft bg-paper hover:shadow-1 transition-shadow cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" onClick={(e) => { panelTriggerRef.current = e.currentTarget; setSelectedAgent(a); setProfileOpen(true); }} tabIndex={0} role="button">
                    {/* T-3.3: persona avatar (initials + deterministic color) instead of
                        a bare sequence number — each teammate reads as a person, not a row. */}
                    <span
                      className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-white text-xs font-bold select-none"
                      style={{ background: avatarColor(a.name) }}
                      aria-hidden="true"
                    >
                      {initials(a.name)}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-semibold text-sm text-ink">{a.name}</span>
                        {/* R-24/T-24: archetype color-coded badge */}
                        <Badge variant="outline" className={`text-[11px] ${archetypeBadgeClass(a.archetype)}`} data-archetype={a.archetype}>
                          {intl.formatMessage({ id: 'team_creation.propose.group_prefix', defaultMessage: 'Tổ' })} {archetypeGroupLabel(a.archetype, intl, archetypeDisplayName)}
                        </Badge>
                        {/* Teach status: ONLY a fetch agent whose SOURCE is browser
                            recording needs teaching. An upload/api/live fetch agent
                            shows NO teach badge (it never needs a recording) — only a
                            neutral source chip — so it never looks blocked. Keys off
                            effectiveFetchSource(a), the single SoT every affordance
                            shares (a spec-less fetch agent defaults to recording). */}
                        {effectiveFetchSource(a) === 'recording' ? (
                          isTaught(a) ? (
                            <Badge variant="outline" data-testid="agent-taught-badge" className="text-[11px] bg-status-ok-bg text-status-ok border-status-ok/30">
                              <CheckIcon className="h-3 w-3 mr-0.5" />
                              {intl.formatMessage({ id: 'team_creation.propose.taught', defaultMessage: 'Đã dạy' })}
                            </Badge>
                          ) : (
                            <Badge variant="outline" data-testid="agent-needs-teaching-badge" className="text-[11px] bg-status-warn-bg text-status-warn border-status-warn/30">
                              {intl.formatMessage({ id: 'team_creation.propose.needs_teaching', defaultMessage: 'Cần dạy' })}
                            </Badge>
                          )
                        ) : fetchSource(a) ? (
                          <Badge variant="outline" data-testid="agent-source-chip" className="text-[11px]">
                            {fetchSourceLabel(fetchSource(a), intl)}
                          </Badge>
                        ) : null}
                      </div>
                      <p className="text-sm text-muted-foreground mt-1 line-clamp-2">{a.mission?.split('\n')[0]}</p>
                      {/* R-6: concrete, editable list of the agent's data-handling
                          operations. Reads the embedded agent_spec.operations[] (no
                          fetch); inline edits persist via the existing spec-edit endpoint.
                          Degrades to nothing when agent_spec/operations are absent. */}
                      {a.agent_spec && (
                        <AgentOperationsList
                          agentId={a.id}
                          sessionId={sessionId || ''}
                          spec={a.agent_spec}
                          onSaved={reloadTeam}
                          onOpenEditor={() => { panelTriggerRef.current = null; setSelectedAgent(a); setProfileOpen(true); }}
                        />
                      )}
                      {(a.activity_backed || a.archetype === 'dataset_sink' || a.archetype === 'dataset_source') && sessionId && (
                        <ActivityConfigEditor
                          sessionId={sessionId}
                          agentId={a.id}
                          archetype={a.archetype}
                          config={a.config_draft}
                          columns={(agentInputColumns[a.id] ?? []).map((item) => item.column)}
                          onSaved={reloadTeam}
                        />
                      )}
                      {/* Reuse: replace THIS slot with a previously-built agent of the
                          same archetype (brings its ops + taught recording). Opt-in; not
                          choosing keeps the auto-proposed agent. */}
                      <ReuseAgentPicker
                        archetype={a.archetype}
                        applying={reuseApplyingId === a.id}
                        disabled={!sessionId}
                        onSelect={(candidate) => handleReuseAgent(a.id, candidate)}
                      />
                    </div>
                  </div>
                ))}
              </div>
              )}
              <GateNotice untaught={untaughtRecordingAgents.length} sessionId={sessionId} firstAgentId={untaughtRecordingAgents[0]?.id} />
              <Button className="mt-4" data-testid="propose-next" onClick={goNextGated}><FormattedMessage id="team_creation.propose.submit" /> <ArrowRight className="ml-1 h-4 w-4" /></Button>
              {/* R-21/T-21: sticky DirectivePanel so it's always reachable below the agent list */}
              {sessionId && (
                <div data-testid="directive-panel-sticky" className="sticky bottom-2 mt-4 z-10 bg-paper rounded-lg shadow-2">
                  <DirectivePanel sessionId={sessionId} currentGraph={graph} onApplied={handleGraphUpdate} onUndone={handleGraphUpdate} />
                </div>
              )}
            </section>
  );
}
