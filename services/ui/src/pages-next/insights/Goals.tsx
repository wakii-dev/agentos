import { useEffect, useMemo, useState } from 'react';
import { useIntl } from 'react-intl';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Flag, Plus, Target, X } from 'lucide-react';

import { MetricCard } from '@/components/foundation';
import { PageHeader } from '@/components/composite/PageHeader';
import { ErrorState } from '@/components/composite/ErrorState';
import { EmptyState } from '@/components/composite/EmptyState';
import { Skeleton } from '@/components/ui/skeleton';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { api } from '@/lib/api';
import { canWrite } from '@/lib/permissions';
import type {
  CreateObjectiveBody,
  GoalDirection,
  GoalStatus,
  Objective,
  TrackableMetric,
} from '@/types/insights';

const STATUS_STYLE: Record<GoalStatus, { dot: string; text: string; bg: string }> = {
  on_track: { dot: 'bg-status-ok', text: 'text-status-ok', bg: 'bg-status-ok/10' },
  at_risk: { dot: 'bg-status-warn', text: 'text-status-warn', bg: 'bg-status-warn/10' },
  off_track: { dot: 'bg-status-err', text: 'text-status-err', bg: 'bg-status-err/10' },
};

function fmt(v: number | null | undefined): string {
  if (v == null) return '—';
  if (Math.abs(v) < 1 && v !== 0) return v.toFixed(3);
  return v.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function shortDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString();
}

/** Pull the offending `field` out of a VALIDATION ApiError body ({detail:{error,field}}). */
function fieldFromError(err: unknown): string | undefined {
  const body = (err as { body?: unknown } | null | undefined)?.body;
  if (!body || typeof body !== 'object') return undefined;
  const detail = (body as Record<string, unknown>).detail;
  if (detail && typeof detail === 'object') {
    const f = (detail as Record<string, unknown>).field;
    if (typeof f === 'string') return f;
  }
  return undefined;
}

export default function Goals() {
  const intl = useIntl();
  const qc = useQueryClient();
  const t = (id: string, dv: string) => intl.formatMessage({ id, defaultMessage: dv });

  const [params, setParams] = useSearchParams();
  const [showForm, setShowForm] = useState(false);

  const canEdit = canWrite(api.user()?.roles);

  // Deep-link from a diagnosed bottleneck (R-10) → open the create form pre-filled.
  const fromBottleneck = params.get('from_bottleneck');
  const fromKind = params.get('kind') ?? undefined;
  const fromLabel = params.get('label') ?? undefined;

  useEffect(() => {
    if (fromBottleneck && canEdit) setShowForm(true);
  }, [fromBottleneck, canEdit]);

  const goalsQ = useQuery({
    queryKey: ['goals'],
    queryFn: () => api.listGoals(),
  });

  const objectives = useMemo(() => goalsQ.data?.objectives ?? [], [goalsQ.data]);
  const counts = useMemo(() => {
    const c = { on_track: 0, at_risk: 0, off_track: 0 } as Record<GoalStatus, number>;
    for (const o of objectives) c[o.status] = (c[o.status] ?? 0) + 1;
    return c;
  }, [objectives]);

  if (goalsQ.isError) {
    return <div className="p-6"><ErrorState onRetry={() => goalsQ.refetch()} /></div>;
  }

  const onSaved = () => {
    qc.invalidateQueries({ queryKey: ['goals'] });
    setShowForm(false);
    if (fromBottleneck) {
      params.delete('from_bottleneck');
      params.delete('kind');
      params.delete('label');
      setParams(params, { replace: true });
    }
  };

  return (
    <div className="p-6 flex flex-col gap-6">
      <PageHeader
        title={t('goal.title', 'Goals & roadmap')}
        subtitle={t('goal.subtitle', 'Quantified objectives tracked against baseline → target by horizon')}
        action={
          canEdit ? (
            <button
              onClick={() => setShowForm((v) => !v)}
              className="inline-flex items-center gap-2 px-3 py-1.5 rounded-md bg-accent text-white text-[13px]"
            >
              <Plus size={14} /> {t('goal.create', 'New objective')}
            </button>
          ) : undefined
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        {goalsQ.isLoading ? (
          Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-28 rounded-lg" />)
        ) : (
          <>
            <MetricCard icon={Target} label={t('goal.kpi.onTrack', 'On track')} value={String(counts.on_track)} />
            <MetricCard icon={Flag} label={t('goal.kpi.atRisk', 'At risk')} value={String(counts.at_risk)} />
            <MetricCard icon={Flag} label={t('goal.kpi.offTrack', 'Off track')} value={String(counts.off_track)} />
          </>
        )}
      </div>

      {showForm && canEdit && (
        <ObjectiveForm
          onSaved={onSaved}
          onCancel={() => setShowForm(false)}
          fromBottleneck={fromBottleneck}
          fromKind={fromKind}
          fromLabel={fromLabel}
        />
      )}

      {goalsQ.isLoading ? (
        <Skeleton className="h-48 w-full rounded-lg" />
      ) : objectives.length === 0 ? (
        <EmptyState title={t('goal.empty', 'No objectives yet — define one to start tracking progress')} />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {objectives.map((o) => (
            <ObjectiveCard key={o.objective_id} objective={o} canEdit={canEdit} onChanged={onSaved} />
          ))}
        </div>
      )}
    </div>
  );
}

function StatusPill({ status }: { status: GoalStatus }) {
  const intl = useIntl();
  const t = (id: string, dv: string) => intl.formatMessage({ id, defaultMessage: dv });
  const s = STATUS_STYLE[status] ?? STATUS_STYLE.off_track;
  const label = {
    on_track: t('goal.status.on_track', 'On track'),
    at_risk: t('goal.status.at_risk', 'At risk'),
    off_track: t('goal.status.off_track', 'Off track'),
  }[status];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] ${s.bg} ${s.text}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${s.dot}`} /> {label}
    </span>
  );
}

function ObjectiveCard({
  objective, canEdit, onChanged,
}: { objective: Objective; canEdit: boolean; onChanged: () => void }) {
  const intl = useIntl();
  const t = (id: string, dv: string) => intl.formatMessage({ id, defaultMessage: dv });
  const [open, setOpen] = useState(false);

  const seriesQ = useQuery({
    queryKey: ['goal-series', objective.objective_id],
    queryFn: () => api.goalSeries(objective.objective_id),
    enabled: open,
  });

  const progress = objective.progress_pct;

  return (
    <div className="rounded-lg border border-line-soft bg-paper p-4 flex flex-col gap-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-[15px] font-semibold truncate">{objective.title}</h3>
          <p className="text-[12px] text-muted-foreground mt-0.5">
            <span className="font-mono">{objective.metric_key}</span>
            {' · '}
            {objective.domain || t('goal.allDomains', 'all domains')}
            {objective.bottleneck_ref?.ref && (
              <span className="ml-1 rounded bg-accent/10 text-accent px-1.5 py-0.5 text-[10px]">
                {t('goal.fromBottleneck', 'from bottleneck')}
              </span>
            )}
          </p>
        </div>
        <StatusPill status={objective.status} />
      </div>

      <div className="grid grid-cols-3 gap-2 text-[12px]">
        <div>
          <div className="text-muted-foreground">{t('goal.baseline', 'Baseline')}</div>
          <div className="font-mono">{fmt(objective.baseline_value)}</div>
        </div>
        <div>
          <div className="text-muted-foreground">{t('goal.realized', 'Now')}</div>
          <div className="font-mono">{fmt(objective.realized_value)}</div>
        </div>
        <div>
          <div className="text-muted-foreground">{t('goal.target', 'Target')}</div>
          <div className="font-mono">{fmt(objective.target_value)}</div>
        </div>
      </div>

      {/* Progress bar */}
      <div>
        <div className="flex items-center justify-between text-[11px] text-muted-foreground mb-1">
          <span>{t('goal.progress', 'Progress')}</span>
          <span>{progress == null ? '—' : `${progress.toFixed(0)}%`}</span>
        </div>
        <div className="h-2 rounded-full bg-line-soft overflow-hidden">
          <div
            className={`h-full rounded-full ${STATUS_STYLE[objective.status]?.dot ?? 'bg-accent'}`}
            style={{ width: `${Math.max(0, Math.min(100, progress ?? 0))}%` }}
          />
        </div>
        <div className="text-[11px] text-muted-foreground mt-1">
          {t('goal.horizon', 'Horizon')}: {shortDate(objective.horizon_date)}
          {!objective.trackable && (
            <span className="ml-2 text-status-warn">{t('goal.notTrackable', 'metric not auto-tracked')}</span>
          )}
        </div>
      </div>

      <button
        onClick={() => setOpen((v) => !v)}
        className="self-start text-[12px] text-accent"
        aria-expanded={open}
      >
        {open ? t('goal.hideTrajectory', 'Hide trajectory') : t('goal.showTrajectory', 'Show trajectory')}
      </button>

      {open && (
        <div className="h-56 w-full">
          {seriesQ.isLoading ? (
            <Skeleton className="h-full w-full rounded-md" />
          ) : seriesQ.data && seriesQ.data.series.length > 0 ? (
            <ResponsiveContainer width="100%" height="100%">
              <LineChart
                data={seriesQ.data.series.map((p) => ({
                  observed_at: shortDate(p.observed_at),
                  realized: p.realized_value,
                  expected: p.expected_value,
                }))}
                margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="var(--line-soft)" />
                <XAxis dataKey="observed_at" tick={{ fontSize: 11 }} stroke="var(--muted-foreground)" />
                <YAxis tick={{ fontSize: 11 }} stroke="var(--muted-foreground)" width={48} />
                <Tooltip contentStyle={{ fontSize: 12, borderRadius: 8, border: '1px solid var(--line-soft)' }} />
                <ReferenceLine
                  y={objective.target_value}
                  stroke="var(--status-ok)"
                  strokeDasharray="4 4"
                  label={{ value: t('goal.target', 'Target'), position: 'right', fontSize: 10 }}
                />
                <Line type="monotone" dataKey="expected" name={t('goal.expected', 'Expected')}
                  stroke="var(--muted-foreground)" strokeDasharray="5 5" strokeWidth={1.5} dot={false} />
                <Line type="monotone" dataKey="realized" name={t('goal.realized', 'Realized')}
                  stroke="var(--accent)" strokeWidth={2} dot />
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState title={t('goal.series.empty', 'No realized points recorded yet')} />
          )}
        </div>
      )}

      {canEdit && (
        <EditTitle objective={objective} onChanged={onChanged} />
      )}
    </div>
  );
}

function EditTitle({ objective, onChanged }: { objective: Objective; onChanged: () => void }) {
  const intl = useIntl();
  const t = (id: string, dv: string) => intl.formatMessage({ id, defaultMessage: dv });
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(objective.title);
  const [target, setTarget] = useState(String(objective.target_value));
  const [horizon, setHorizon] = useState(objective.horizon_date.slice(0, 10));

  const mut = useMutation({
    mutationFn: (body: Partial<CreateObjectiveBody>) => api.updateGoal(objective.objective_id, body),
    onSuccess: () => { setEditing(false); onChanged(); },
  });

  if (!editing) {
    return (
      <button onClick={() => setEditing(true)} className="self-start text-[12px] text-muted-foreground hover:text-accent">
        {t('goal.edit', 'Edit')}
      </button>
    );
  }
  return (
    <div className="rounded-md border border-line-soft p-3 flex flex-col gap-2">
      <label className="flex flex-col gap-1 text-[11px] text-muted-foreground">
        {t('goal.field.title', 'Title')}
        <input value={title} onChange={(e) => setTitle(e.target.value)}
          className="px-2 py-1.5 rounded-md border border-line-soft bg-paper text-ink text-[13px]" />
      </label>
      <div className="grid grid-cols-2 gap-2">
        <label className="flex flex-col gap-1 text-[11px] text-muted-foreground">
          {t('goal.field.target', 'Target')}
          <input type="number" value={target} onChange={(e) => setTarget(e.target.value)}
            className="px-2 py-1.5 rounded-md border border-line-soft bg-paper text-ink text-[13px]" />
        </label>
        <label className="flex flex-col gap-1 text-[11px] text-muted-foreground">
          {t('goal.field.horizon', 'Horizon')}
          <input type="date" value={horizon} onChange={(e) => setHorizon(e.target.value)}
            className="px-2 py-1.5 rounded-md border border-line-soft bg-paper text-ink text-[13px]" />
        </label>
      </div>
      <div className="flex items-center gap-2">
        <button
          onClick={() => mut.mutate({ title, target_value: Number(target), horizon_date: horizon })}
          disabled={mut.isPending}
          className="px-3 py-1.5 rounded-md bg-accent text-white text-[12px] disabled:opacity-50"
        >
          {mut.isPending ? t('common.saving', 'Saving…') : t('common.save', 'Save')}
        </button>
        <button onClick={() => setEditing(false)} className="text-[12px] text-muted-foreground">
          {t('common.cancel', 'Cancel')}
        </button>
        {mut.isError && <span className="text-[11px] text-status-err">{t('common.error.title', 'Something went wrong')}</span>}
      </div>
    </div>
  );
}

function ObjectiveForm({
  onSaved, onCancel, fromBottleneck, fromKind, fromLabel,
}: {
  onSaved: () => void;
  onCancel: () => void;
  fromBottleneck: string | null;
  fromKind?: string;
  fromLabel?: string;
}) {
  const intl = useIntl();
  const t = (id: string, dv: string) => intl.formatMessage({ id, defaultMessage: dv });

  const metricsQ = useQuery({
    queryKey: ['goal-metrics'],
    queryFn: () => api.goalMetrics(),
  });
  const metrics: TrackableMetric[] = useMemo(
    () => metricsQ.data?.metrics ?? [], [metricsQ.data],
  );

  const [title, setTitle] = useState(
    fromLabel ? t('goal.form.improvePrefix', 'Improve') + ' ' + fromLabel : '',
  );
  const [metricKey, setMetricKey] = useState('');
  const [direction, setDirection] = useState<GoalDirection>('decrease');
  const [baseline, setBaseline] = useState('');
  const [target, setTarget] = useState('');
  const [horizon, setHorizon] = useState('');
  const [domain, setDomain] = useState('');

  // Default the metric + direction once metrics load.
  useEffect(() => {
    if (!metricKey && metrics.length > 0) {
      setMetricKey(metrics[0].key);
      if (metrics[0].direction === 'increase' || metrics[0].direction === 'decrease') {
        setDirection(metrics[0].direction);
      }
    }
  }, [metrics, metricKey]);

  const onMetricChange = (key: string) => {
    setMetricKey(key);
    const m = metrics.find((x) => x.key === key);
    if (m?.direction === 'increase' || m?.direction === 'decrease') setDirection(m.direction);
  };

  const mut = useMutation({
    mutationFn: (body: CreateObjectiveBody) =>
      fromBottleneck
        ? api.createGoalFromBottleneck({
            ...body,
            bottleneck_ref: { ref: fromBottleneck, kind: fromKind },
          })
        : api.createGoal(body),
    onSuccess: onSaved,
  });

  const submit = () => {
    if (!title || !metricKey || !baseline || !target || !horizon) return;
    const nowIso = new Date().toISOString();
    const body: CreateObjectiveBody = {
      title,
      metric_key: metricKey,
      direction,
      baseline_value: Number(baseline),
      baseline_at: nowIso,
      target_value: Number(target),
      horizon_date: horizon,
    };
    if (domain) body.domain = domain;
    mut.mutate(body);
  };

  const errField = fieldFromError(mut.error);

  return (
    <section className="rounded-lg border border-line-soft bg-paper p-4">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-[15px] font-semibold flex items-center gap-2">
          <Target size={16} /> {t('goal.form.title', 'New objective')}
          {fromBottleneck && (
            <span className="rounded bg-accent/10 text-accent px-1.5 py-0.5 text-[11px]">
              {t('goal.fromBottleneck', 'from bottleneck')}: {fromKind}
            </span>
          )}
        </h2>
        <button onClick={onCancel} aria-label={t('common.close', 'Close')}><X size={16} /></button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <label className="flex flex-col gap-1 text-[12px] text-muted-foreground md:col-span-2">
          {t('goal.field.title', 'Title')}
          <input value={title} onChange={(e) => setTitle(e.target.value)}
            placeholder={t('goal.field.title.ph', 'e.g. Cut escalation rate to 20%')}
            className="px-2 py-1.5 rounded-md border border-line-soft bg-paper text-ink" />
        </label>
        <label className="flex flex-col gap-1 text-[12px] text-muted-foreground">
          {t('goal.field.metric', 'Metric')}
          <Select value={metricKey || undefined} onValueChange={(v) => onMetricChange(v)} disabled={metrics.length === 0}>
            <SelectTrigger className={errField === 'metric_key' ? 'border-status-err' : undefined}>
              <SelectValue placeholder={t('goal.field.metric.none', 'No trackable metrics')} />
            </SelectTrigger>
            <SelectContent>
              {metrics.map((m) => (
                <SelectItem key={m.key} value={m.key}>{m.key}{m.unit ? ` (${m.unit})` : ''}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </label>
        <label className="flex flex-col gap-1 text-[12px] text-muted-foreground">
          {t('goal.field.direction', 'Direction')}
          <Select value={direction} onValueChange={(v) => setDirection(v as GoalDirection)}>
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="decrease">{t('goal.dir.decrease', 'Decrease')}</SelectItem>
              <SelectItem value="increase">{t('goal.dir.increase', 'Increase')}</SelectItem>
            </SelectContent>
          </Select>
        </label>
        <label className="flex flex-col gap-1 text-[12px] text-muted-foreground">
          {t('goal.field.baseline', 'Baseline value')}
          <input type="number" step="any" value={baseline} onChange={(e) => setBaseline(e.target.value)}
            className={`px-2 py-1.5 rounded-md border bg-paper text-ink ${errField === 'baseline_value' ? 'border-status-err' : 'border-line-soft'}`} />
        </label>
        <label className="flex flex-col gap-1 text-[12px] text-muted-foreground">
          {t('goal.field.target', 'Target value')}
          <input type="number" step="any" value={target} onChange={(e) => setTarget(e.target.value)}
            className={`px-2 py-1.5 rounded-md border bg-paper text-ink ${errField === 'target_value' ? 'border-status-err' : 'border-line-soft'}`} />
        </label>
        <label className="flex flex-col gap-1 text-[12px] text-muted-foreground">
          {t('goal.field.horizon', 'Horizon date')}
          <input type="date" value={horizon} onChange={(e) => setHorizon(e.target.value)}
            className={`px-2 py-1.5 rounded-md border bg-paper text-ink ${errField === 'horizon_date' ? 'border-status-err' : 'border-line-soft'}`} />
        </label>
        <label className="flex flex-col gap-1 text-[12px] text-muted-foreground">
          {t('goal.field.domain', 'Domain (optional)')}
          <input value={domain} onChange={(e) => setDomain(e.target.value)}
            placeholder={t('goal.field.domain.ph', 'e.g. finance')}
            className="px-2 py-1.5 rounded-md border border-line-soft bg-paper text-ink" />
        </label>
      </div>

      <div className="flex items-center gap-3 mt-4">
        <button onClick={submit} disabled={mut.isPending}
          className="px-4 py-1.5 rounded-md bg-accent text-white text-[13px] disabled:opacity-50">
          {mut.isPending ? t('common.saving', 'Saving…') : t('goal.form.submit', 'Create objective')}
        </button>
        <button onClick={onCancel} className="text-[13px] text-muted-foreground">{t('common.cancel', 'Cancel')}</button>
        {mut.isError && (
          <span className="text-[12px] text-status-err">
            {errField
              ? t('goal.form.invalid', 'Check the highlighted field') + ` (${errField})`
              : t('common.error.title', 'Something went wrong')}
          </span>
        )}
      </div>
    </section>
  );
}
