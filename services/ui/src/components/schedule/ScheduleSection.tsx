import { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { api } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { toast } from 'sonner';
import { RelativeDateInputs, type DateInputDecl } from './RelativeDateInputs';
import { ErrorMessage } from '@/components/composite/ErrorMessage';

const TIMEZONES = ['Asia/Ho_Chi_Minh', 'UTC', 'Asia/Tokyo', 'America/New_York', 'Europe/London'];

export function ScheduleSection({ workflowId }: { workflowId: string }) {
  const intl = useIntl();
  const queryClient = useQueryClient();
  const [cron, setCron] = useState('');
  const [timezone, setTimezone] = useState('Asia/Ho_Chi_Minh');
  // default_inputs holds the schedule's per-run inputs — literal values and/or
  // relative-date descriptors ({relative, format}) the resolver expands each firing.
  const [defaultInputs, setDefaultInputs] = useState<Record<string, unknown>>({});
  const [mutationError, setMutationError] = useState<unknown>(null);

  const scheduleQuery = useQuery({
    queryKey: ['schedule', workflowId],
    queryFn: () => api.getSchedule(workflowId),
    enabled: !!workflowId,
  });

  // The workflow's declared date inputs (name + captured format) drive which
  // relative-date controls to render. Non-date inputs are collected elsewhere.
  const workflowQuery = useQuery({
    queryKey: ['workflow', workflowId],
    queryFn: () => api.workflow(workflowId) as Promise<{ inputs?: Array<{ name: string; type: string; format?: string; description?: string }>; definition?: { inputs?: Array<{ name: string; type: string; format?: string; description?: string }> } }>,
    enabled: !!workflowId,
  });

  const dateInputs = useMemo<DateInputDecl[]>(() => {
    const raw = workflowQuery.data;
    const inputs = raw?.inputs ?? raw?.definition?.inputs ?? [];
    return inputs
      .filter((i) => i.type === 'date')
      .map((i) => ({ name: i.name, format: i.format, description: i.description }));
  }, [workflowQuery.data]);

  const schedule = scheduleQuery.data?.schedule;

  useEffect(() => {
    if (schedule) {
      setCron(schedule.cron_expression || '');
      setTimezone(schedule.timezone || 'Asia/Ho_Chi_Minh');
      setDefaultInputs((schedule.default_inputs as Record<string, unknown>) || {});
    }
  }, [schedule]);

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['schedule', workflowId] });
    void queryClient.invalidateQueries({ queryKey: ['workflow', workflowId] });
    void queryClient.invalidateQueries({ queryKey: ['workflows'] });
  };

  const createMutation = useMutation({
    onMutate: () => setMutationError(null),
    mutationFn: () => api.createSchedule(workflowId, { cron_expression: cron, timezone, enabled: true, default_inputs: defaultInputs }),
    onSuccess: () => { invalidate(); toast.success(intl.formatMessage({ id: 'schedule.toast.created' })); },
    onError: (error) => setMutationError(error),
  });

  const updateMutation = useMutation({
    onMutate: () => setMutationError(null),
    mutationFn: (data: Record<string, unknown>) => api.updateSchedule(workflowId, data),
    onSuccess: () => { invalidate(); toast.success(intl.formatMessage({ id: 'schedule.toast.updated' })); },
    onError: (error) => setMutationError(error),
  });

  const deleteMutation = useMutation({
    onMutate: () => setMutationError(null),
    mutationFn: () => api.deleteSchedule(workflowId),
    onSuccess: () => { invalidate(); toast.success(intl.formatMessage({ id: 'schedule.toast.deleted' })); },
    onError: (error) => setMutationError(error),
  });

  if (!schedule) {
    return (
      <div className="space-y-3">
        <h3 className="text-sm font-medium text-ink">{intl.formatMessage({ id: 'schedule.title' })}</h3>
        {mutationError !== null ? <ErrorMessage id="schedule-error" error={mutationError} surface="schedule" /> : null}
        <div className="space-y-2">
          <Label htmlFor="cron-input">{intl.formatMessage({ id: 'schedule.cronExpression' })}</Label>
          <Input id="cron-input" value={cron} onChange={e => setCron(e.target.value)} placeholder="0 8 * * 1-5"
            aria-invalid={mutationError !== null} aria-describedby={mutationError !== null ? 'schedule-error' : undefined} />
          <Label htmlFor="tz-select">{intl.formatMessage({ id: 'schedule.timezone' })}</Label>
          <Select value={timezone} onValueChange={setTimezone}>
            <SelectTrigger id="tz-select" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {TIMEZONES.map(tz => <SelectItem key={tz} value={tz}>{tz}</SelectItem>)}
            </SelectContent>
          </Select>
          <Button onClick={() => createMutation.mutate()} disabled={!cron || createMutation.isPending} size="sm">
            {intl.formatMessage({ id: 'schedule.create' })}
          </Button>
        </div>
        {dateInputs.length > 0 && (
          <RelativeDateInputs
            workflowId={workflowId}
            cron={cron}
            timezone={timezone}
            dateInputs={dateInputs}
            value={defaultInputs}
            onChange={setDefaultInputs}
          />
        )}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <h3 className="text-sm font-medium text-ink">{intl.formatMessage({ id: 'schedule.title' })}</h3>
      {mutationError !== null ? <ErrorMessage id="schedule-error" error={mutationError} surface="schedule" /> : null}
      <div className="flex items-center gap-2">
        <span className={`inline-block h-2 w-2 rounded-full ${schedule.enabled ? 'bg-status-ok-bg' : 'bg-status-warn-bg'}`} />
        <span className="text-sm text-ink-muted">{schedule.enabled ? intl.formatMessage({ id: 'schedule.active' }) : intl.formatMessage({ id: 'schedule.paused' })}</span>
      </div>
      <div className="space-y-2">
        <Label htmlFor="cron-edit">{intl.formatMessage({ id: 'schedule.cron' })}</Label>
        <Input id="cron-edit" key={schedule.cron_expression} defaultValue={schedule.cron_expression}
          aria-invalid={mutationError !== null} aria-describedby={mutationError !== null ? 'schedule-error' : undefined}
          onBlur={e => { if (e.target.value !== schedule.cron_expression) updateMutation.mutate({ cron_expression: e.target.value }); }} />
        <Label htmlFor="tz-edit">{intl.formatMessage({ id: 'schedule.timezone' })}</Label>
        <Select key={schedule.timezone} defaultValue={schedule.timezone} onValueChange={v => updateMutation.mutate({ timezone: v })}>
          <SelectTrigger id="tz-edit" className="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {TIMEZONES.map(tz => <SelectItem key={tz} value={tz}>{tz}</SelectItem>)}
          </SelectContent>
        </Select>
        <div className="flex gap-2 pt-2">
          <Button size="sm" variant="outline" onClick={() => updateMutation.mutate({ enabled: !schedule.enabled })}>
            {schedule.enabled ? intl.formatMessage({ id: 'schedule.pause' }) : intl.formatMessage({ id: 'schedule.resume' })}
          </Button>
          <Button size="sm" variant="destructive" onClick={() => deleteMutation.mutate()}>
            {intl.formatMessage({ id: 'schedule.delete' })}
          </Button>
        </div>
        {dateInputs.length > 0 && (
          <div className="space-y-2 pt-2">
            <RelativeDateInputs
              workflowId={workflowId}
              cron={cron}
              timezone={timezone}
              dateInputs={dateInputs}
              value={defaultInputs}
              onChange={setDefaultInputs}
            />
            <Button
              size="sm"
              onClick={() => updateMutation.mutate({ default_inputs: defaultInputs })}
              disabled={updateMutation.isPending}
            >
              {intl.formatMessage({ id: 'schedule.relDate.save' })}
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
