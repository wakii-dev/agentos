import { useMemo, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { useIntl } from 'react-intl';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { CheckCircle2, AlertCircle, XCircle, Download, FileText } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Badge } from '@/components/ui/badge';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { PageHeader } from '@/components/composite/PageHeader';
import { Breadcrumb } from '@/components/composite/Breadcrumb';
import { ErrorState } from '@/components/composite/ErrorState';
import { EmptyState } from '@/components/composite/EmptyState';
import { EventContextRow } from '@/components/composite/EventContextRow';
import {
  DataTablePager,
  TimestampRelative,
  Toolbar,
  EmptyIllustration,
} from '@/components/foundation';
import { api } from '@/lib/api';
import { cn } from '@/lib/utils';
import { fadeInUp, stagger } from '@/lib/motion';
import { Skeleton } from '@/components/ui/skeleton';

// ── Types ────────────────────────────────────────────────────────────────

interface AuditEvent {
  id: string | number;
  created_at: string;
  event_type: string;
  actor?: string | null;
  agent_kind?: string | null;
  display_name_at_decision?: string | null;
  run_id?: string | null;
  payload?: Record<string, unknown> | null;
}

type EventStatus = 'ok' | 'warn' | 'err';

const EVENT_META: Record<string, { i18nKey: string; status: EventStatus }> = {
  login: { i18nKey: 'audit.v2.event.login', status: 'ok' },
  logout: { i18nKey: 'audit.v2.event.logout', status: 'ok' },
  'rbac.check': { i18nKey: 'audit.v2.event.rbac.check', status: 'ok' },
  'rbac.deny': { i18nKey: 'audit.v2.event.rbac.deny', status: 'err' },
  'run.created': { i18nKey: 'audit.v2.event.run.created', status: 'ok' },
  'run.completed': { i18nKey: 'audit.v2.event.run.completed', status: 'ok' },
  'run.failed': { i18nKey: 'audit.v2.event.run.failed', status: 'err' },
  'run.cancelled': { i18nKey: 'audit.v2.event.run.cancelled', status: 'warn' },
  'step.start': { i18nKey: 'audit.v2.event.step.start', status: 'ok' },
  'step.success': { i18nKey: 'audit.v2.event.step.success', status: 'ok' },
  'step.failure': { i18nKey: 'audit.v2.event.step.failure', status: 'err' },
  'upload.created': { i18nKey: 'audit.v2.event.upload.created', status: 'ok' },
  'upload.previewed': { i18nKey: 'audit.v2.event.upload.previewed', status: 'ok' },
  'detection.found': { i18nKey: 'audit.v2.event.detection.found', status: 'warn' },
  'artifact.generated': { i18nKey: 'audit.v2.event.artifact.generated', status: 'ok' },
  'approval.requested': { i18nKey: 'audit.v2.event.approval.requested', status: 'ok' },
  'approval.decided': { i18nKey: 'audit.v2.event.approval.decided', status: 'ok' },
  'session.captured': { i18nKey: 'audit.v2.event.session.captured', status: 'ok' },
  'session.expired': { i18nKey: 'audit.v2.event.session.expired', status: 'warn' },
};

const KNOWN_EVENT_TYPES = Object.keys(EVENT_META);

function EventIcon({ status }: { status: EventStatus }) {
  switch (status) {
    case 'ok':
      return <CheckCircle2 size={14} strokeWidth={1.5} className="text-status-ok shrink-0" />;
    case 'warn':
      return <AlertCircle size={14} strokeWidth={1.5} className="text-status-warn shrink-0" />;
    case 'err':
      return <XCircle size={14} strokeWidth={1.5} className="text-status-err shrink-0" />;
  }
}

// ── Page ─────────────────────────────────────────────────────────────────

export default function AuditTimelineV2() {
  const intl = useIntl();
  const { id: runIdParam } = useParams<{ id: string }>();
  const [searchParams] = useSearchParams();
  const runId = runIdParam ?? searchParams.get('run_id') ?? undefined;

  const [page, setPage] = useState(1);
  const pageSize = 50;
  const [eventTypeFilter, setEventTypeFilter] = useState<string>('__all__');
  const [actorFilter, setActorFilter] = useState<string>('__all__');
  const [search, setSearch] = useState('');
  const [dateFrom, setDateFrom] = useState<string>('');
  const [dateTo, setDateTo] = useState<string>('');

  // Real server-side paging (replaces the old bump-`limit`-and-full-refetch hack):
  // page in the react-query key + keepPreviousData for a smooth transition. Both
  // the global and run-scoped (`runId`) views go through the paginated listAudit
  // (run_id is a server-supported structural filter). The event-type / actor /
  // free-text / date filters below stay CLIENT-SIDE scoped to the CURRENT page.
  const { data: page_data, isLoading, isPlaceholderData, error, refetch } = useQuery({
    queryKey: ['audit', { runId, page, page_size: pageSize }],
    queryFn: () => api.listAudit({ runId, page, page_size: pageSize }),
    placeholderData: keepPreviousData,
  });
  const events: AuditEvent[] = useMemo(() => (page_data?.items ?? []) as AuditEvent[], [page_data]);
  const total = page_data?.total ?? 0;

  const actorsAvailable = useMemo(() => {
    const set = new Set<string>();
    for (const e of events) if (e.actor) set.add(e.actor);
    return Array.from(set).sort();
  }, [events]);

  const filtered = useMemo(() => {
    const fromMs = dateFrom ? new Date(dateFrom + 'T00:00:00').getTime() : null;
    const toMs = dateTo ? new Date(dateTo + 'T23:59:59').getTime() : null;
    return events.filter((e) => {
      if (eventTypeFilter !== '__all__' && e.event_type !== eventTypeFilter) return false;
      if (actorFilter !== '__all__' && e.actor !== actorFilter) return false;
      if (fromMs != null || toMs != null) {
        const ts = new Date(e.created_at).getTime();
        if (!Number.isNaN(ts)) {
          if (fromMs != null && ts < fromMs) return false;
          if (toMs != null && ts > toMs) return false;
        }
      }
      if (search) {
        const q = search.toLowerCase();
        const hay = [e.event_type, e.actor ?? '', e.run_id ?? '', JSON.stringify(e.payload ?? {})]
          .join(' ')
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [events, eventTypeFilter, actorFilter, search, dateFrom, dateTo]);

  // The event-type / actor / free-text / date filters are CLIENT-SIDE and only
  // narrow the CURRENT server page, while the pager `total` spans ALL events. So
  // we suppress the pager AND surface a hint while any of them is active (paging
  // would otherwise look like search "misses" matching events on other pages).
  // `runId` is NOT counted here — it is a server-side filter baked into the query
  // (COUNT+page both reflect it). Pushing the rest server-side is Phase 2.
  const filterActive =
    eventTypeFilter !== '__all__' ||
    actorFilter !== '__all__' ||
    search.trim() !== '' ||
    dateFrom !== '' ||
    dateTo !== '';

  const exportCsv = () => {
    const headers = ['id', 'created_at', 'event_type', 'actor', 'run_id', 'agent_kind', 'display_name'];
    const rows = filtered.map((e) =>
      [
        csvCell(String(e.id)),
        csvCell(e.created_at),
        csvCell(e.event_type),
        csvCell(e.actor ?? ''),
        csvCell(e.run_id ?? ''),
        csvCell(e.agent_kind ?? ''),
        csvCell(e.display_name_at_decision ?? ''),
      ].join(','),
    );
    const csv = '\uFEFF' + [headers.join(','), ...rows].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `audit-${runId ?? 'all'}-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <motion.div
      className="space-y-6 max-w-5xl"
      variants={stagger(0.04)}
      initial="hidden"
      animate="visible"
    >
      <motion.div variants={fadeInUp}>
        <Breadcrumb
          items={
            runId
              ? [
                  { label: intl.formatMessage({ id: 'common.breadcrumb.dashboard' }), to: '/dashboard' },
                  { label: intl.formatMessage({ id: 'common.breadcrumb.runs' }), to: '/runs' },
                  { label: `Run ${runId}`, to: `/runs/${runId}` },
                  { label: intl.formatMessage({ id: 'common.breadcrumb.audit' }) },
                ]
              : [
                  { label: intl.formatMessage({ id: 'common.breadcrumb.dashboard' }), to: '/dashboard' },
                  { label: intl.formatMessage({ id: 'common.breadcrumb.audit' }) },
                ]
          }
        />
      </motion.div>

      {runId && (
        <motion.div variants={fadeInUp} className="text-sm">
          <Link to={`/runs/${runId}`} className="text-muted-foreground hover:text-ink">
            {intl.formatMessage({ id: 'audit.backToRun' })}
          </Link>
        </motion.div>
      )}

      <motion.div variants={fadeInUp}>
        <PageHeader
          title={intl.formatMessage({ id: 'audit.title' })}
          subtitle={intl.formatMessage({ id: 'audit.subtitle' })}
        />
      </motion.div>

      {runId && (
        <motion.p variants={fadeInUp} className="text-xs text-muted-foreground font-mono">
          {intl.formatMessage({ id: 'audit.runFilter' }, { runId })}
        </motion.p>
      )}

      {/* Filter toolbar */}
      <motion.div variants={fadeInUp}>
        <Toolbar className="flex-col items-stretch gap-2 sm:flex-row sm:items-center">
          <label className="flex items-center gap-1 text-xs text-muted-foreground">
            {intl.formatMessage({ id: 'audit.filter.from' })}
            <Input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="h-9 w-auto"
              aria-label={intl.formatMessage({ id: 'audit.filter.from' })}
            />
          </label>
          <label className="flex items-center gap-1 text-xs text-muted-foreground">
            {intl.formatMessage({ id: 'audit.filter.to' })}
            <Input
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="h-9 w-auto"
              aria-label={intl.formatMessage({ id: 'audit.filter.to' })}
            />
          </label>

          <Input
            placeholder={intl.formatMessage({ id: 'audit.filter.search' })}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="max-w-xs h-9"
          />

          <Select value={eventTypeFilter} onValueChange={setEventTypeFilter}>
            <SelectTrigger className="w-[200px] h-9 text-sm" aria-label={intl.formatMessage({ id: 'audit.filter.eventType.label' })}>
              <SelectValue placeholder={intl.formatMessage({ id: 'audit.filter.allTypes' })} />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__all__">{intl.formatMessage({ id: 'audit.filter.allTypes' })}</SelectItem>
              {KNOWN_EVENT_TYPES.map((t) => (
                <SelectItem key={t} value={t}>
                  {intl.formatMessage({ id: EVENT_META[t]!.i18nKey })}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={actorFilter} onValueChange={setActorFilter}>
            <SelectTrigger className="w-[180px] h-9 text-sm" aria-label={intl.formatMessage({ id: 'audit.filter.actor.label' })}>
              <SelectValue placeholder={intl.formatMessage({ id: 'audit.filter.allActors' })} />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__all__">{intl.formatMessage({ id: 'audit.filter.allActors' })}</SelectItem>
              {actorsAvailable.map((a) => (
                <SelectItem key={a} value={a}>{a}</SelectItem>
              ))}
            </SelectContent>
          </Select>

          <div className="ml-auto flex flex-wrap gap-2 sm:ml-auto">
            <Button size="sm" variant="ghost" onClick={exportCsv} disabled={!filtered.length}>
              <Download className="mr-1 h-3.5 w-3.5" />
              {intl.formatMessage({ id: 'audit.v2.export.csv' })}
            </Button>
            <Button size="sm" variant="ghost" disabled title={intl.formatMessage({ id: 'audit.export.pdf.pending' })}>
              <FileText className="mr-1 h-3.5 w-3.5" />
              {intl.formatMessage({ id: 'audit.v2.export.pdf' })}
            </Button>
          </div>
        </Toolbar>
      </motion.div>

      {/* Timeline */}
      <motion.div variants={fadeInUp}>
        {isLoading && (
          <div className="space-y-3">
            {[1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-16 w-full" />
            ))}
          </div>
        )}
        {error && (
          <ErrorState message={String((error as Error)?.message || error)} onRetry={() => refetch()} />
        )}
        {!isLoading && !error && filtered.length === 0 && (
          <EmptyState
            icon={<EmptyIllustration variant="list" />}
            title={intl.formatMessage({ id: 'audit.empty' })}
          />
        )}

        {filtered.length > 0 && (
          <ol className="relative space-y-6 ml-3 pl-6 border-l-2 border-line-soft">
            {filtered.map((e) => (
              <TimelineItem key={e.id} event={e} intl={intl} />
            ))}
          </ol>
        )}

        {!isLoading && !error && total > pageSize && !filterActive && (
          <DataTablePager
            page={page}
            pageSize={pageSize}
            total={total}
            onPageChange={setPage}
            isFetching={isPlaceholderData}
          />
        )}
        {!isLoading && !error && total > pageSize && filterActive && (
          <p className="pt-3 text-[12px] text-muted-foreground">
            {intl.formatMessage({ id: 'pagination.filterScopedHint' })}
          </p>
        )}
      </motion.div>
    </motion.div>
  );
}

// ── Timeline item ────────────────────────────────────────────────────────

function TimelineItem({ event, intl }: { event: AuditEvent; intl: ReturnType<typeof useIntl> }) {
  const meta = EVENT_META[event.event_type] ?? { i18nKey: 'audit.v2.event.unknown', status: 'ok' as EventStatus };
  const title = `${intl.formatMessage({ id: meta.i18nKey })}${
    meta.i18nKey === 'audit.v2.event.unknown' ? `: ${event.event_type}` : ''
  }`;
  const dotColor =
    meta.status === 'ok' ? 'bg-status-ok' : meta.status === 'warn' ? 'bg-status-warn' : 'bg-status-err';

  return (
    <li className="relative">
      <span
        className={cn(
          'absolute -left-[31px] top-1.5 h-3 w-3 rounded-full border-2 border-paper ring-1 ring-line-soft',
          dotColor,
        )}
      />
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <TimestampRelative value={event.created_at} formatMode="both" className="text-[13px]" />
          {event.agent_kind && (
            <Badge variant="outline" className="text-[11px] px-1.5 py-0">
              {event.agent_kind}
            </Badge>
          )}
        </div>
        <div className="flex items-center gap-1.5 text-sm font-medium text-ink">
          <EventIcon status={meta.status} />
          <span>{title}</span>
        </div>
        <EventDescription event={event} intl={intl} />
      </div>
    </li>
  );
}

function EventDescription({ event, intl }: { event: AuditEvent; intl: ReturnType<typeof useIntl> }) {
  const parts: string[] = [];
  if (event.actor) {
    parts.push(event.actor);
  } else {
    parts.push(intl.formatMessage({ id: 'audit.actor.system' }));
  }
  if (event.display_name_at_decision) parts.push(event.display_name_at_decision);
  if (event.run_id) parts.push(`Run ${event.run_id.slice(0, 16)}\u2026`);

  const payloadStr = event.payload
    ? Object.entries(event.payload)
        .filter(([k]) => !['__type', 'request_id', 'client_ip', 'user_agent'].includes(k))
        .slice(0, 4)
        .map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : String(v)}`)
        .join(' \u00B7 ')
    : '';

  return (
    <div className="text-xs text-muted-foreground space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        <span>{parts.join(' \u00B7 ')}</span>
        <EventContextRow payload={event.payload} />
      </div>
      {payloadStr && <div className="font-mono truncate">{payloadStr}</div>}
    </div>
  );
}

// ── Helpers ──────────────────────────────────────────────────────────────

function csvCell(v: string): string {
  if (v.includes(',') || v.includes('"') || v.includes('\n')) {
    return `"${v.replace(/"/g, '""')}"`;
  }
  return v;
}
