import { useMemo } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useIntl } from 'react-intl';
import { useQuery } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { Inbox, Zap, TrendingUp, Play, ListChecks, History, Workflow, ChevronRight } from 'lucide-react';
import { HeroGradient, MetricCard, DataTable, StatusBadge, TimestampRelative } from '@/components/foundation';
import type { Column } from '@/components/foundation/DataTable';
import { PageHeader } from '@/components/composite/PageHeader';
import { ErrorState } from '@/components/composite/ErrorState';
import { EmptyState } from '@/components/composite/EmptyState';
import { SectionHeading } from '@/components/composite/SectionHeading';
import { Skeleton } from '@/components/ui/skeleton';
import { api } from '@/lib/api';
import { STATUS_META } from '@/lib/runStatus';
import { formatDuration } from '@/lib/format';
import { workflowDisplayNameVi } from '@/lib/workflowLabels';
import { fadeInUp, stagger } from '@/lib/motion';
import { cn } from '@/lib/utils';

interface ApprovalItem {
  approval_id: string;
  run_id: string;
  step_id: string;
  approver_role?: string;
  created_at?: string;
  payload?: {
    title?: string;
    risk?: 'low' | 'med' | 'high';
    submittedBy?: string;
    deadline?: string;
  };
}

interface RunItem {
  run_id: string;
  workflow_id?: string;
  workflow_name?: string;
  status: string;
  started_at?: string;
  created_at?: string;
  duration_ms?: number;
  workflow_created_by?: string;
  initiator?: string;
  user?: string;
}

function statusToSemantic(status: string): 'ok' | 'warn' | 'err' | 'info' | 'neutral' {
  switch (status) {
    case 'succeeded':
    case 'completed':
      return 'ok';
    case 'running':
      return 'info';
    case 'pending':
    case 'awaiting_approval':
      return 'warn';
    case 'failed':
      return 'err';
    default:
      return 'neutral';
  }
}

export default function DashboardV2() {
  const intl = useIntl();
  const navigate = useNavigate();

  const { data: pending = [], isLoading: pendingLoading, error: pendingError, refetch: refetchPending } = useQuery<ApprovalItem[]>({
    queryKey: ['approvals', 'pending'],
    queryFn: () => api.listApprovals('pending'),
    refetchInterval: 30_000,
  });

  // Dashboard KPIs (7-day total/succeeded/sparkline) are DERIVED from the runs
  // list. /runs is now server-paginated, so we MUST fetch with an explicit
  // sufficient page_size — otherwise the KPIs would silently reflect only page 1
  // (the default 20). page_size=200 is the server max; the KPI window is the last
  // 7 days, comfortably within the newest 200 runs. (If a tenant ever exceeds 200
  // runs/7d, a dedicated aggregate endpoint would be the Phase-2 fix.)
  const { data: runsPage, isLoading: runsLoading, error: runsError, refetch: refetchRuns } = useQuery({
    queryKey: ['runs', 'recent'],
    queryFn: () => api.listRuns({ page: 1, page_size: 200 }),
    refetchInterval: 30_000,
  });
  const runs: RunItem[] = useMemo(() => (runsPage?.items ?? []) as RunItem[], [runsPage]);

  // BUG-1b discoverability: surface in-progress + recent runs on the dashboard so a run
  // left going (overnight) is never lost — the user launches from Công việc/Templates but
  // runs otherwise only live under "Lịch sử". Running first, then most-recent, capped.
  const _isActiveStatus = (s: string) => ['running', 'pending', 'queued', 'in_progress'].includes(s);
  const runningRuns = useMemo(() => {
    return runs
      .filter((r) => _isActiveStatus(r.status))
      .sort((a, b) => new Date(b.started_at ?? b.created_at ?? 0).getTime()
                    - new Date(a.started_at ?? a.created_at ?? 0).getTime())
      .slice(0, 8);
  }, [runs]);
  const runningCount = runningRuns.length;

  const { kpis, sparklineData, autoRateSpark, approvalsSpark } = useMemo(() => {
    const sevenDaysAgo = Date.now() - 7 * 24 * 60 * 60 * 1000;
    const recent = runs.filter((r) => {
      const ts = new Date(r.started_at ?? r.created_at ?? 0).getTime();
      return ts >= sevenDaysAgo;
    });
    const total = recent.length;
    const succeeded = recent.filter((r) => r.status === 'succeeded' || r.status === 'completed').length;
    const totalApprovals = pending.length;
    const autoRate = total ? Math.round((succeeded / total) * 100) : 0;

    // Per-day sparklines (last 7 days) — one for EACH KPI card so the row stays
    // visually consistent (Runs / Approvals / Auto-rate all carry a trend chart).
    const perDay = (pick: (dayStart: number, dayEnd: number) => number) =>
      Array.from({ length: 7 }, (_, i) => {
        const dayStart = sevenDaysAgo + i * 24 * 60 * 60 * 1000;
        return pick(dayStart, dayStart + 24 * 60 * 60 * 1000);
      });
    const tsOf = (r: RunItem) => new Date(r.started_at ?? r.created_at ?? 0).getTime();
    const dayBuckets = perDay((s, e) => recent.filter((r) => { const t = tsOf(r); return t >= s && t < e; }).length);
    // Auto-rate trend = succeeded runs/day (the throughput that drives the % KPI).
    const autoRateSpark = perDay((s, e) => recent.filter((r) =>
      (r.status === 'succeeded' || r.status === 'completed') && tsOf(r) >= s && tsOf(r) < e).length);
    // Approvals trend = pending-approval items created/day (from the pending list).
    const approvalsSpark = perDay((s, e) => pending.filter((a: { created_at?: string }) => {
      const t = new Date(a.created_at ?? 0).getTime();
      return t >= s && t < e;
    }).length);

    return {
      kpis: { total, totalApprovals, autoRate },
      sparklineData: dayBuckets,
      autoRateSpark,
      approvalsSpark,
    };
  }, [runs, pending]);

  const recentRuns = useMemo(() => runs.slice(0, 8), [runs]);

  const columns: Column<Record<string, unknown>>[] = useMemo(() => [
    {
      key: 'workflow_name',
      label: intl.formatMessage({ id: 'dashboard.recent.col.workflow' }),
      sortable: true,
      render: (row) => {
        const r = row as unknown as RunItem;
        return (
          <div>
            <div className="font-semibold text-[14px]">{workflowDisplayNameVi(r.workflow_id, r.workflow_name)}</div>
            <div className="text-[11px] font-mono text-muted-foreground">{r.run_id}</div>
          </div>
        );
      },
    },
    {
      key: 'status',
      label: intl.formatMessage({ id: 'dashboard.recent.col.status' }),
      sortable: true,
      render: (row) => {
        const r = row as unknown as RunItem;
        const meta = STATUS_META[r.status] ?? STATUS_META.cancelled;
        return (
          <StatusBadge
            status={statusToSemantic(r.status)}
            label={intl.formatMessage({ id: meta.labelKey })}
            pulse={r.status === 'running'}
          />
        );
      },
    },
    {
      key: 'duration_ms',
      label: intl.formatMessage({ id: 'dashboard.recent.col.duration' }),
      render: (row) => {
        const r = row as unknown as RunItem;
        return <span className="text-[13px] font-mono text-muted-foreground">{formatDuration(r.duration_ms)}</span>;
      },
    },
    {
      key: 'started_at',
      label: intl.formatMessage({ id: 'dashboard.recent.col.started' }),
      sortable: true,
      render: (row) => {
        const r = row as unknown as RunItem;
        return r.started_at || r.created_at ? <TimestampRelative value={r.started_at ?? r.created_at!} /> : <span>—</span>;
      },
    },
    {
      key: 'workflow_created_by',
      label: intl.formatMessage({ id: 'dashboard.recent.col.creator' }),
      render: (row) => {
        const r = row as unknown as RunItem;
        return <span className="text-[13px]">{r.workflow_created_by ?? '—'}</span>;
      },
    },
    {
      key: 'initiator',
      label: intl.formatMessage({ id: 'dashboard.recent.col.initiator' }),
      render: (row) => {
        const r = row as unknown as RunItem;
        return <span className="text-[13px] text-muted-foreground">{r.initiator ?? r.user ?? '—'}</span>;
      },
    },
  ], [intl]);

  if (pendingError || runsError) {
    return <ErrorState message={(pendingError as Error)?.message ?? (runsError as Error)?.message} onRetry={() => { refetchPending(); refetchRuns(); }} />;
  }

  return (
    <motion.div className="space-y-6" variants={fadeInUp} initial="hidden" animate="visible">
      <PageHeader
        title={intl.formatMessage({ id: 'dashboard.title' })}
        subtitle={intl.formatMessage({ id: 'dashboard.subtitle' })}
      />

      {/* KPI Section */}
      <HeroGradient variant="subtle" className="rounded-lg p-5">
        <motion.div className="grid gap-4 md:grid-cols-3" variants={stagger(0.04)} initial="hidden" animate="visible">
          <motion.div variants={fadeInUp}>
            <MetricCard
              label={intl.formatMessage({ id: 'dashboard.weekly.runs' })}
              value={kpis.total}
              sparkline={sparklineData}
              icon={TrendingUp}
            />
          </motion.div>
          <motion.div variants={fadeInUp}>
            <MetricCard
              label={intl.formatMessage({ id: 'dashboard.weekly.approvals' })}
              value={kpis.totalApprovals}
              sparkline={approvalsSpark}
              icon={Inbox}
            />
          </motion.div>
          <motion.div variants={fadeInUp}>
            <MetricCard
              label={intl.formatMessage({ id: 'dashboard.weekly.autoRate' })}
              value={`${kpis.autoRate}%`}
              sparkline={autoRateSpark}
              icon={Zap}
            />
          </motion.div>
        </motion.div>
      </HeroGradient>

      {/* In-progress runs — surface a task left going (e.g. overnight) so it is never
          lost. Only shown when something is actually running; recent/finished runs stay
          in the runs table below (no duplication). */}
      {runningCount > 0 && (
        <div className="rounded-lg border border-line-soft bg-paper p-5" style={{ boxShadow: 'var(--depth-1)' }}>
          <div className="flex items-center justify-between mb-3">
            <SectionHeading icon={ListChecks}>
              {intl.formatMessage({ id: 'dashboard.runs.title' })}
              <span className="ml-2 inline-flex items-center rounded-full bg-status-warn-bg text-status-warn px-2 py-0.5 text-[11px] font-medium">
                {intl.formatMessage({ id: 'dashboard.runs.runningCount' }, { n: runningCount })}
              </span>
            </SectionHeading>
            <Link to="/runs" className="text-[13px] text-accent hover:underline">
              {intl.formatMessage({ id: 'dashboard.inbox.viewAll' })}
            </Link>
          </div>
          <ul className="space-y-2">
            {runningRuns.map((r) => (
              <li key={r.run_id}>
                <Link
                  to={`/runs/${r.run_id}`}
                  data-testid={`dashboard-running-${r.run_id}`}
                  className="flex items-center justify-between gap-3 rounded-lg border border-line-soft p-3 hover:border-line transition-colors"
                >
                  <span className="text-sm truncate min-w-0">{r.workflow_name || r.workflow_id || r.run_id}</span>
                  <span className="flex items-center gap-2 shrink-0">
                    <StatusBadge status={statusToSemantic(r.status)} label={r.status} pulse size="sm" />
                    <span className="text-xs text-muted-foreground">
                      <TimestampRelative value={r.started_at ?? r.created_at ?? ''} />
                    </span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Inbox + Quick Actions */}
      <div className="grid gap-4 md:grid-cols-2">
        {/* Inbox */}
        <div className="rounded-lg border border-line-soft bg-paper p-5" style={{ boxShadow: 'var(--depth-1)' }}>
          <div className="flex items-center justify-between mb-3">
            <SectionHeading icon={Inbox}>
              {intl.formatMessage({ id: 'dashboard.v2.inbox.title' })}
            </SectionHeading>
            <Link to="/approvals" className="text-[13px] text-accent hover:underline">
              {intl.formatMessage({ id: 'dashboard.inbox.viewAll' })}
            </Link>
          </div>
          {pendingLoading ? (
            <div className="space-y-2">
              {[1, 2, 3].map((i) => <Skeleton key={i} className="h-14 w-full rounded-lg" />)}
            </div>
          ) : pending.length === 0 ? (
            <EmptyState title={intl.formatMessage({ id: 'dashboard.v2.inbox.empty' })} />
          ) : (
            <ul className="space-y-2">
              {pending.slice(0, 3).map((a) => (
                <InboxRow key={a.approval_id} approval={a} intl={intl} />
              ))}
            </ul>
          )}
        </div>

        {/* Quick Actions */}
        <div className="rounded-lg border border-line-soft bg-paper p-5" style={{ boxShadow: 'var(--depth-1)' }}>
          <SectionHeading icon={Zap}>
            {intl.formatMessage({ id: 'dashboard.v2.quick.title' })}
          </SectionHeading>
          <div className="space-y-2 mt-3">
            <QuickAction to="/workflows" labelId="dashboard.v2.quick.runTemplate" icon={Play} primary />
            <QuickAction to="/runs" labelId="dashboard.v2.quick.viewRuns" icon={ListChecks} />
            <QuickAction to="/audit" labelId="dashboard.v2.quick.searchAudit" icon={History} />
            <QuickAction to="/teams/new" labelId="dashboard.v2.quick.designNew" icon={Workflow} ghost />
          </div>
        </div>
      </div>

      {/* Recent Runs Table */}
      <div className="rounded-lg border border-line-soft bg-paper p-5 overflow-x-auto" style={{ boxShadow: 'var(--depth-1)' }}>
        <div className="flex items-center justify-between mb-3">
          <SectionHeading icon={History}>
            {intl.formatMessage({ id: 'dashboard.recent.title' })}
          </SectionHeading>
          <Link to="/runs" className="text-[13px] text-accent hover:underline">
            {intl.formatMessage({ id: 'dashboard.recent.viewAll' })}
          </Link>
        </div>
        {runsLoading ? (
          <div className="space-y-2">
            {[1, 2, 3].map((i) => <Skeleton key={i} className="h-10 w-full rounded-lg" />)}
          </div>
        ) : (
          <DataTable
            columns={columns}
            data={recentRuns as unknown as Record<string, unknown>[]}
            sortable
            stickyHeader
            emptyState={<EmptyState title={intl.formatMessage({ id: 'dashboard.recent.empty' })} />}
            className="rounded-md border border-line-soft min-w-0"
            onRowClick={(row) => navigate(`/runs/${(row as unknown as RunItem).run_id}`)}
          />
        )}
      </div>
    </motion.div>
  );
}

function InboxRow({ approval, intl }: { approval: ApprovalItem; intl: ReturnType<typeof useIntl> }) {
  const p = approval.payload ?? {};
  const title =
    p.title ??
    workflowDisplayNameVi(
      (approval as unknown as { workflow_id?: string }).workflow_id,
      approval.step_id.replace(/_/g, ' '),
    );
  const risk = p.risk;

  return (
    <li>
      <Link
        to="/approvals"
        className="block rounded-lg border border-line-soft bg-paper p-3 hover:border-accent"
        style={{ transition: 'var(--t-fast)' }}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="font-semibold text-[14px] leading-tight">{title}</div>
            <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground">
              {risk && (
                <StatusBadge
                  status={risk === 'high' ? 'err' : risk === 'med' ? 'warn' : 'ok'}
                  label={intl.formatMessage({ id: `approvals.risk.${risk}` })}
                  size="sm"
                />
              )}
              {p.submittedBy && <span>{p.submittedBy}</span>}
              {approval.approver_role && <span>{approval.approver_role}</span>}
            </div>
          </div>
          <ChevronRight size={14} className="text-muted-foreground shrink-0 mt-1" />
        </div>
      </Link>
    </li>
  );
}

function QuickAction({
  to,
  labelId,
  icon: Icon,
  primary,
  ghost,
}: {
  to: string;
  labelId: string;
  icon: typeof Play;
  primary?: boolean;
  ghost?: boolean;
}) {
  const intl = useIntl();
  return (
    <Link
      to={to}
      className={cn(
        'flex items-center gap-2 w-full px-4 py-2.5 rounded-md text-[14px] font-medium',
        primary && 'text-white hover:brightness-110',
        !primary && !ghost && 'bg-paper border border-line text-ink hover:bg-bg',
        ghost && 'bg-transparent text-ink hover:bg-bg',
      )}
      style={{
        ...(primary ? { background: 'var(--brand)', color: 'var(--brand-ink)' } : {}),
        transition: 'var(--t-fast)',
      }}
    >
      <Icon size={16} strokeWidth={1.5} />
      {intl.formatMessage({ id: labelId })}
    </Link>
  );
}
