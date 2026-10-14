import { useMemo, useState } from 'react';
import { useIntl } from 'react-intl';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChevronDown, Coins, Gauge, ShieldAlert, Timer, TrendingUp } from 'lucide-react';

import { MetricCard, DataTable } from '@/components/foundation';
import type { Column } from '@/components/foundation/DataTable';
import { PageHeader } from '@/components/composite/PageHeader';
import { ErrorState } from '@/components/composite/ErrorState';
import { EmptyState } from '@/components/composite/EmptyState';
import { Skeleton } from '@/components/ui/skeleton';
import { api } from '@/lib/api';
import { canWrite } from '@/lib/permissions';
import { WINDOW_DAYS } from '@/lib/insightsConstants';
import type {
  AssumptionsUpdateBody,
  MetricDefinition,
  ValueBreakdownGroup,
} from '@/types/value-metrics';

// Trailing-window presets (days) are shared with insights/Bottlenecks via
// lib/insightsConstants (P5 dedup). Default 30d for summary/breakdown, 90d trend.
const TREND_METRICS = [
  'automation_rate',
  'escalation_rate',
  'cycle_time_p50_seconds',
  'net_value_usd',
  'cost_usd',
] as const;
const BUCKETS = ['day', 'week', 'month'] as const;

function isoDaysAgo(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() - days);
  return d.toISOString();
}

function pct(v: number | null | undefined): string {
  return v == null ? '—' : `${(v * 100).toFixed(1)}%`;
}
function secs(v: number | null | undefined): string {
  return v == null ? '—' : `${v.toFixed(1)}s`;
}
function usd(v: number | null | undefined): string {
  return v == null ? '—' : `$${v.toLocaleString(undefined, { maximumFractionDigits: 2 })}`;
}

export default function ValueDashboard() {
  const intl = useIntl();
  const qc = useQueryClient();
  const t = (id: string, dv: string) => intl.formatMessage({ id, defaultMessage: dv });

  const [days, setDays] = useState<number>(30);
  const [metric, setMetric] = useState<string>('automation_rate');
  const [bucket, setBucket] = useState<string>('day');
  const [groupBy, setGroupBy] = useState<'workflow_id' | 'domain'>('workflow_id');
  const [showHow, setShowHow] = useState(false);

  const from = useMemo(() => isoDaysAgo(days), [days]);
  const to = useMemo(() => new Date().toISOString(), []);

  const canEditAssumptions = canWrite(api.user()?.roles);

  const summaryQ = useQuery({
    queryKey: ['value-summary', from, to],
    queryFn: () => api.valueSummary({ from, to }),
  });
  const trendQ = useQuery({
    queryKey: ['value-trend', from, to, metric, bucket],
    queryFn: () => api.valueTrend({ from, to, metric, bucket }),
  });
  const breakdownQ = useQuery({
    queryKey: ['value-breakdown', from, to, groupBy],
    queryFn: () => api.valueBreakdown({ from, to, group_by: groupBy }),
  });
  const defsQ = useQuery({
    queryKey: ['value-definitions'],
    queryFn: () => api.valueDefinitions(),
    enabled: showHow,
  });

  if (summaryQ.isError) {
    return (
      <div className="p-6">
        <ErrorState onRetry={() => summaryQ.refetch()} />
      </div>
    );
  }

  const s = summaryQ.data;
  const configured = s?.assumptions?.configured ?? false;

  const breakdownColumns: Column<ValueBreakdownGroup>[] = [
    { key: 'group', label: t('value.col.group', 'Flow / Domain'), sortable: true },
    {
      key: 'automation_rate', label: t('value.col.automation', 'Automation'), sortable: true,
      render: (r) => pct(r.automation_rate),
    },
    {
      key: 'escalation_rate', label: t('value.col.escalation', 'Escalation'), sortable: true,
      render: (r) => pct(r.escalation_rate),
    },
    {
      key: 'cycle_time_p50_seconds', label: t('value.col.cycle', 'Cycle p50'), sortable: true,
      render: (r) => secs(r.cycle_time_p50_seconds),
    },
    {
      key: 'cost_usd', label: t('value.col.cost', 'Cost'), sortable: true,
      render: (r) => usd(r.cost_usd),
    },
    {
      key: 'net_value_usd', label: t('value.col.netValue', 'Net value'), sortable: true,
      render: (r) => usd(r.net_value_usd),
    },
  ];

  return (
    <div className="p-6 flex flex-col gap-6">
      <PageHeader
        title={t('value.title', 'Value & ROI')}
        subtitle={t('value.subtitle', 'Automation, cycle-time, escalation and ROI by flow & domain')}
        action={
          <div className="flex items-center gap-2">
            {WINDOW_DAYS.map((d) => (
              <button
                key={d}
                onClick={() => setDays(d)}
                className={`px-3 py-1.5 rounded-md text-[13px] border ${
                  days === d ? 'bg-accent/10 border-accent text-accent' : 'border-line-soft text-muted-foreground'
                }`}
              >
                {t('value.window.days', '{d}d').replace('{d}', String(d))}
              </button>
            ))}
          </div>
        }
      />

      {/* Estimate / not-configured banner (R-12) */}
      {s && !configured && (
        <div className="rounded-lg border border-status-warn/40 bg-status-warn/5 p-3 text-[13px] text-muted-foreground">
          {t('value.notConfigured', 'ROI assumptions are not configured — monetary values show N/A. Set assumptions below to estimate value.')}
        </div>
      )}

      {/* KPI cards (R-11) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {summaryQ.isLoading || !s ? (
          Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-28 rounded-lg" />)
        ) : (
          <>
            <MetricCard
              icon={Gauge}
              label={t('value.kpi.automation', 'Automation rate')}
              value={pct(s.automation.rate)}
              unit={`${s.automation.auto_steps}/${s.automation.decision_steps}`}
            />
            <MetricCard
              icon={Timer}
              label={t('value.kpi.cycle', 'Cycle time p50')}
              value={secs(s.cycle_time.p50_seconds)}
              unit={s.cycle_time.reduction != null
                ? t('value.kpi.reduction', '{x} faster').replace('{x}', pct(s.cycle_time.reduction))
                : s.cycle_time.baseline_tier}
            />
            <MetricCard
              icon={ShieldAlert}
              label={t('value.kpi.escalation', 'Escalation rate')}
              value={pct(s.escalation.rate)}
              unit={`${s.escalation.approvals_raised}/${s.escalation.decision_steps}`}
            />
            <MetricCard
              icon={Coins}
              label={t('value.kpi.netValue', 'Net value (est.)')}
              value={usd(s.cost_value.net_value_usd)}
              unit={configured ? t('value.estimate', 'estimate') : t('value.na', 'N/A')}
            />
          </>
        )}
      </div>

      {/* Trend chart (R-05) */}
      <section className="rounded-lg border border-line-soft bg-paper p-4">
        <div className="flex items-center justify-between gap-3 mb-3 flex-wrap">
          <h2 className="text-[15px] font-semibold flex items-center gap-2">
            <TrendingUp size={16} /> {t('value.trend.title', 'Trend')}
          </h2>
          <div className="flex items-center gap-2">
            <select
              value={metric}
              onChange={(e) => setMetric(e.target.value)}
              className="px-2 py-1.5 rounded-md border border-line-soft bg-paper text-[13px]"
              aria-label={t('value.trend.metric', 'Metric')}
            >
              {TREND_METRICS.map((m) => (
                <option key={m} value={m}>{t(`value.metric.${m}`, m)}</option>
              ))}
            </select>
            <select
              value={bucket}
              onChange={(e) => setBucket(e.target.value)}
              className="px-2 py-1.5 rounded-md border border-line-soft bg-paper text-[13px]"
              aria-label={t('value.trend.bucket', 'Bucket')}
            >
              {BUCKETS.map((b) => (
                <option key={b} value={b}>{t(`value.bucket.${b}`, b)}</option>
              ))}
            </select>
          </div>
        </div>
        {trendQ.isLoading ? (
          <Skeleton className="h-64 w-full rounded-md" />
        ) : trendQ.data && trendQ.data.series.length > 0 ? (
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={trendQ.data.series} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <defs>
                  <linearGradient id="value-trend-fill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="var(--accent)" stopOpacity={0.25} />
                    <stop offset="100%" stopColor="var(--accent)" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--line-soft)" />
                <XAxis dataKey="bucket" tick={{ fontSize: 11 }} stroke="var(--muted-foreground)" />
                <YAxis tick={{ fontSize: 11 }} stroke="var(--muted-foreground)" width={48} />
                <Tooltip
                  contentStyle={{ fontSize: 12, borderRadius: 8, border: '1px solid var(--line-soft)' }}
                />
                <Area
                  type="monotone"
                  dataKey="value"
                  name={t(`value.metric.${metric}`, metric)}
                  stroke="var(--accent)"
                  strokeWidth={2}
                  fill="url(#value-trend-fill)"
                  connectNulls={false}
                  dot={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <EmptyState title={t('value.trend.empty', 'No data in this window')} />
        )}
      </section>

      {/* Breakdown table (R-07) */}
      <section className="rounded-lg border border-line-soft bg-paper p-4">
        <div className="flex items-center justify-between gap-3 mb-3">
          <h2 className="text-[15px] font-semibold">{t('value.breakdown.title', 'Breakdown')}</h2>
          <div className="flex items-center gap-1">
            {(['workflow_id', 'domain'] as const).map((g) => (
              <button
                key={g}
                onClick={() => setGroupBy(g)}
                className={`px-3 py-1.5 rounded-md text-[13px] border ${
                  groupBy === g ? 'bg-accent/10 border-accent text-accent' : 'border-line-soft text-muted-foreground'
                }`}
              >
                {t(`value.groupBy.${g}`, g === 'workflow_id' ? 'By flow' : 'By domain')}
              </button>
            ))}
          </div>
        </div>
        {breakdownQ.isLoading ? (
          <Skeleton className="h-40 w-full rounded-md" />
        ) : (
          <DataTable<ValueBreakdownGroup>
            columns={breakdownColumns}
            data={breakdownQ.data?.groups ?? []}
            sortable
            emptyState={<EmptyState title={t('value.breakdown.empty', 'No flows in this window')} />}
          />
        )}
      </section>

      {/* How computed? expander (R-08) + assumptions form (R-09) */}
      <section className="rounded-lg border border-line-soft bg-paper p-4">
        <button
          onClick={() => setShowHow((v) => !v)}
          className="flex items-center gap-2 text-[14px] font-medium"
          aria-expanded={showHow}
        >
          <ChevronDown size={16} className={showHow ? 'rotate-180 transition' : 'transition'} />
          {t('value.how.title', 'How are these computed?')}
        </button>
        {showHow && (
          <div className="mt-4 flex flex-col gap-4">
            {defsQ.isLoading ? (
              <Skeleton className="h-32 w-full rounded-md" />
            ) : (
              <dl className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {(defsQ.data?.metrics ?? []).map((d: MetricDefinition) => (
                  <div key={d.key} className="rounded-md border border-line-soft p-3">
                    <dt className="text-[13px] font-semibold flex items-center justify-between">
                      <span>{t(`value.metric.${d.key}`, d.key)}</span>
                      <span className="text-[11px] text-muted-foreground">{d.unit}</span>
                    </dt>
                    <dd className="text-[12px] text-muted-foreground mt-1">{d.description}</dd>
                  </div>
                ))}
              </dl>
            )}
            {s && (
              <p className="text-[12px] text-muted-foreground">
                {t('value.how.assumptions', 'Assumptions in effect')}:{' '}
                {s.assumptions.manual_minutes_per_step} {t('value.unit.minPerStep', 'min/step')},{' '}
                {usd(s.assumptions.loaded_labor_rate_usd)}/{t('value.unit.hour', 'hr')},{' '}
                {usd(s.assumptions.token_price_per_1k_usd)}/1k {t('value.unit.tokens', 'tokens')}{' '}
                <span className="italic">({s.assumptions.note})</span>
              </p>
            )}
            {canEditAssumptions && (
              <AssumptionsForm
                onSaved={() => {
                  qc.invalidateQueries({ queryKey: ['value-summary'] });
                  qc.invalidateQueries({ queryKey: ['value-breakdown'] });
                  qc.invalidateQueries({ queryKey: ['value-trend'] });
                }}
              />
            )}
          </div>
        )}
      </section>
    </div>
  );
}

function AssumptionsForm({ onSaved }: { onSaved: () => void }) {
  const intl = useIntl();
  const t = (id: string, dv: string) => intl.formatMessage({ id, defaultMessage: dv });
  const [minutes, setMinutes] = useState('');
  const [rate, setRate] = useState('');
  const [tokenPrice, setTokenPrice] = useState('');

  const mut = useMutation({
    mutationFn: (body: AssumptionsUpdateBody) => api.updateValueAssumptions(body),
    onSuccess: onSaved,
  });

  const submit = () => {
    const body: AssumptionsUpdateBody = {};
    if (minutes) body.manual_minutes_per_step = Number(minutes);
    if (rate) body.loaded_labor_rate_usd = Number(rate);
    if (tokenPrice) body.token_price_per_1k = Number(tokenPrice);
    if (Object.keys(body).length === 0) return;
    mut.mutate(body);
  };

  return (
    <div className="rounded-md border border-line-soft p-4 flex flex-col gap-3">
      <h3 className="text-[13px] font-semibold">{t('value.assumptions.title', 'Configure ROI assumptions')}</h3>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <label className="flex flex-col gap-1 text-[12px] text-muted-foreground">
          {t('value.assumptions.minutes', 'Manual minutes / step')}
          <input
            type="number" min={0} value={minutes} onChange={(e) => setMinutes(e.target.value)}
            className="px-2 py-1.5 rounded-md border border-line-soft bg-paper text-ink"
          />
        </label>
        <label className="flex flex-col gap-1 text-[12px] text-muted-foreground">
          {t('value.assumptions.rate', 'Loaded labor rate (USD/hr)')}
          <input
            type="number" min={0} value={rate} onChange={(e) => setRate(e.target.value)}
            className="px-2 py-1.5 rounded-md border border-line-soft bg-paper text-ink"
          />
        </label>
        <label className="flex flex-col gap-1 text-[12px] text-muted-foreground">
          {t('value.assumptions.tokenPrice', 'Token price (USD/1k)')}
          <input
            type="number" min={0} step="0.001" value={tokenPrice} onChange={(e) => setTokenPrice(e.target.value)}
            className="px-2 py-1.5 rounded-md border border-line-soft bg-paper text-ink"
          />
        </label>
      </div>
      <div className="flex items-center gap-3">
        <button
          onClick={submit}
          disabled={mut.isPending}
          className="px-4 py-1.5 rounded-md bg-accent text-white text-[13px] disabled:opacity-50"
        >
          {mut.isPending ? t('common.saving', 'Saving…') : t('value.assumptions.save', 'Save assumptions')}
        </button>
        {mut.isSuccess && <span className="text-[12px] text-status-ok">{t('value.assumptions.saved', 'Saved')}</span>}
        {mut.isError && <span className="text-[12px] text-status-err">{t('common.error.title', 'Something went wrong')}</span>}
      </div>
    </div>
  );
}
