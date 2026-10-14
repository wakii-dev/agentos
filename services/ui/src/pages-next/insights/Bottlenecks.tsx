import { useMemo, useState } from 'react';
import { useIntl } from 'react-intl';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertTriangle, Target, X } from 'lucide-react';

import { MetricCard, DataTable } from '@/components/foundation';
import type { Column } from '@/components/foundation/DataTable';
import { PageHeader } from '@/components/composite/PageHeader';
import { ErrorState } from '@/components/composite/ErrorState';
import { EmptyState } from '@/components/composite/EmptyState';
import { Skeleton } from '@/components/ui/skeleton';
import { api } from '@/lib/api';
import { WINDOW_DAYS } from '@/lib/insightsConstants';
import type { Bottleneck } from '@/types/insights';

function ms(v: number | null | undefined): string {
  if (v == null) return '—';
  if (v >= 3600_000) return `${(v / 3600_000).toFixed(1)}h`;
  if (v >= 60_000) return `${(v / 60_000).toFixed(1)}m`;
  return `${(v / 1000).toFixed(1)}s`;
}
function pct(v: number | null | undefined): string {
  return v == null ? '—' : `${(v * 100).toFixed(1)}%`;
}

const KIND_LABEL: Record<string, string> = {
  gate: 'Gate', agent: 'Agent', step: 'Step', handoff: 'Handoff',
};

export default function Bottlenecks() {
  const intl = useIntl();
  const t = (id: string, dv: string) => intl.formatMessage({ id, defaultMessage: dv });

  const [days, setDays] = useState<number>(30);
  const [domain, setDomain] = useState<string>('');
  const [selected, setSelected] = useState<Bottleneck | null>(null);

  const q = useQuery({
    queryKey: ['diagnosis-bottlenecks', days, domain],
    queryFn: () => api.diagnosisBottlenecks({ window_days: days, domain: domain || undefined }),
  });

  const bottlenecks = useMemo(() => q.data?.bottlenecks ?? [], [q.data]);
  const topGate = useMemo(
    () => bottlenecks.find((b) => b.kind === 'gate' && b.signals.p95_wait_ms != null),
    [bottlenecks],
  );
  const topAgents = useMemo(
    () => bottlenecks.filter((b) => b.signals.escalation_density != null).slice(0, 6),
    [bottlenecks],
  );

  if (q.isError) {
    return <div className="p-6"><ErrorState onRetry={() => q.refetch()} /></div>;
  }

  const columns: Column<Bottleneck>[] = [
    {
      key: 'rank', label: t('diag.col.rank', '#'), sortable: true,
      render: (r) => <span className="font-mono text-[12px]">{r.rank}</span>,
    },
    {
      key: 'label', label: t('diag.col.bottleneck', 'Bottleneck'), sortable: true,
      render: (r) => (
        <div className="flex items-center gap-2">
          <span className="rounded px-1.5 py-0.5 text-[10px] bg-accent/10 text-accent">
            {t(`diag.kind.${r.kind}`, KIND_LABEL[r.kind] ?? r.kind)}
          </span>
          <span className="text-[13px]">{r.label}</span>
          {r.low_confidence && (
            <span
              className="rounded px-1.5 py-0.5 text-[10px] bg-status-warn/10 text-status-warn"
              title={t('diag.lowConfidence.hint', 'Thin sample — interpret with care')}
            >
              {t('diag.lowConfidence', 'low confidence')}
            </span>
          )}
        </div>
      ),
    },
    {
      key: 'composite', label: t('diag.col.score', 'Score'), sortable: true,
      render: (r) => <span className="font-mono text-[12px]">{r.composite.toFixed(3)}</span>,
    },
    {
      key: 'p95', label: t('diag.col.p95Wait', 'p95 wait'), sortable: false,
      render: (r) => ms(r.signals.p95_wait_ms),
    },
    {
      key: 'esc', label: t('diag.col.escalation', 'Escalation'), sortable: false,
      render: (r) => pct(r.signals.escalation_density),
    },
    {
      key: 'retry', label: t('diag.col.retry', 'Retry'), sortable: false,
      render: (r) => pct(r.signals.retry_rate),
    },
    {
      key: 'blast', label: t('diag.col.blast', 'Blast'), sortable: false,
      render: (r) => (r.signals.blocked_blast_radius ?? '—'),
    },
    {
      key: 'sample_n', label: t('diag.col.sample', 'n'), sortable: true,
      render: (r) => <span className="text-muted-foreground text-[12px]">{r.sample_n}</span>,
    },
  ];

  const waitData = topGate
    ? [{
        name: topGate.label,
        p50: topGate.signals.p50_wait_ms ?? 0,
        p95: topGate.signals.p95_wait_ms ?? 0,
        max: topGate.signals.max_wait_ms ?? 0,
      }]
    : [];

  const escData = topAgents.map((b) => ({
    name: b.label,
    density: (b.signals.escalation_density ?? 0) * 100,
  }));

  return (
    <div className="p-6 flex flex-col gap-6">
      <PageHeader
        title={t('diag.title', 'Bottleneck diagnosis')}
        subtitle={t('diag.subtitle', 'Where wait-time, escalations, retries and blocked blast-radius concentrate')}
        action={
          <div className="flex items-center gap-2">
            <input
              value={domain}
              onChange={(e) => setDomain(e.target.value)}
              placeholder={t('diag.domain.placeholder', 'domain (e.g. finance)')}
              className="px-2 py-1.5 rounded-md border border-line-soft bg-paper text-[13px] w-40"
              aria-label={t('diag.domain', 'Domain')}
            />
            {WINDOW_DAYS.map((d) => (
              <button
                key={d}
                onClick={() => setDays(d)}
                className={`px-3 py-1.5 rounded-md text-[13px] border ${
                  days === d ? 'bg-accent/10 border-accent text-accent' : 'border-line-soft text-muted-foreground'
                }`}
              >
                {`${d}d`}
              </button>
            ))}
          </div>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        {q.isLoading || !q.data ? (
          Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-28 rounded-lg" />)
        ) : (
          <>
            <MetricCard icon={AlertTriangle} label={t('diag.kpi.count', 'Bottlenecks found')} value={String(bottlenecks.length)} />
            <MetricCard icon={Target} label={t('diag.kpi.runs', 'Runs in window')} value={String(q.data.run_count)} />
            <MetricCard
              icon={AlertTriangle}
              label={t('diag.kpi.top', 'Top constraint')}
              value={bottlenecks[0]?.label ?? t('diag.none', 'None')}
            />
          </>
        )}
      </div>

      {/* Wait-time distribution for the top gate (ComposedChart) */}
      <section className="rounded-lg border border-line-soft bg-paper p-4">
        <h2 className="text-[15px] font-semibold mb-3">{t('diag.waitDist.title', 'Wait-time of the top gate')}</h2>
        {q.isLoading ? (
          <Skeleton className="h-56 w-full rounded-md" />
        ) : waitData.length > 0 ? (
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={waitData} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--line-soft)" />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} stroke="var(--muted-foreground)" />
                <YAxis tick={{ fontSize: 11 }} stroke="var(--muted-foreground)" width={56}
                  tickFormatter={(v) => ms(v)} />
                <Tooltip formatter={(v) => ms(Number(v))}
                  contentStyle={{ fontSize: 12, borderRadius: 8, border: '1px solid var(--line-soft)' }} />
                <Bar dataKey="p50" name={t('diag.waitDist.p50', 'p50')} fill="var(--accent)" fillOpacity={0.4} />
                <Bar dataKey="p95" name={t('diag.waitDist.p95', 'p95')} fill="var(--accent)" fillOpacity={0.8} />
                <Line type="monotone" dataKey="max" name={t('diag.waitDist.max', 'max')}
                  stroke="var(--status-warn)" strokeWidth={2} dot />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <EmptyState title={t('diag.waitDist.empty', 'No gate wait-time in this window')} />
        )}
      </section>

      {/* Escalation density bar chart */}
      <section className="rounded-lg border border-line-soft bg-paper p-4">
        <h2 className="text-[15px] font-semibold mb-3">{t('diag.esc.title', 'Escalation density by agent/policy')}</h2>
        {q.isLoading ? (
          <Skeleton className="h-56 w-full rounded-md" />
        ) : escData.length > 0 ? (
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={escData} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--line-soft)" />
                <XAxis dataKey="name" tick={{ fontSize: 10 }} stroke="var(--muted-foreground)" />
                <YAxis tick={{ fontSize: 11 }} stroke="var(--muted-foreground)" width={44}
                  tickFormatter={(v) => `${v}%`} />
                <Tooltip formatter={(v) => `${Number(v).toFixed(1)}%`}
                  contentStyle={{ fontSize: 12, borderRadius: 8, border: '1px solid var(--line-soft)' }} />
                <Bar dataKey="density" name={t('diag.esc.density', 'escalation %')} fill="var(--status-warn)" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <EmptyState title={t('diag.esc.empty', 'No escalations in this window')} />
        )}
      </section>

      {/* Ranked table */}
      <section className="rounded-lg border border-line-soft bg-paper p-4">
        <h2 className="text-[15px] font-semibold mb-3">{t('diag.table.title', 'Ranked bottlenecks')}</h2>
        {q.isLoading ? (
          <Skeleton className="h-40 w-full rounded-md" />
        ) : (
          <DataTable<Bottleneck>
            columns={columns}
            data={bottlenecks}
            sortable
            onRowClick={(r) => setSelected(r)}
            emptyState={<EmptyState title={t('diag.table.empty', 'No bottlenecks — no qualifying runs in this window')} />}
          />
        )}
      </section>

      {selected && (
        <EvidenceDrawer
          bottleneck={selected}
          days={days}
          domain={domain}
          onClose={() => setSelected(null)}
        />
      )}
    </div>
  );
}

function EvidenceDrawer({
  bottleneck, days, domain, onClose,
}: { bottleneck: Bottleneck; days: number; domain: string; onClose: () => void }) {
  const intl = useIntl();
  const t = (id: string, dv: string) => intl.formatMessage({ id, defaultMessage: dv });

  const evQ = useQuery({
    queryKey: ['diagnosis-evidence', bottleneck.ref, days, domain],
    queryFn: () => api.diagnosisEvidence(bottleneck.ref, { window_days: days, domain: domain || undefined }),
  });

  const goalHref = `/insights/goals?from_bottleneck=${encodeURIComponent(bottleneck.ref)}&kind=${bottleneck.kind}&label=${encodeURIComponent(bottleneck.label)}`;
  const evidence = evQ.data?.evidence ?? bottleneck.evidence;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30" onClick={onClose}>
      <div
        className="w-full max-w-md h-full bg-paper border-l border-line-soft p-5 overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-[15px] font-semibold">{bottleneck.label}</h3>
          <button onClick={onClose} aria-label={t('common.close', 'Close')}><X size={18} /></button>
        </div>
        <Link
          to={goalHref}
          className="inline-flex items-center gap-2 px-3 py-1.5 rounded-md bg-accent text-white text-[13px] mb-4"
        >
          <Target size={14} /> {t('diag.createObjective', 'Create objective from this')}
        </Link>
        <h4 className="text-[13px] font-semibold mb-2">{t('diag.evidence.title', 'Evidence')}</h4>
        {evQ.isLoading ? (
          <Skeleton className="h-24 w-full rounded-md" />
        ) : evidence.length > 0 ? (
          <ul className="flex flex-col gap-2">
            {evidence.map((e, i) => (
              <li key={i} className="rounded-md border border-line-soft p-2 text-[12px]">
                {e.run_id ? (
                  <Link to={`/runs/${e.run_id}`} className="text-accent underline">
                    {t('diag.evidence.run', 'Run')} {e.run_id}
                  </Link>
                ) : (
                  <span className="text-muted-foreground">{t('diag.evidence.noRun', 'no run ref')}</span>
                )}
                {e.step_id && <span className="text-muted-foreground"> · {e.step_id}</span>}
                {e.approval_id && <span className="text-muted-foreground"> · {e.approval_id}</span>}
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState title={t('diag.evidence.empty', 'No evidence refs')} />
        )}
      </div>
    </div>
  );
}
