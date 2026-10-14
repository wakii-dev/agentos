// ── Recruit step panel (Phase 1 of the ONE wizard workflow) ──────────────────
// recruit → propose → orchestrate → trial → activate. Moved VERBATIM out of
// TeamCreation.tsx (TD-0092; whitespace-only re-indent). Presentational: every value
// arrives as a prop; the durable draft lives in `DraftState` and the ONLY durable
// write here (the team NAME) round-trips through the host's dispatch-backed `setName`
// (SET_NAME) — the ANALYZE orchestration (`handleAnalyze`) + the recruit idempotency
// baseline refs stay in the host (INV-1). The structured-intake op-chain surface is the
// EXISTING shared IntakePanel — reused, props passed through; no new editor (INV-2).
// The heavy sub-sections are split cohesively into RecruitInputForm (upload/describe/
// analyze) + RecruitAnalysisCard (analysis result) to keep each file < 300 LOC.
import type { Dispatch, RefObject, SetStateAction } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Badge } from '@/components/ui/badge';
import { Checkbox as ShadcnCheckbox } from '@/components/ui/checkbox';
import { type Unresolved } from '@/lib/api';
import type { Department, DomainMeta } from '@/types/api';
import { type Analysis, type AgentData, type Resolution } from './draftReducer';
import { QuickStartIntro } from './EntryModeSelector';
import { IntakePanel } from './IntakePanel';
import { RecruitInputForm } from './RecruitInputForm';
import { RecruitAnalysisCard } from './RecruitAnalysisCard';

export interface RecruitPhaseProps {
  // ── Identity / durable (read via props; the one durable write is name → setName) ──
  sessionId: string | null;
  name: string;
  /** Host writer that dispatches SET_NAME (dispatch stays in the host, INV-1). */
  setName: (name: string) => void;
  analysis: Analysis | null;
  intakeStructuredEnabled: boolean;
  /** Transient receipt token: remounts the shared panel to restore authoritative intake. */
  intakeRefreshVersion: number;
  /** Open resolvable-input gaps (DraftState SoT) — rendered by the reused IntakePanel. */
  unresolved: Unresolved[];
  // ── Department scope (multiselect over the DB catalog; CSV form_draft shape) ──
  deptCatalog: Department[];
  selectedDepts: Set<string>;
  departments: string;
  setDepartments: Dispatch<SetStateAction<string>>;
  toggleDept: (slug: string, checked: boolean) => void;
  // ── Domain override (auto-detected, user-overridable via the Domain SoT) ──
  domainPickerOpen: boolean;
  setDomainPickerOpen: Dispatch<SetStateAction<boolean>>;
  domainCatalog: DomainMeta[];
  onDomainOverride: (slug: string) => void;
  domainName: (slug: string | undefined | null) => string;
  // ── Input form (forwarded to RecruitInputForm) ──
  file: File | null;
  description: string;
  loading: boolean;
  acceptExts: string[];
  fileInputRef: RefObject<HTMLInputElement | null>;
  handleFileChosen: (f: File | null) => void;
  handleFileRemove: () => void;
  setDescription: Dispatch<SetStateAction<string>>;
  /** Kick off analyze — the host orchestration (POST + SSE wait + dispatch), INV-1. */
  handleAnalyze: () => void;
  // ── Analysis card (forwarded to RecruitAnalysisCard) ──
  analysisCardRef: RefObject<HTMLDivElement | null>;
  analysisFlash: boolean;
  changedAnalysisFields: string[];
  handlePropose: (opts?: { skipRestaleConfirm?: boolean }) => Promise<void>;
  proposeStage: number;
  // ── IntakePanel callbacks (dispatch-backed in the host, INV-1) + team reload ──
  onUnresolvedChange: (unresolved: Unresolved[]) => void;
  onResolutionRecorded: (transformIndex: number, resolution: Resolution) => void;
  reloadTeam: (opts?: { asBuild?: boolean }) => Promise<AgentData[] | undefined>;
}

export function RecruitPhase({
  sessionId,
  name,
  setName,
  analysis,
  intakeStructuredEnabled,
  intakeRefreshVersion,
  unresolved,
  deptCatalog,
  selectedDepts,
  departments,
  setDepartments,
  toggleDept,
  domainPickerOpen,
  setDomainPickerOpen,
  domainCatalog,
  onDomainOverride,
  domainName,
  file,
  description,
  loading,
  acceptExts,
  fileInputRef,
  handleFileChosen,
  handleFileRemove,
  setDescription,
  handleAnalyze,
  analysisCardRef,
  analysisFlash,
  changedAnalysisFields,
  handlePropose,
  proposeStage,
  onUnresolvedChange,
  onResolutionRecorded,
  reloadTeam,
}: RecruitPhaseProps) {
  const intl = useIntl();
  return (
            <section aria-labelledby="recruit-heading">
              <h2 id="recruit-heading" className="text-lg font-medium mb-3"><FormattedMessage id="team_creation.phase.recruit" /></h2>
              {/* R-01 + OQ-1: quick-start intro at the top of the single step-1 screen
                  — tells the user what to prepare (BRD/tài liệu, mô tả yêu cầu, nguồn dữ
                  liệu) before they describe the work or upload a source. Shown until a
                  session is minted (the analysis result then takes over the screen). */}
              {!sessionId && (
                <div className="mb-4">
                  <QuickStartIntro />
                </div>
              )}
              {/* The team FLOW DIAGRAM is intentionally NOT drawn at recruit. Recruit is
                  for getting the input + op-chain right; the workflow graph is rendered
                  cleanly only at the orchestrate ("Điều phối") phase once the team is built.
                  Drawing OrchestrationDiagram here on back-nav (agents present) was both
                  unnecessary and the root cause of the recruit-render crash (B5). */}
              {/* Team name — required before analysis so every draft is identifiable */}
              <div className="mb-3">
                <label htmlFor="tc-team-name" className="block text-sm font-medium mb-1">
                  <FormattedMessage id="team_creation.name.label" defaultMessage="Tên team" />
                </label>
                <input
                  id="tc-team-name"
                  data-testid="tc-team-name"
                  type="text"
                  maxLength={120}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                  placeholder={intl.formatMessage({ id: 'team_creation.name.placeholder', defaultMessage: 'VD: Đối soát ví điện tử Q2' })}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  aria-required="true"
                />
              </div>
              {/* Department scope — moved here from the activate step (Task 5).
                  Multiselect over the DB department catalog (Department SoT, GET
                  /departments), stored as a comma-separated slug string (the
                  persisted form_draft shape — unchanged). If the catalog is empty
                  (loading/unreachable) fall back to the free-text input so the
                  field is never blocked. NOT a precondition for Analyze. */}
              <div className="mb-3">
                <label htmlFor="tc-departments" className="block text-sm font-medium mb-1"><FormattedMessage id="team_creation.activate.departments" /></label>
                {deptCatalog.length > 0 ? (
                  <div
                    id="tc-departments"
                    data-testid="tc-departments"
                    role="group"
                    aria-label={intl.formatMessage({ id: 'team_creation.activate.departments' })}
                    className="flex flex-wrap gap-3"
                  >
                    {deptCatalog.map((d) => (
                      <label key={d.slug} className="flex items-center gap-1.5 text-sm" data-testid={`tc-dept-${d.slug}`}>
                        <ShadcnCheckbox
                          checked={selectedDepts.has(d.slug)}
                          onCheckedChange={(v) => toggleDept(d.slug, v === true)}
                        />
                        {d.name}
                      </label>
                    ))}
                  </div>
                ) : (
                  <Input id="tc-departments" data-testid="tc-departments" value={departments} onChange={(e) => setDepartments(e.target.value)} placeholder={intl.formatMessage({ id: 'team_creation.activate.departments.placeholder', defaultMessage: 'VD: Kế toán, Kho vận' })} />
                )}
              </div>
              {/* Domain — auto-detected by the LLM but USER-OVERRIDABLE (Task 5:
                  lifted out of the analysis card to render here, still gated on an
                  existing analysis — no domain picker before analyze, since the
                  backend detects the domain from the document). The picker reads the
                  active Domain SoT; the override flows to the activated workflow's
                  `domain`. "Sửa" reveals an inline select. */}
              {analysis && (
                <div className="mb-3">
                  <div className="flex items-center gap-2 flex-wrap">
                    {domainPickerOpen ? (
                      <select
                        data-testid="tc-domain-override"
                        aria-label={intl.formatMessage({ id: 'team_creation.analysis.domain_override_label', defaultMessage: 'Chọn lĩnh vực' })}
                        className="rounded-md border border-input bg-background px-2 py-1 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                        value={domainCatalog.some((d) => d.slug === analysis.domain) ? analysis.domain : ''}
                        onChange={(e) => { if (e.target.value) onDomainOverride(e.target.value); }}
                        autoFocus
                      >
                        {!domainCatalog.some((d) => d.slug === analysis.domain) && (
                          <option value="" disabled>{analysis.domain}</option>
                        )}
                        {domainCatalog.map((d) => (
                          <option key={d.slug} value={d.slug}>{d.name}</option>
                        ))}
                      </select>
                    ) : (
                      <>
                        <Badge variant="outline" data-testid="tc-domain-badge">
                          <FormattedMessage id="team_creation.analysis.domain_detected" values={{ domain: domainName(analysis.domain) }} />
                        </Badge>
                        <Button
                          type="button"
                          variant="link"
                          size="sm"
                          className="h-auto p-0 text-xs"
                          data-testid="tc-domain-edit"
                          onClick={() => setDomainPickerOpen(true)}
                        >
                          <FormattedMessage id="team_creation.analysis.domain_edit" defaultMessage="Sửa" />
                        </Button>
                      </>
                    )}
                  </div>
                </div>
              )}
              <RecruitInputForm
                file={file}
                description={description}
                name={name}
                analysis={analysis}
                loading={loading}
                acceptExts={acceptExts}
                fileInputRef={fileInputRef}
                handleFileChosen={handleFileChosen}
                handleFileRemove={handleFileRemove}
                setDescription={setDescription}
                handleAnalyze={handleAnalyze}
              />

              {analysis && (
                <RecruitAnalysisCard
                  analysis={analysis}
                  analysisCardRef={analysisCardRef}
                  analysisFlash={analysisFlash}
                  changedAnalysisFields={changedAnalysisFields}
                  intakeStructuredEnabled={intakeStructuredEnabled}
                  loading={loading}
                  handlePropose={handlePropose}
                  proposeStage={proposeStage}
                />
              )}

              {/* Structured-intake "Cổng vào" (spec teams-new-intake-mapping-layer
                  R-02/R-04). Mounted as the front intake step for tenants with the
                  intake.structured flag on (read from the session/bootstrap detail);
                  OFF leaves the flow unchanged. It surfaces the mapped assessment + the
                  live readiness checklist; "Dựng đội" runs the deterministic build +
                  contract gate and, on a clean build, advances to propose.
                  teams-unified-flow R-04: the old `!isConversational` gate is GONE — the
                  intake panel ALWAYS shows in the single unified flow (no entry-mode
                  fork to compete with). */}
              {intakeStructuredEnabled && sessionId && analysis && (
                <div className="mt-4" data-testid="intake-step">
                  <IntakePanel
                    key={`${sessionId}:${intakeRefreshVersion}`}
                    sessionId={sessionId}
                    name={name.trim() || undefined}
                    // intake-resolvable-inputs (R-4/R-5): DraftState is the SoT (INV-1). The
                    // panel renders `unresolved`; every intake response pushes the current
                    // gap list back via onUnresolvedChange (SET_UNRESOLVED) and each pick is
                    // audited via onResolutionRecorded (SET_RESOLUTION).
                    unresolved={unresolved}
                    onUnresolvedChange={onUnresolvedChange}
                    onResolutionRecorded={onResolutionRecorded}
                    // Fix C: a successful build must SURFACE the agents — reload the team
                    // from the server, then advance to propose ONLY if agents actually
                    // landed (never advance to an empty propose view). reloadTeam returns
                    // the freshly-fetched agents so the advance is guarded on real data.
                    onBuilt={() => { void reloadTeam({ asBuild: true }); }}
                  />
                </div>
              )}
            </section>
  );
}
