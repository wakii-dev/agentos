import { useIntl } from 'react-intl';
import { Label } from '@/components/ui/label';
import { Input } from '@/components/ui/input';

interface RetryPolicy {
  max_attempts?: number;
  backoff_coefficient?: number;
  initial_interval_s?: number;
  max_interval_s?: number;
}

function clamp(val: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, val));
}

export function RetryPolicyFields({ value, onChange }: { value: RetryPolicy; onChange: (v: RetryPolicy) => void }) {
  const intl = useIntl();
  return (
    <div className="space-y-2">
      <h4 className="text-xs font-medium text-ink-muted uppercase tracking-wide">{intl.formatMessage({ id: 'retry.title' })}</h4>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        <div>
          <Label htmlFor="retry-max">{intl.formatMessage({ id: 'retry.maxAttempts' })}</Label>
          <Input id="retry-max" type="number" min={1} max={10} value={value.max_attempts ?? 3} onChange={e => onChange({ ...value, max_attempts: clamp(+e.target.value, 1, 10) })} />
        </div>
        <div>
          <Label htmlFor="retry-backoff">{intl.formatMessage({ id: 'retry.backoffCoefficient' })}</Label>
          <Input id="retry-backoff" type="number" step={0.1} min={1} max={10} value={value.backoff_coefficient ?? 2.0} onChange={e => onChange({ ...value, backoff_coefficient: clamp(+e.target.value, 1, 10) })} />
        </div>
        <div>
          <Label htmlFor="retry-initial">{intl.formatMessage({ id: 'retry.initialInterval' })}</Label>
          <Input id="retry-initial" type="number" min={1} max={3600} value={value.initial_interval_s ?? 60} onChange={e => onChange({ ...value, initial_interval_s: clamp(+e.target.value, 1, 3600) })} />
        </div>
        <div>
          <Label htmlFor="retry-max-interval">{intl.formatMessage({ id: 'retry.maxInterval' })}</Label>
          <Input id="retry-max-interval" type="number" min={1} max={86400} value={value.max_interval_s ?? 900} onChange={e => onChange({ ...value, max_interval_s: clamp(+e.target.value, 1, 86400) })} />
        </div>
      </div>
    </div>
  );
}
