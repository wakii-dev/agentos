// ── Recruit analysis-result card (part of Phase 1 of the ONE wizard workflow) ─
// recruit → propose → orchestrate → trial → activate. Moved VERBATIM out of
// TeamCreation.tsx (TD-0092; whitespace-only re-indent) alongside the recruit-phase
// split. Presentational: `analysis` (already narrowed non-null by the host gate) +
// its flash/changed markers arrive as props; the classic "Tiếp"→/propose build
// round-trips through the host's `handlePropose` (INV-1). No new op-chain editor is
// introduced (INV-2). The compose-progress checklist reuses the shared ProposeChecklist.
import type { RefObject } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { ArrowRight, Loader2, Sparkles } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent } from '@/components/ui/card';
import { type Analysis } from './draftReducer';
import { ProposeChecklist } from './phaseHelpers';

export interface RecruitAnalysisCardProps {
  /** The analysis result (host gates rendering on non-null, so it's always present). */
  analysis: Analysis;
  /** Scroll/highlight target so a chat-driven refine can bring the card into view. */
  analysisCardRef: RefObject<HTMLDivElement | null>;
  /** Brief ring highlight after a chat-driven analysis change (T-2.3). */
  analysisFlash: boolean;
  /** Analysis sub-sections a chat refine just changed → the "Đã sửa" badge (T-2.3). */
  changedAnalysisFields: string[];
  /** When structured intake is ON the classic "Tiếp"→/propose button is hidden (B1). */
  intakeStructuredEnabled: boolean;
  loading: boolean;
  /** Build/refresh the proposed team — the host callback (idempotent, INV-1). */
  handlePropose: (opts?: { skipRestaleConfirm?: boolean }) => Promise<void>;
  /** Determinate compose-progress stage: -1 idle, 0..2 active, 3 done. */
  proposeStage: number;
}

export function RecruitAnalysisCard({
  analysis,
  analysisCardRef,
  analysisFlash,
  changedAnalysisFields,
  intakeStructuredEnabled,
  loading,
  handlePropose,
  proposeStage,
}: RecruitAnalysisCardProps) {
  const intl = useIntl();
  return (
                <Card ref={analysisCardRef} className={`mt-4 transition-shadow ${analysisFlash ? 'ring-2 ring-status-warn-text shadow-2' : ''}`} data-testid="analysis-card">
                  <CardContent className="pt-5 space-y-5">
                    {/* Title — first meaningful line of summary */}
                    <div>
                      <h3 className="text-base font-semibold text-ink inline-flex items-center gap-2 flex-wrap">
                        {(analysis.summary?.split('\n')[0] || '').replace(/^Quy trình tự động:\s*/i, '').trim() || intl.formatMessage({ id: 'team_creation.analysis.title', defaultMessage: 'Kết quả phân tích' })}
                        {/* W2 T-2.3: a "Đã sửa" badge so a chat-driven analysis change is
                            SEEN on the card itself, not just flashed (F-RT). */}
                        {changedAnalysisFields.length > 0 && (
                          <Badge
                            data-testid="analysis-changed-badge"
                            variant="outline"
                            className="text-[10px] px-1.5 py-0 bg-status-warn-bg text-status-warn-text border-status-warn/30"
                          >
                            <Sparkles className="h-3 w-3 mr-0.5" strokeWidth={1.75} aria-hidden />
                            <FormattedMessage id="team_creation.analysis.changed_badge" defaultMessage="Đã sửa" />
                          </Badge>
                        )}
                      </h3>
                      <div className="flex items-center gap-2 mt-2 flex-wrap">
                        {/* Domain override moved to step 1 (recruit), directly below the
                            team-name input — no longer rendered inside this analysis card.
                            R-13/T-16: 3-tier confidence — green ≥0.8, yellow 0.6-0.79, red <0.6.
                            UX-trust fix: the badge reflects the GROUNDED headline (derived from
                            the actual extracted structure), NOT the LLM's self-report. Prefer
                            `grounded_confidence` when present; fall back to `confidence` (which the
                            backend now also points at the grounded number) for older resumed drafts. */}
                        {(() => {
                          const headlineConfidence =
                            typeof analysis.grounded_confidence === 'number'
                              ? analysis.grounded_confidence
                              : analysis.confidence;
                          return (
                            <Badge
                              data-testid="confidence-badge"
                              data-tier={headlineConfidence >= 0.8 ? 'high' : headlineConfidence >= 0.6 ? 'medium' : 'low'}
                              data-grounded="true"
                              className={
                                headlineConfidence >= 0.8 ? 'bg-status-ok-bg text-status-ok-text' :
                                headlineConfidence >= 0.6 ? 'bg-status-warn-bg text-status-warn-text' :
                                'bg-status-err-bg text-status-err-text'
                              }
                              variant="outline"
                            >
                              <FormattedMessage id="team_creation.analysis.confidence" values={{ value: (headlineConfidence * 100).toFixed(0) + '%' }} />
                            </Badge>
                          );
                        })()}
                      </div>
                    </div>

                    {/* Stats summary line */}
                    <p className="text-sm text-muted-foreground">
                      {intl.formatMessage({ id: 'team_creation.analysis.stats', defaultMessage: 'Gồm {sources} nguồn dữ liệu, {rules} quy tắc nghiệp vụ, {gates} bước cần người duyệt.' }, {
                        sources: analysis.data_sources?.length ?? 0,
                        rules: analysis.requirements?.length ?? 0,
                        gates: analysis.human_gates?.length ?? 0,
                      })}
                    </p>

                    {/* R-20/T-20: collapsible secondary sections — Title+Stats stay expanded, the rest collapse to reduce overload */}
                    {/* Data sources */}
                    {(analysis.data_sources?.length ?? 0) > 0 && (
                      <details data-testid="analysis-section-data-sources" className="group">
                        <summary className="cursor-pointer list-none">
                          <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-2 flex items-center gap-1.5">
                            <span className="inline-block transition-transform group-open:rotate-90" aria-hidden="true">›</span>
                            <FormattedMessage id="team_creation.analysis.data_sources" /> ({analysis.data_sources.length})
                          </h4>
                        </summary>
                        <ul className="space-y-1.5">
                          {analysis.data_sources.map((ds, i) => (
                            <li key={i} className="text-sm">
                              <span className="font-medium text-ink">{ds.name}</span>
                              <span className="text-muted-foreground"> — {ds.description}</span>
                            </li>
                          ))}
                        </ul>
                      </details>
                    )}

                    {/* Required login sessions (R-05/T-06) */}
                    {(analysis.required_sessions?.length ?? 0) > 0 && (
                      <details data-testid="analysis-section-required-sessions" className="group" open>
                        <summary className="cursor-pointer list-none">
                          <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-2 flex items-center gap-1.5">
                            <span className="inline-block transition-transform group-open:rotate-90" aria-hidden="true">›</span>
                            <FormattedMessage id="team_creation.analysis.required_sessions" defaultMessage="Phiên đăng nhập cần thiết" /> ({analysis.required_sessions!.length})
                          </h4>
                        </summary>
                        <ul className="space-y-1.5">
                          {analysis.required_sessions!.map((rs, i) => (
                            <li key={i} className="text-sm flex items-center gap-2">
                              <span className="font-medium text-ink">{rs.display_name}</span>
                              {rs.matched ? (
                                <Badge variant="outline" className="text-status-ok-text">
                                  <FormattedMessage id="team_creation.analysis.session_in_catalog" defaultMessage="trong danh mục" />
                                </Badge>
                              ) : (
                                <Badge variant="outline" className="text-status-warn-text">
                                  <FormattedMessage id="team_creation.analysis.session_add_catalog" defaultMessage="cần thêm vào danh mục" />
                                </Badge>
                              )}
                            </li>
                          ))}
                        </ul>
                      </details>
                    )}

                    {/* Business rules */}
                    {(analysis.requirements?.length ?? 0) > 0 && (
                      <details data-testid="analysis-section-business-rules" className="group">
                        <summary className="cursor-pointer list-none">
                          <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-2 flex items-center gap-1.5">
                            <span className="inline-block transition-transform group-open:rotate-90" aria-hidden="true">›</span>
                            <FormattedMessage id="team_creation.analysis.business_rules" /> ({analysis.requirements.length})
                          </h4>
                        </summary>
                        <ul className="space-y-1">
                          {analysis.requirements.map((r, i) => <li key={i} className="text-sm text-muted-foreground">• {r}</li>)}
                        </ul>
                      </details>
                    )}

                    {/* Human gates */}
                    {(analysis.human_gates?.length ?? 0) > 0 && (
                      <details data-testid="analysis-section-human-gates" className="group">
                        <summary className="cursor-pointer list-none">
                          <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-2 flex items-center gap-1.5">
                            <span className="inline-block transition-transform group-open:rotate-90" aria-hidden="true">›</span>
                            <FormattedMessage id="team_creation.analysis.human_gates" /> ({analysis.human_gates.length})
                          </h4>
                        </summary>
                        <ul className="space-y-1">
                          {analysis.human_gates.map((g, i) => (
                            <li key={i} className="text-sm">
                              <span className="font-medium text-ink">{g.role}</span>
                              <span className="text-muted-foreground"> — {g.required_action}</span>
                            </li>
                          ))}
                        </ul>
                      </details>
                    )}

                    {/* Suggested agents preview */}
                    {/* R-14/T-17: no hardcoded VN names — use "Agent #N" until backend returns name */}
                    {(analysis.suggested_agents?.length ?? 0) > 0 && (() => {
                      const guessGroup = (desc: string) => {
                        const d = desc.toLowerCase();
                        if (d.includes('lấy') || d.includes('fetch') || d.includes('dữ liệu từ')) return intl.formatMessage({ id: 'team_creation.group.fetch' });
                        if (d.includes('chuẩn') || d.includes('xử lý')) return intl.formatMessage({ id: 'team_creation.group.transform' });
                        if (d.includes('đối soát') || d.includes('so khớp')) return intl.formatMessage({ id: 'team_creation.group.reconcile' });
                        if (d.includes('phát hiện') || d.includes('bất thường')) return intl.formatMessage({ id: 'team_creation.group.reconcile' });
                        if (d.includes('báo cáo') || d.includes('tạo báo')) return intl.formatMessage({ id: 'team_creation.group.report' });
                        if (d.includes('thông báo') || d.includes('gửi')) return intl.formatMessage({ id: 'team_creation.group.notify' });
                        if (d.includes('duyệt') || d.includes('phê')) return intl.formatMessage({ id: 'team_creation.group.approval' });
                        return intl.formatMessage({ id: 'team_creation.group.transform' });
                      };
                      return (
                      <details data-testid="analysis-section-suggested-agents" className="group">
                        <summary className="cursor-pointer list-none">
                          <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-2 flex items-center gap-1.5">
                            <span className="inline-block transition-transform group-open:rotate-90" aria-hidden="true">›</span>
                            <FormattedMessage id="team_creation.analysis.suggested_agents" /> ({analysis.suggested_agents.length})
                          </h4>
                        </summary>
                        <ol className="space-y-2 list-none">
                          {analysis.suggested_agents.map((a, i) => {
                            const desc = a.replace(/^Agent\s*/i, '');
                            const fallbackName = intl.formatMessage({ id: 'team_creation.analysis.agent_placeholder' }, { n: i + 1 });
                            const group = guessGroup(desc);
                            return (
                              <li key={i} className="text-sm">
                                <span className="font-semibold text-ink">{i + 1}. {fallbackName}</span>
                                <span className="text-muted-foreground"> — </span>
                                <Badge variant="outline" className="text-[10px] px-1.5 py-0">{intl.formatMessage({ id: 'team_creation.propose.group_prefix' })} {group}</Badge>
                                <p className="text-muted-foreground mt-0.5 ml-5">{desc}</p>
                              </li>
                            );
                          })}
                        </ol>
                      </details>
                      );
                    })()}

                    {/* AI-native chat moved to a PERSISTENT corner drawer present in all
                        5 phases (AC-5.1 + R-12) — see the fixed chat dock + its floating
                        launcher (FAB) rendered below. It was previously embedded here and
                        only reachable in recruit. */}

                    {/* The "go manual" recommendation is gated on the GROUNDED headline
                        (prefer grounded_confidence; fall back to confidence) — it fires only
                        when the RESULT is genuinely thin, never on a low LLM self-score. */}
                    {(typeof analysis.grounded_confidence === 'number' ? analysis.grounded_confidence : analysis.confidence) < 0.6 && (
                      <p className="text-sm text-destructive"><FormattedMessage id="team_creation.analysis.lowConfidence" /></p>
                    )}
                    {/* teams-unified-flow B1 (dual-build-path root fix): the classic
                        "Tiếp"→/propose (compose_team_from_analysis on the RAW analysis,
                        bypassing the intake op-chain + its readiness gate) is shown ONLY
                        when structured intake is OFF. When intake is active, the ONE build
                        path is the gated "Dựng đội" in the IntakePanel below — so neither a
                        not-ready team nor a divergent classic team can be built here. */}
                    {!intakeStructuredEnabled && (
                      <Button className="mt-2" onClick={() => handlePropose()} disabled={loading}>
                        {loading ? (
                          <><Loader2 className="mr-1 h-4 w-4 animate-spin" aria-hidden="true" />
                            <FormattedMessage id="team_creation.loading.proposing" /></>
                        ) : (
                          <><FormattedMessage id="team_creation.next" /> <ArrowRight className="ml-1 h-4 w-4" /></>
                        )}
                      </Button>
                    )}
                    {/* W2 T-2.1: a determinate 3-step checklist replaces the vague
                        "Có thể mất 1–2 phút" line while composing the team (F-09 — chờ
                        mù tiến độ). Each stage flips to a check as it completes. */}
                    {proposeStage >= 0 && (
                      <ProposeChecklist stage={proposeStage} />
                    )}
                  </CardContent>
                </Card>
  );
}
