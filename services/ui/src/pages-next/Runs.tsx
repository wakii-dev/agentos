import { useMemo, useState } from 'react';
import { useIntl } from 'react-intl';
import { Link, useNavigate } from 'react-router-dom';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { Download, Search } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { PageHeader } from '@/components/composite/PageHeader';
import { ErrorState } from '@/components/composite/ErrorState';
import {
  DataTable,
  LiveDot,
  StatusBadge,
  TimestampRelative,
  Toolbar,
  EmptyIllustration,
} from '@/components/foundation';
import type { Column } from '@/components/foundation/DataTable';
import { useSSE } from '@/hooks/useSSE';
import { api } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { cn } from '@/lib/utils';
import { fadeInUp, stagger } from '@/lib/motion';
import { formatDuration } from '@/lib/format';

interface RunRow {
  run_id: string;
  workflow_id?: string;
  workflow_name?: string;
  status: string;
  started_at?: string;
  created_at?: string;
  finished_at?: string;
  duration_ms?: number;
  workflow_created_by?: string;
  initiator?: string;
  user?: string;
  note?: string;
}

type TabKey = 'mine' | 'team' | 'pending' | 'errors';
type DateRange = '7d' | '30d' | 'month';

const STATUS_MAP: Record<string, { badge: 'ok' | 'warn' | 'err' | 'info' | 'neutral'; pulse?: boolean }> = {
  succeeded: { badge: 'ok' },
  completed: { badge: 'ok' },
  running: { badge: 'info', pulse: true },
  pending: { badge: 'warn' },
  awaiting_approval: { badge: 'warn' },
  failed: { badge: 'err' },
  cancelled: { badge: 'neutral' },
};

export default function RunsV2() {
  const intl = useIntl();
  const navigate = useNavigate();
  const me = api.user()?.name ?? '';

  const [tab, setTab] = useState<TabKey>('mine');
  const [workflowFilter, setWorkflowFilter] = useState<string>('__all__');
  const [range, setRange] = useState<DateRange>('7d');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const pageSize = 20;

  // Server-side pagination: the page lives in the react-query key so each page is
  // its own cache entry; keepPreviousData (v5: placeholderData) keeps the prior
  // page visible during the transition (no flash). Free-text/tab/range filtering
  // below stays CLIENT-SIDE scoped to the CURRENT page for v1.
  const { data: runsPage, isLoading, isPlaceholderData, error, refetch } = useQuery({
    queryKey: ['runs', { page, page_size: pageSize }],
    queryFn: () => api.listRuns({ page, page_size: pageSize }),
    placeholderData: keepPreviousData,
  });
  const runs: RunRow[] = useMemo(() => (runsPage?.items ?? []) as RunRow[], [runsPage]);
  const total = runsPage?.total ?? 0;

  // SSE invalidates ['runs'] (prefix-matches every paged key), so the CURRENT
  // page refetches on a live run event — acceptable for v1.
  const { mode: sseMode } = useSSE({ url: '/api/runs/stream', queryKeys: [['runs']], enabled: true });

  const workflows = useMemo(() => {
    const set = new Set<string>();
    runs.forEach((r) => r.workflow_id && set.add(r.workflow_id));
    return Array.from(set).sort();
  }, [runs]);

  const filtered = useMemo(() => {
    const now = Date.now();
    const cutoff =
      range === '7d'
        ? now - 7 * 86_400_000
        : range === '30d'
          ? now - 30 * 86_400_000
          : new Date(new Date().getFullYear(), new Date().getMonth(), 1).getTime();

    return runs.filter((r) => {
      const ts = new Date(r.started_at ?? r.created_at ?? 0).getTime();
      if (ts && ts < cutoff) return false;
      if (tab === 'mine' && me && (r.initiator ?? r.user) !== me) return false;
      if (tab === 'pending' && !['pending', 'awaiting_approval'].includes(r.status)) return false;
      if (tab === 'errors' && r.status !== 'failed') return false;
      if (workflowFilter !== '__all__' && r.workflow_id !== workflowFilter) return false;
      if (query) {
        const q = query.toLowerCase();
        const hay = [r.run_id, r.workflow_id, r.workflow_name, r.initiator, r.user]
          .filter(Boolean)
          .join(' ')
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [runs, tab, workflowFilter, range, query, me]);

  // A client-side filter (tab/workflow/range/search) only narrows the CURRENT
  // server page, while the pager `total` spans ALL rows. Showing the pager then
  // would be misleading ("page 1 of 5" yet search misses rows on other pages), so
  // we suppress the pager AND surface a hint while any filter is active. Pushing
  // these filters server-side (so COUNT+page reflect them) is Phase 2.
  const filterActive =
    tab !== 'team' || workflowFilter !== '__all__' || range !== '7d' || query.trim() !== '';

  const exportCsv = () => {
    const headers = ['run_id', 'workflow_id', 'status', 'started_at', 'finished_at', 'workflow_created_by', 'initiator'];
    const rows = filtered.map((r) =>
      [
        csv(r.run_id),
        csv(r.workflow_id ?? ''),
        csv(r.status),
        csv(r.started_at ?? r.created_at ?? ''),
        csv(r.finished_at ?? ''),
        csv(r.workflow_created_by ?? ''),
        csv(r.initiator ?? r.user ?? ''),
      ].join(','),
    );
    const blob = new Blob(['﻿' + [headers.join(','), ...rows].join('\n')], {
      type: 'text/csv;charset=utf-8',
    });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `runs-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
  };

  const columns: Column<Record<string, unknown>>[] = [
    {
      key: 'workflow_id',
      label: intl.formatMessage({ id: 'runs.col.workflow' }),
      sortable: true,
      render: (row) => {
        const r = row as unknown as RunRow;
        return (
          <div>
            <div className="font-semibold text-[14px]">{r.workflow_name ?? r.workflow_id ?? '—'}</div>
            <div className="text-[11px] text-muted-foreground font-mono">{r.run_id}</div>
          </div>
        );
      },
    },
    {
      key: 'status',
      label: intl.formatMessage({ id: 'run.status' }),
      sortable: true,
      render: (row) => {
        const r = row as unknown as RunRow;
        const meta = STATUS_MAP[r.status] ?? STATUS_MAP.cancelled;
        return (
          <StatusBadge
            status={meta.badge}
            label={intl.formatMessage({ id: `runStatus.${r.status}`, defaultMessage: r.status })}
            pulse={meta.pulse}
          />
        );
      },
    },
    {
      key: 'started_at',
      label: intl.formatMessage({ id: 'runs.started' }),
      sortable: true,
      render: (row) => {
        const r = row as unknown as RunRow;
        const ts = r.started_at ?? r.created_at;
        return ts ? <TimestampRelative value={ts} /> : <span className="text-muted-foreground">{'—'}</span>;
      },
    },
    {
      key: 'duration_ms',
      label: intl.formatMessage({ id: 'runs.col.duration' }),
      sortable: true,
      render: (row) => {
        const r = row as unknown as RunRow;
        return (
          <span className="text-[13px] font-mono text-muted-foreground">
            {formatDuration(r.duration_ms)}
          </span>
        );
      },
    },
    {
      key: 'workflow_created_by',
      label: intl.formatMessage({ id: 'runs.col.creator' }),
      sortable: true,
      render: (row) => {
        const r = row as unknown as RunRow;
        return <span className="text-[13px]">{r.workflow_created_by ?? '—'}</span>;
      },
    },
    {
      key: 'initiator',
      label: intl.formatMessage({ id: 'runs.initiator' }),
      sortable: true,
      render: (row) => {
        const r = row as unknown as RunRow;
        return (
          <span className="text-[13px]">{r.initiator ?? r.user ?? '—'}</span>
        );
      },
    },
  ];

  const emptyState = (
    <div className="flex flex-col items-center justify-center py-16 gap-4">
      <EmptyIllustration variant="search" />
      <p className="text-h3 text-ink">{intl.formatMessage({ id: 'runs.empty.title' })}</p>
      <p className="text-small text-muted-foreground">{intl.formatMessage({ id: 'runs.empty.body' })}</p>
    </div>
  );

  return (
    <motion.div
      className="space-y-6"
      variants={stagger(0.04)}
      initial="hidden"
      animate="visible"
    >
      <motion.div variants={fadeInUp}>
        <PageHeader
          title={intl.formatMessage({ id: 'runs.title' })}
          subtitle={intl.formatMessage({ id: 'runs.subtitle' })}
          action={
            <div className="flex items-center gap-2">
              {sseMode === 'sse' && <LiveDot pulse />}
              <Button asChild>
                <Link to="/workflows">
                  {intl.formatMessage({ id: 'runs.newRun' })}
                </Link>
              </Button>
            </div>
          }
        />
      </motion.div>

      {/* Tabs */}
      <motion.div variants={fadeInUp} className="flex gap-1 border-b border-line-soft overflow-x-auto -mx-1 px-1">
        {(['mine', 'team', 'pending', 'errors'] as TabKey[]).map((k) => {
          const isActive = tab === k;
          return (
            <Button
              key={k}
              variant="ghost"
              size="sm"
              onClick={() => setTab(k)}
              className={cn(
                'rounded-none border-b-2 whitespace-nowrap',
                isActive ? 'border-current' : 'border-transparent text-muted-foreground hover:text-ink-2',
              )}
              style={isActive ? { color: 'var(--brand)', borderBottomColor: 'var(--brand)' } : undefined}
            >
              <span>{intl.formatMessage({ id: `runs.tab.${k}` })}</span>
              {/* No count badge: a per-tab count would be PAGE-SCOPED (current server
                  page only), which is misleading for a tenant whose runs span pages.
                  A cross-page per-tab total needs a Phase-2 aggregate endpoint. */}
            </Button>
          );
        })}
      </motion.div>

      {/* Toolbar */}
      <motion.div variants={fadeInUp}>
        <Toolbar className="px-0 flex-col items-stretch gap-2 sm:flex-row sm:items-center">
          <Select value={workflowFilter} onValueChange={setWorkflowFilter}>
            <SelectTrigger className="w-[200px] h-9 text-sm" aria-label={intl.formatMessage({ id: 'runs.filter.workflow.label' })}>
              <SelectValue placeholder={intl.formatMessage({ id: 'runs.filter.allTemplates' })} />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__all__">{intl.formatMessage({ id: 'runs.filter.allTemplates' })}</SelectItem>
              {workflows.map((w) => (
                <SelectItem key={w} value={w}>{w}</SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={range} onValueChange={(v) => setRange(v as DateRange)}>
            <SelectTrigger className="w-[160px] h-9 text-sm" aria-label={intl.formatMessage({ id: 'runs.filter.range.label' })}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="7d">{intl.formatMessage({ id: 'runs.filter.range7d' })}</SelectItem>
              <SelectItem value="30d">{intl.formatMessage({ id: 'runs.filter.range30d' })}</SelectItem>
              <SelectItem value="month">{intl.formatMessage({ id: 'runs.filter.rangeMonth' })}</SelectItem>
            </SelectContent>
          </Select>

          <div className="relative flex-1 min-w-[180px] max-w-xs">
            <Search strokeWidth={1.5} className="absolute left-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
            <Input
              type="search"
              placeholder={intl.formatMessage({ id: 'runs.searchPlaceholder' })}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="pl-8"
              aria-label={intl.formatMessage({ id: 'runs.filter.search.label' })}
            />
          </div>

          <div className="flex-1" />

          <Button
            size="sm"
            variant="outline"
            onClick={exportCsv}
            disabled={!filtered.length}
          >
            <Download className="mr-1.5 h-3.5 w-3.5" />
            {intl.formatMessage({ id: 'runs.v2.exportCsv' })}
          </Button>
        </Toolbar>
      </motion.div>

      {/* Content */}
      <motion.div variants={fadeInUp}>
        {error ? (
          <ErrorState message={formatApiError(error, intl)} onRetry={refetch} />
        ) : isLoading ? (
          <div className="space-y-2">
            {[1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="h-12 w-full rounded-lg" />)}
          </div>
        ) : (
          <>
            <DataTable
              columns={columns}
              data={filtered as unknown as Record<string, unknown>[]}
              sortable
              stickyHeader
              emptyState={emptyState}
              onRowClick={(row) => navigate(`/runs/${(row as unknown as RunRow).run_id}`)}
              pagination={
                filterActive
                  ? undefined
                  : {
                      page,
                      pageSize,
                      total,
                      onPageChange: setPage,
                      isFetching: isPlaceholderData,
                    }
              }
            />
            {filterActive && total > pageSize && (
              <p className="pt-3 text-[12px] text-muted-foreground">
                {intl.formatMessage({ id: 'pagination.filterScopedHint' })}
              </p>
            )}
          </>
        )}
      </motion.div>
    </motion.div>
  );
}

function csv(v: string): string {
  if (v.includes(',') || v.includes('"') || v.includes('\n')) {
    return `"${v.replace(/"/g, '""')}"`;
  }
  return v;
}
