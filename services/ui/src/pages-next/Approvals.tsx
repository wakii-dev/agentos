/**
 * Approvals V2 — behind VISUAL_V2 flag.
 * Decomposed: list here, detail in ApprovalDetailSheet.
 * StatusBadge, stagger motion, Toolbar + shadcn Select, lucide icons.
 */
import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useIntl } from 'react-intl';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { toast } from 'sonner';
import { AlertTriangle, Clock, CheckCircle2, XCircle } from 'lucide-react';
import { Card, CardContent } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs';
import { PageHeader } from '@/components/composite/PageHeader';
import { EmptyState } from '@/components/composite/EmptyState';
import { ErrorState } from '@/components/composite/ErrorState';
import { StatusBadge, Toolbar, TimestampRelative } from '@/components/foundation';
import { EmptyIllustration } from '@/components/foundation';
import { ApprovalDetailSheet, type Approval } from '@/components/approvals/ApprovalDetailSheet';
import { EscalatedBadge, QuorumProgress } from '@/components/approvals/GovernanceBadges';
import { fadeInUp, stagger } from '@/lib/motion';
import { api } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { isPendingDecision } from '@/types/api';
import { useSSE } from '@/hooks/useSSE';
import { workflowDisplayNameVi } from '@/lib/workflowLabels';

type ApprovalStatus = 'pending' | 'approved' | 'rejected' | 'all';

const RISK_STATUS_MAP = { low: 'ok', med: 'warn', high: 'err' } as const;

const STEP_TITLE_MAP: Record<string, string> = {
  resubmit_approval: 'approvals.step.resubmit_approval',
  manual_review: 'approvals.step.manual_review',
  finance_approval: 'approvals.step.finance_approval',
};

function humanizeStepId(stepId: string): string {
  return stepId.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

export default function ApprovalsV2() {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const [tab, setTab] = useState<ApprovalStatus>('pending');
  const [selected, setSelected] = useState<Approval | null>(null);

  const { data: items = [], isLoading, error, refetch } = useQuery<Approval[]>({
    queryKey: ['approvals', tab],
    queryFn: () => api.listApprovals(tab === 'all' ? undefined : tab),
  });

  const { data: pendingCountData } = useQuery<Approval[]>({
    queryKey: ['approvals', 'pending-count'],
    queryFn: () => api.listApprovals('pending'),
  });

  useSSE({ url: '/api/approvals/stream', queryKeys: [['approvals']], enabled: true });

  // Auto-open from URL param
  useEffect(() => {
    const targetId = searchParams.get('approval_id');
    if (!targetId || selected) return;
    const match = items.find((a) => a.approval_id === targetId);
    if (match) {
      setSelected(match);
      const next = new URLSearchParams(searchParams);
      next.delete('approval_id');
      next.delete('action');
      setSearchParams(next, { replace: true });
    } else if (tab !== 'all' && items.length > 0) {
      setTab('all');
    }
  }, [searchParams, items, selected, tab, setSearchParams]);

  const decideMutation = useMutation({
    mutationFn: ({ id, status, reason_category, reason_note }: { id: string; status: 'approved' | 'rejected'; reason_category: string; reason_note: string }) =>
      api.decide(id, status, { reason_category, reason_note }),
    onSuccess: (data, vars) => {
      // Always refresh the lists/counts so quorum progress + status reflect the
      // new signature (terminal OR partial).
      queryClient.invalidateQueries({ queryKey: ['approvals'] });
      queryClient.invalidateQueries({ queryKey: ['run'] });

      // Quorum: a partial approve (quorum not yet met) returns
      // {status:"pending", approvals:k, required:N} — the run is NOT resumed.
      // Inform the approver how many more distinct approvers are still needed
      // and keep the sheet open is unnecessary; close it like a normal decision.
      if (vars.status === 'approved' && isPendingDecision(data)) {
        const remaining = Math.max(0, data.required - data.approvals);
        toast.success(
          intl.formatMessage(
            { id: 'approvals.toast.partial' },
            { remaining, k: data.approvals, n: data.required },
          ),
        );
        setSelected(null);
        return;
      }

      toast.success(
        vars.status === 'approved'
          ? intl.formatMessage({ id: 'approvals.toast.approved' })
          : intl.formatMessage({ id: 'approvals.toast.rejected' }),
      );
      setSelected(null);
    },
    onError: (e: Error) => toast.error(intl.formatMessage({ id: 'approvals.toast.failed' }), { description: e.message }),
  });

  const pendingCount = pendingCountData?.length ?? 0;

  return (
    <div className="space-y-6">
      <PageHeader title={intl.formatMessage({ id: 'approvals.title' })} />

      <Tabs value={tab} onValueChange={(v) => setTab(v as ApprovalStatus)}>
        <Toolbar>
          <TabsList>
            <TabsTrigger value="pending">
              {intl.formatMessage({ id: 'approvals.tab.pending' })}
              {pendingCount > 0 && <Badge variant="secondary" className="ml-2">{pendingCount}</Badge>}
            </TabsTrigger>
            <TabsTrigger value="approved">{intl.formatMessage({ id: 'approvals.tab.approved' })}</TabsTrigger>
            <TabsTrigger value="rejected">{intl.formatMessage({ id: 'approvals.tab.rejected' })}</TabsTrigger>
            <TabsTrigger value="all">{intl.formatMessage({ id: 'approvals.tab.all' })}</TabsTrigger>
          </TabsList>
        </Toolbar>

        <TabsContent value={tab} className="mt-4">
          {isLoading ? (
            <div className="space-y-2">
              {Array.from({ length: 3 }).map((_, i) => (
                <Skeleton key={i} className="h-20 w-full rounded-lg" />
              ))}
            </div>
          ) : error ? (
            <ErrorState message={formatApiError(error, intl)} onRetry={() => refetch()} />
          ) : items.length === 0 ? (
            <EmptyState
              icon={<EmptyIllustration variant="search" size={80} />}
              title={intl.formatMessage({ id: `approvals.empty.${tab}` })}
            />
          ) : (
            <motion.div className="grid gap-2" variants={stagger()} initial="hidden" animate="visible">
              {items.map((a) => (
                <ApprovalRowV2 key={a.approval_id} approval={a} onOpen={() => setSelected(a)} />
              ))}
            </motion.div>
          )}
        </TabsContent>
      </Tabs>

      <ApprovalDetailSheet
        approval={selected}
        open={selected !== null}
        onOpenChange={(o) => { if (!o) setSelected(null); }}
        onApprove={(approvalId, category, noteText) => decideMutation.mutate({ id: approvalId, status: 'approved', reason_category: category, reason_note: noteText })}
        onReject={(approvalId, category, noteText) => decideMutation.mutate({ id: approvalId, status: 'rejected', reason_category: category, reason_note: noteText })}
        deciding={decideMutation.isPending}
      />
    </div>
  );
}

// ── Row card V2 ──────────────────────────────────────────────────────────

function ApprovalRowV2({ approval, onOpen }: { approval: Approval; onOpen: () => void }) {
  const intl = useIntl();
  const p = approval.payload ?? {};
  const stepI18nKey = STEP_TITLE_MAP[approval.step_id];
  const wfDisplay = approval.workflow_id ? workflowDisplayNameVi(approval.workflow_id, undefined) : undefined;
  const title = p.title ?? wfDisplay ?? (stepI18nKey ? intl.formatMessage({ id: stepI18nKey }) : humanizeStepId(approval.step_id));
  const risk = p.risk;

  const statusIcon = approval.status === 'approved'
    ? <CheckCircle2 size={14} strokeWidth={1.5} style={{ color: 'var(--status-ok)' }} />
    : approval.status === 'rejected'
      ? <XCircle size={14} strokeWidth={1.5} style={{ color: 'var(--status-err)' }} />
      : <Clock size={14} strokeWidth={1.5} className="text-muted-foreground" />;

  return (
    <motion.div variants={fadeInUp}>
      <Card data-testid="approval-card" className="cursor-pointer hover:border-accent/40 transition-colors shadow-1 border-line-soft" onClick={onOpen}>
        <CardContent className="p-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0 flex-1 space-y-1">
              <div className="flex items-center gap-2">
                {statusIcon}
                <p className="text-[14px] leading-[1.55] font-medium truncate">{title}</p>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-[13px] leading-[1.5] text-muted-foreground">
                {risk && (
                  <StatusBadge
                    status={RISK_STATUS_MAP[risk]}
                    label={intl.formatMessage({ id: `approvals.risk.${risk}` })}
                    size="sm"
                  />
                )}
                {approval.escalated && <EscalatedBadge size="sm" />}
                <QuorumProgress
                  approvals={approval.approvals}
                  requiredApprovers={approval.required_approvers}
                  size="sm"
                />
                {approval.approver_role && (
                  <span>{intl.formatMessage({ id: 'approvals.approverRole' })}: <strong className="text-ink font-medium">{approval.approver_role}</strong></span>
                )}
                <span className="font-mono text-[11px] leading-[1.4] tracking-[0.04em]">
                  {approval.run_id.length > 18 ? approval.run_id.slice(0, 18) + '\u2026' : approval.run_id}
                </span>
                {p.submittedBy && <span>· {p.submittedBy}</span>}
                {approval.created_at && (
                  <span>· <TimestampRelative value={approval.created_at} /></span>
                )}
              </div>
            </div>
            <div className="flex flex-col items-end gap-1 shrink-0">
              {approval.status === 'pending' && (
                <StatusBadge status="warn" label={intl.formatMessage({ id: 'status.pending', defaultMessage: 'Chờ duyệt' })} size="sm" />
              )}
              {p.deadline && (
                <span className="text-[11px] leading-[1.4] tracking-[0.04em] font-medium text-muted-foreground whitespace-nowrap">
                  <AlertTriangle size={10} strokeWidth={1.5} className="inline mr-0.5" />
                  {p.deadline}
                </span>
              )}
            </div>
          </div>
        </CardContent>
      </Card>
    </motion.div>
  );
}
