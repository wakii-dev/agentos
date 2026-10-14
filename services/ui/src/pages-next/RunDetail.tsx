/**
 * RunDetail V2 — `/runs/:id` behind VISUAL_V2 flag.
 * V2 design: HeroGradient header, ArtifactList, DiffViewer for approvals,
 * TimestampRelative, StatusBadge, brand accent approve button.
 */
import { useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { toast } from 'sonner';
import { motion } from 'framer-motion';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorState } from '@/components/composite/ErrorState';
import { HeroGradient, StatusBadge, TimestampRelative } from '@/components/foundation';
import { fadeInUp, stagger } from '@/lib/motion';
import { api } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { ErrorMessage } from '@/components/composite/ErrorMessage';
import { useAgentWork } from '@/hooks/useAgentWork';
import { AgentWorkDAGView } from '@/components/RunDetail/AgentWorkDAGView';
import { AgentDetailPanel } from '@/components/RunDetail/AgentDetailPanel';
import { TrustSignalsBanner } from '@/components/RunDetail/TrustSignalsBanner';
import { RerunAgentModal } from '@/components/RunDetail/RerunAgentModal';
import { BindSessionDialog } from '@/components/RunDetail/BindSessionDialog';
import { ArtifactList } from '@/components/RunDetail/ArtifactList';
import { FinalReportSection } from '@/components/RunDetail/FinalReportSection';
import { ApprovalDetailSheet, type Approval } from '@/components/approvals/ApprovalDetailSheet';
import { ArrowLeft, AlertTriangle } from 'lucide-react';
import type { AgentWorkNode } from '@/types/agent-work';
import { mapErrorToCta, agentIdFromReason, type FailureCategory } from '@/lib/runFailure';

// Re-export the failure classifier from its shared home (lib/runFailure) so the
// long-standing public surface of this module is unchanged (RunDetail.failure
// test + any external importer keep working) while the single implementation now
// lives in one place, shared with the run DAG node-level error label.
export { mapErrorToCta, agentIdFromReason };
export type { FailureCategory };

const STATUS_MAP: Record<string, 'ok' | 'warn' | 'err' | 'info' | 'neutral'> = {
  succeeded: 'ok', completed: 'ok', failed: 'err', cancelled: 'neutral',
  running: 'info', awaiting_approval: 'warn', pending: 'neutral',
};

/** Mailbox for the "Liên hệ hỗ trợ" CTA (no in-app support page yet, R-4). */
const SUPPORT_EMAIL = 'agentops-support@frt.vn';

interface Run {
  run_id: string;
  workflow_id: string;
  workflow_version: string;
  status: string;
  started_at: string;
  finished_at?: string;
  error?: string;
  /** Parsed run inputs (GET /runs/:id maps inputs_json → inputs). Used to
   *  prefill the RunNew wizard on "rerun whole" (issue #8 Fix 5). */
  inputs?: Record<string, unknown>;
  /** Per-step outputs (GET /runs/:id maps outputs_json → outputs):
   *  `{ step_id: { output_name: value } }`. The final report output is a
   *  serialized ReportArtifact (object with `frame` + `columns`); rendered
   *  inline by <FinalReportSection> so a user can verify the result without
   *  downloading. */
  outputs?: Record<string, unknown>;
  steps?: { id: string | number; step_id: string; step_type: string; status: string; started_at?: string; finished_at?: string }[];
  artifacts?: { id: string | number; name: string; size_bytes: number; path: string }[];
  approvals?: { approval_id: string; step_id: string; status: string; approver_role?: string; decided_by?: string; run_id?: string; payload?: Record<string, unknown> }[];
  audit?: { id: string | number; event_type: string; actor?: string; created_at: string; payload_json?: string; agent_id?: string; display_name_at_decision?: string; agent_kind?: string }[];
}

export default function RunDetailV2() {
  const { id } = useParams<{ id: string }>();
  const intl = useIntl();
  const qc = useQueryClient();
  const navigate = useNavigate();

  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [rerunTarget, setRerunTarget] = useState<AgentWorkNode | null>(null);
  const [approvalSheet, setApprovalSheet] = useState<Approval | null>(null);
  // R-4 — "Xem chi tiết" toggles the raw run.error block below the banner.
  const [showRawError, setShowRawError] = useState(false);
  const [bindOpen, setBindOpen] = useState(false);
  // Persistent canonical error banner for cancel/action failures.
  const [actionError, setActionError] = useState<unknown>(null);

  const runQuery = useQuery<Run>({
    queryKey: ['run', id],
    queryFn: () => api.getRun(id!),
    enabled: !!id,
    refetchInterval: 5000,
  });

  const agentWorkQuery = useAgentWork(id);

  const selectedAgent = useMemo<AgentWorkNode | null>(() => {
    if (!selectedTaskId || !agentWorkQuery.data) return null;
    return agentWorkQuery.data.nodes.find((n) => n.task_id === selectedTaskId) ?? null;
  }, [selectedTaskId, agentWorkQuery.data]);

  const cancelMutation = useMutation({
    mutationFn: () => api.cancelRun(id!),
    onSuccess: () => {
      setActionError(null);
      qc.invalidateQueries({ queryKey: ['run', id] });
      qc.invalidateQueries({ queryKey: ['agent-work', id] });
      toast.success(intl.formatMessage({ id: 'run.toast.cancelled' }));
    },
    onError: (e: Error) => {
      setActionError(e);
      toast.error(formatApiError(e, intl, 'run.toast.cancelFailed'));
    },
  });

  const rerunAgentMutation = useMutation({
    mutationFn: ({ agentId, reason }: { agentId: string; reason: string }) => api.rerunAgent(id!, agentId, reason),
    onSuccess: (data: { status: string; message?: string }) => {
      if (data.status === 'feature_disabled') {
        toast.info(data.message ?? intl.formatMessage({ id: 'agent.rerun.disabled' }));
      } else {
        qc.invalidateQueries({ queryKey: ['agent-work', id] });
        toast.success(intl.formatMessage({ id: 'agent.rerun.queued' }));
      }
      setRerunTarget(null);
    },
    onError: (e: Error) => toast.error(intl.formatMessage({ id: 'agent.rerun.failed' }), { description: e.message }),
  });

  const decideMutation = useMutation({
    mutationFn: ({ approvalId, status, category, noteText }: { approvalId: string; status: 'approved' | 'rejected'; category: string; noteText: string }) =>
      api.decide(approvalId, status, { reason_category: category, reason_note: noteText }),
    onSuccess: (_data, vars) => {
      qc.invalidateQueries({ queryKey: ['run', id] });
      qc.invalidateQueries({ queryKey: ['approvals'] });
      toast.success(vars.status === 'approved'
        ? intl.formatMessage({ id: 'approvals.toast.approved' })
        : intl.formatMessage({ id: 'approvals.toast.rejected' }),
      );
      setApprovalSheet(null);
    },
    onError: (e: Error) => toast.error(intl.formatMessage({ id: 'approvals.toast.failed' }), { description: e.message }),
  });

  const isLoading = runQuery.isLoading || agentWorkQuery.isLoading;
  const run = runQuery.data;
  const work = agentWorkQuery.data;
  const status = run?.status ?? work?.status ?? '';
  const isTerminal = ['succeeded', 'completed', 'failed', 'cancelled'].includes(status);

  // R-3 (AC-3.2) — diagnostic banner for a legacy *stepless* run. The R2 BE
  // contract now emits EVERY planned node from the workflow definition, so a
  // run with a resolvable definition always carries nodes (status `pending`
  // until an invocation exists). A legacy run created before R1 produced no
  // invocations at all → every planned node stays `pending` even after the run
  // reaches a terminal state. That is a workflow with no runnable steps, NOT a
  // genuine success/failure.
  //
  // R-4 — this banner FALSE-FIRED on a run that DID execute an activity and
  // failed early: the failed step's downstream nodes are still `pending`, so the
  // old `nodes.every(pending|queued)` predicate matched and we showed the
  // misleading "no runnable steps — recreate the team" banner instead of the
  // concrete failure reason. Tighten so this is true ONLY for a genuinely
  // stepless run: terminal, nodes present, AND no node ever started
  // (no `started_at`), AND no node failed, AND the run-level signal confirms it
  // (run.error is NOT_RUNNABLE, or the run actually succeeded with zero
  // executed steps). A failed run with a real error falls through to the FAILURE
  // banner (R-4 item 2). When in doubt, prefer the failure banner.
  const isSteplessRun = useMemo<boolean>(() => {
    if (!isTerminal) return false;
    const nodes = work?.nodes ?? [];
    if (nodes.length === 0) return false; // no definition → handled by run.dag.empty
    const allUnstarted = nodes.every(
      (n) => (n.status === 'pending' || n.status === 'queued') && !n.started_at,
    );
    if (!allUnstarted) return false;
    const noFailedNode = !nodes.some((n) => n.status === 'failed');
    if (!noFailedNode) return false;
    const errIndicatesNotRunnable = /NOT_RUNNABLE/i.test(run?.error ?? '');
    // Genuinely stepless: either the run-level error explicitly says NOT_RUNNABLE,
    // or it reached `succeeded` having executed nothing (zero invocations).
    return errIndicatesNotRunnable || status === 'succeeded';
  }, [isTerminal, work?.nodes, run?.error, status]);

  // R-4 (item 1) — surface WHY a run failed with a SPECIFIC reason + classify it
  // into a CTA category. The data exists end-to-end (a failed agent-work node
  // carries node.error from agent_invocations.error_code; GET /runs/:id carries
  // run.error, now enriched by the BE to carry the inner Temporal cause + type
  // instead of the opaque "Activity task failed" wrapper). Prefer the first
  // FAILED agent-work node's error (the concrete per-step cause), fall back to
  // run.error. mapErrorToCta() classifies the reason string so the banner can
  // render the right call-to-action buttons. Only computed when failed.
  const failure = useMemo<{ reason: string | null; category: FailureCategory; agentId?: string } | null>(() => {
    if (status !== 'failed') return null;
    const failedNode = (work?.nodes ?? []).find(
      (n) => n.status === 'failed' && !!n.error,
    );
    const reason = failedNode?.error ?? run?.error ?? null;
    const { category } = mapErrorToCta(reason, failedNode?.agent_id);
    // Prefer the failed work-node's agent_id; when the failure happened at the
    // activity level (no failed node), recover it from the reason string so the
    // bind dialog can target the right step instead of the dead-end fallback.
    const agentId = failedNode?.agent_id ?? agentIdFromReason(reason);
    return { reason, category, agentId };
  }, [status, work?.nodes, run?.error]);
  const failureReason = failure?.reason ?? null;

  if (isLoading) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-24 w-full rounded-lg" />
        <Skeleton className="h-[640px] w-full rounded-lg" />
      </div>
    );
  }

  if (runQuery.isError || agentWorkQuery.isError) {
    const msg = (runQuery.error ?? agentWorkQuery.error) as Error | undefined;
    return <ErrorState message={msg?.message ?? intl.formatMessage({ id: 'runDetail.v2.loadError', defaultMessage: 'Lỗi tải dữ liệu lượt chạy' })} onRetry={() => { runQuery.refetch(); agentWorkQuery.refetch(); }} />;
  }

  if (!run || !work) return null;

  const pendingApprovals = (run.approvals ?? []).filter((a) => a.status === 'pending');
  const wfName = work.workflow?.display_name ?? work.workflow?.id ?? id;
  const statusKey = STATUS_MAP[status] ?? 'neutral';

  return (
    <motion.div className="space-y-6" variants={stagger()} initial="hidden" animate="visible">
      {/* Hero header with subtle gradient */}
      <motion.div variants={fadeInUp}>
        <HeroGradient variant="subtle" className="rounded-lg border border-line-soft shadow-1">
          <div className="p-5">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div className="min-w-0 flex-1 space-y-1">
                <Link to="/runs" className="inline-flex items-center gap-1 text-[13px] leading-[1.5] text-muted-foreground hover:text-ink">
                  <ArrowLeft className="h-3 w-3" aria-hidden="true" />
                  {intl.formatMessage({ id: 'run.backToRuns' })}
                </Link>
                <h1 className="text-[32px] leading-[1.15] font-bold tracking-[-0.02em] text-ink truncate" data-testid="run-header-title">
                  {wfName}
                </h1>
                <div className="flex flex-wrap items-center gap-3 mt-1">
                  <span data-testid="run-status-pill">
                    <StatusBadge
                      status={statusKey}
                      label={intl.formatMessage({ id: `status.${status}`, defaultMessage: status })}
                      pulse={status === 'running'}
                    />
                  </span>
                  <span className="text-[13px] leading-[1.4] font-mono text-muted-foreground">{id}</span>
                  {run.started_at && (
                    <span className="flex items-center gap-1 text-[13px] leading-[1.5] text-muted-foreground">
                      {intl.formatMessage({ id: 'run.started' })}:
                      <TimestampRelative value={run.started_at} />
                    </span>
                  )}
                  {run.finished_at && (
                    <span className="flex items-center gap-1 text-[13px] leading-[1.5] text-muted-foreground">
                      {intl.formatMessage({ id: 'run.finished' })}:
                      <TimestampRelative value={run.finished_at} />
                    </span>
                  )}
                </div>
                {/* Cross-domain runs: surface the domain packs involved (R-07). */}
                {(work.domains?.length ?? 0) > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 mt-2" data-testid="run-header-domains">
                    <span className="text-[12px] text-muted-foreground uppercase tracking-wide">
                      {intl.formatMessage({ id: 'run.header.domains', defaultMessage: 'Miền nghiệp vụ' })}:
                    </span>
                    {work.domains!.map((d) => (
                      <span
                        key={d}
                        className="inline-block px-2 py-0.5 rounded-full text-[12px] font-medium bg-accent-soft text-accent"
                        data-testid={`run-domain-chip-${d}`}
                      >
                        {d}
                      </span>
                    ))}
                  </div>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                {canRerun(isTerminal) && (
                  <Button
                    size="sm"
                    variant="outline"
                    data-testid="run-rerun-all"
                    onClick={() => {
                      // Issue #8 Fix 5: re-run whole → navigate to the RunNew wizard
                      // prefilled from this run's inputs so the user re-confirms
                      // sessions through the now-fixed gate/preflight (reuse gating,
                      // NOT a one-click server re-dispatch). RunNew hydrates from
                      // router state (location.state.prefillInputs).
                      navigate(`/workflows/${run.workflow_id}/run`, {
                        state: { prefillInputs: run.inputs ?? {} },
                      });
                    }}
                  >
                    {intl.formatMessage({ id: 'run.action.rerunAll' })}
                  </Button>
                )}
                {!isTerminal && (
                  <Button size="sm" variant="outline" className="border-status-err/30 text-status-err hover:bg-status-err-bg" onClick={() => cancelMutation.mutate()}>
                    {intl.formatMessage({ id: 'run.action.cancel' })}
                  </Button>
                )}
              </div>
            </div>
          </div>
        </HeroGradient>
      </motion.div>

      {/* Action error banner — cancel or other mutation failures */}
      {actionError !== null && (
        <motion.div variants={fadeInUp}>
          <ErrorMessage
            error={actionError}
            surface="run_detail.action"
            data-testid="run-action-error-banner"
          />
        </motion.div>
      )}

      {/* Failure banner — surfaces the concrete reason a run failed + actionable
          next-step CTAs by error category (R-4). Never a bare opaque message.
          Gated on !isSteplessRun: a `failed` + NOT_RUNNABLE run that ALSO carries
          all-pending planned nodes (the R2 BE contract emits every planned node
          even for a workflow with no runnable steps) would otherwise trip BOTH
          this banner (category='not_runnable') AND the stepless banner below,
          rendering the "Tạo lại đội" CTA twice. The yellow stepless banner is the
          more specific NOT_RUNNABLE surface and already carries that CTA, so it
          wins; this red banner stands down for genuinely-stepless runs. */}
      {status === 'failed' && failure && !isSteplessRun && (
        <motion.div variants={fadeInUp}>
          <div
            role="alert"
            data-testid="run-failure-banner"
            className="rounded-lg border border-status-err/30 bg-status-err-bg p-4 flex flex-col gap-3"
          >
            <div className="flex items-start gap-3">
              <AlertTriangle className="h-5 w-5 shrink-0 text-status-err mt-0.5" aria-hidden="true" />
              <div className="min-w-0">
                <p className="text-[14px] leading-[1.5] font-semibold text-status-err">
                  {intl.formatMessage({ id: 'run.failedReason' })}
                </p>
                <p className="text-[13px] leading-[1.55] text-ink break-words">
                  <span className="text-muted-foreground">
                    {intl.formatMessage({ id: 'run.failure.reasonLabel' })}:{' '}
                  </span>
                  <span data-testid="run-failure-reason">
                    {failureReason ?? intl.formatMessage({ id: 'run.failedReason.unknown' })}
                  </span>
                </p>
              </div>
            </div>

            {/* Call-to-action buttons by category. */}
            <div className="flex flex-wrap items-center gap-2 pl-8">
              {failure.category === 'not_runnable' && (
                <Button
                  size="sm"
                  variant="outline"
                  data-testid="run-failure-cta-recreate-team"
                  // "Recreate the team" → the team-creation flow at /teams/new
                  // (the real, route-backed entry point — the same destination
                  // the Templates "new" button uses). There is no /templates/:id
                  // detail route, so navigating there would silently bounce to
                  // the catch-all /dashboard, reproducing the user's "I don't
                  // know what to do" complaint.
                  onClick={() => navigate('/teams/new')}
                >
                  {intl.formatMessage({ id: 'run.failure.cta.recreateTeam' })}
                </Button>
              )}

              {failure.category === 'session' && (
                <Button
                  size="sm"
                  variant="outline"
                  data-testid="run-failure-cta-new-session"
                  onClick={() => setBindOpen(true)}
                >
                  {intl.formatMessage({ id: 'run.failure.cta.bindSession' })}
                </Button>
              )}

              {failure.category === 'permission' && (
                <Button asChild size="sm" variant="outline" data-testid="run-failure-cta-support">
                  {/* No in-app support page exists yet — open a pre-addressed
                      support email so the CTA is a real, accessible action
                      rather than a dead route (catch-all → /dashboard). */}
                  <a href={`mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent(`AgentOps run ${id} failed (access denied)`)}`}>
                    {intl.formatMessage({ id: 'run.failure.cta.support' })}
                  </a>
                </Button>
              )}

              {/* Rerun is offered for every recoverable category (generic + session). */}
              {(failure.category === 'generic' || failure.category === 'session') && (
                <Button
                  size="sm"
                  variant="outline"
                  data-testid="run-failure-cta-rerun"
                  onClick={() => {
                    // Mirror the Rerun-All gate: navigate to the RunNew wizard
                    // prefilled from this run's inputs so the user re-confirms
                    // sessions through the preflight (reuse gating, not a blind
                    // server re-dispatch).
                    navigate(`/workflows/${run.workflow_id}/run`, {
                      state: { prefillInputs: run.inputs ?? {} },
                    });
                  }}
                >
                  {intl.formatMessage({ id: 'run.failure.cta.rerun' })}
                </Button>
              )}

              {/* "View details" toggles the raw error for generic + permission. */}
              {(failure.category === 'generic' || failure.category === 'permission') && (
                <Button
                  size="sm"
                  variant="ghost"
                  data-testid="run-failure-cta-view-details"
                  aria-expanded={showRawError}
                  onClick={() => setShowRawError((v) => !v)}
                >
                  {intl.formatMessage({ id: 'run.failure.cta.viewDetails' })}
                </Button>
              )}
            </div>

            {/* Raw error detail — revealed by "Xem chi tiết"; also links to the
                full audit log for forensic follow-up. */}
            {showRawError && (
              <div className="pl-8" data-testid="run-failure-raw">
                <pre className="whitespace-pre-wrap break-words rounded-md bg-status-err-bg/60 border border-status-err/20 p-3 text-[12px] leading-[1.5] font-mono text-ink">
                  {run.error ?? failureReason ?? intl.formatMessage({ id: 'run.failedReason.unknown' })}
                </pre>
                <Link to={`/runs/${id}/audit`} className="mt-2 inline-block text-[13px] text-accent hover:underline">
                  {intl.formatMessage({ id: 'audit.title' })} →
                </Link>
              </div>
            )}
          </div>
        </motion.div>
      )}

      <TrustSignalsBanner trust={work.trust_signals ?? null} visible={status === 'awaiting_approval'} />

      {/* DAG canvas — R-3 (AC-3.1). The R2 BE contract emits every planned node
          of the workflow definition (status `pending` until an invocation
          exists), so the orchestration diagram renders the full planned graph
          from the moment the run exists and lights up per-node live as
          useAgentWork refetches (5s poll while non-terminal + SSE). */}
      <motion.div variants={fadeInUp}>
        <Card className="shadow-1 border-line-soft">
          <CardHeader className="pb-2">
            <CardTitle className="text-[16px] leading-[1.4] font-semibold">
              {intl.formatMessage({ id: 'run.dag.title' })}
            </CardTitle>
          </CardHeader>
          <CardContent>
            {/* AC-3.2 — legacy stepless run: a terminal run whose planned nodes
                never started. Show an actionable diagnostic banner ABOVE the
                (all-pending) diagram instead of a misleading blank/green state. */}
            {isSteplessRun && (
              <div
                role="alert"
                data-testid="run-stepless-banner"
                className="mb-3 rounded-lg border border-status-warn/30 bg-status-warn-bg p-4 flex flex-col gap-3"
              >
                <div className="flex items-start gap-3">
                  <AlertTriangle className="h-5 w-5 shrink-0 text-status-warn mt-0.5" aria-hidden="true" />
                  <p className="text-[13px] leading-[1.55] text-ink break-words">
                    {intl.formatMessage({ id: 'run.dag.stepless' })}
                  </p>
                </div>
                <div className="pl-8">
                  <Button
                    size="sm"
                    variant="outline"
                    data-testid="run-stepless-cta-recreate-team"
                    // See the failure-banner recreate CTA above: route to the
                    // real /teams/new flow, not the non-existent /templates/:id.
                    onClick={() => navigate('/teams/new')}
                  >
                    {intl.formatMessage({ id: 'run.dag.stepless.cta.recreateTeam' })}
                  </Button>
                </div>
              </div>
            )}
            {work.nodes.length === 0 ? (
              <p className="text-[14px] leading-[1.55] text-muted-foreground py-6 text-center">
                {intl.formatMessage({ id: 'run.dag.empty' })}
              </p>
            ) : (
              <AgentWorkDAGView data={work} selectedTaskId={selectedTaskId} onSelectAgent={(taskId) => setSelectedTaskId(taskId)} />
            )}
          </CardContent>
        </Card>
      </motion.div>

      {/* Pending approvals — click opens sheet with DiffViewer */}
      {pendingApprovals.length > 0 && (
        <motion.div variants={fadeInUp} className="space-y-2">
          {pendingApprovals.map((a) => (
            <Card
              key={a.approval_id}
              className="shadow-1 border-line-soft cursor-pointer hover:border-accent/40 transition-colors"
              onClick={() => setApprovalSheet({ ...a, run_id: run.run_id } as Approval)}
            >
              <CardContent className="p-4 flex items-center justify-between">
                <div>
                  <p className="text-[14px] leading-[1.55] font-medium">
                    {intl.formatMessage({ id: 'run.approval.title' }, { step: a.step_id })}
                  </p>
                  <p className="text-[13px] leading-[1.5] text-muted-foreground">
                    {intl.formatMessage({ id: 'run.approval.summary' }, { role: a.approver_role })}
                  </p>
                </div>
                <StatusBadge status="warn" label={intl.formatMessage({ id: 'status.pending', defaultMessage: 'Chờ duyệt' })} />
              </CardContent>
            </Card>
          ))}
        </motion.div>
      )}

      {/* Result — inline "Kết quả" report so a user can VERIFY a succeeded run's
          final report (the serialized ReportArtifact in run.outputs) WITHOUT
          downloading. Renders nothing when no report-shaped output exists. */}
      <motion.div variants={fadeInUp}>
        <FinalReportSection outputs={run.outputs} />
      </motion.div>

      {/* Artifacts — unified list */}
      <motion.div variants={fadeInUp}>
        <Card className="shadow-1 border-line-soft">
          <CardHeader className="pb-2">
            <CardTitle className="text-[16px] leading-[1.4] font-semibold">
              {intl.formatMessage({ id: 'run.artifacts' })}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ArtifactList artifacts={run.artifacts ?? []} />
          </CardContent>
        </Card>
      </motion.div>

      {/* Audit summary */}
      {(run.audit ?? []).length > 0 && (
        <motion.div variants={fadeInUp}>
          <Card className="shadow-1 border-line-soft">
            <CardHeader className="pb-2 flex flex-row items-center justify-between">
              <CardTitle className="text-[16px] leading-[1.4] font-semibold">
                {intl.formatMessage({ id: 'run.audit' })}
              </CardTitle>
              <Link to={`/runs/${id}/audit`} className="text-[13px] text-accent hover:underline">
                {intl.formatMessage({ id: 'audit.title' })} →
              </Link>
            </CardHeader>
            <CardContent>
              <ul className="space-y-1">
                {(run.audit ?? []).slice(0, 5).map((evt) => (
                  <li key={evt.id} className="flex items-center gap-2 text-[13px] leading-[1.5] text-muted-foreground">
                    <TimestampRelative value={evt.created_at} className="shrink-0" />
                    <span className="text-ink font-medium">{evt.event_type}</span>
                    {evt.actor && <span>· {evt.actor}</span>}
                    {evt.display_name_at_decision && <span>· {evt.display_name_at_decision}</span>}
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </motion.div>
      )}

      <AgentDetailPanel open={selectedAgent !== null} agent={selectedAgent} onClose={() => setSelectedTaskId(null)} onRerun={(a) => setRerunTarget(a)} />
      <RerunAgentModal open={rerunTarget !== null} agent={rerunTarget} submitting={rerunAgentMutation.isPending} onClose={() => setRerunTarget(null)} onConfirm={(reason) => { if (!rerunTarget) return; rerunAgentMutation.mutate({ agentId: rerunTarget.agent_id, reason }); }} />
      <BindSessionDialog open={bindOpen} onClose={() => setBindOpen(false)} agentId={failure?.agentId} runId={id ?? ''} />

      <ApprovalDetailSheet
        approval={approvalSheet}
        open={approvalSheet !== null}
        onOpenChange={(o) => { if (!o) setApprovalSheet(null); }}
        onApprove={(approvalId, category, noteText) => decideMutation.mutate({ approvalId, status: 'approved', category, noteText })}
        onReject={(approvalId, category, noteText) => decideMutation.mutate({ approvalId, status: 'rejected', category, noteText })}
        deciding={decideMutation.isPending}
      />
    </motion.div>
  );
}

function canRerun(isTerminal: boolean): boolean {
  return isTerminal;
}
