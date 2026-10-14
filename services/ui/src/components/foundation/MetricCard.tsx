import { cn } from '@/lib/utils';
import { Sparkline } from './Sparkline';
import type { LucideIcon } from 'lucide-react';

export interface MetricCardProps {
  label: string;
  value: number | string;
  unit?: string;
  delta?: number;
  sparkline?: number[];
  icon?: LucideIcon;
  className?: string;
}

/**
 * KPI metric card with optional sparkline and delta indicator.
 * @example <MetricCard label="Total Runs" value={1234} delta={12.5} sparkline={[10,20,15,30]} />
 */
export function MetricCard({ label, value, unit, delta, sparkline, icon: Icon, className }: MetricCardProps) {
  return (
    <div
      className={cn(
        'rounded-lg border border-line-soft bg-paper p-4 flex flex-col gap-2 transition-shadow hover:shadow-[var(--depth-2)]',
        className,
      )}
      style={{ boxShadow: 'var(--depth-1)' }}
    >
      <div className="flex items-center justify-between">
        <span className="text-[13px] leading-[1.5] text-muted-foreground font-medium">{label}</span>
        {Icon && <Icon size={16} strokeWidth={1.5} className="text-muted-foreground" />}
      </div>
      <div className="flex items-baseline gap-1">
        <span className="text-[32px] leading-[1.15] font-bold tracking-[-0.02em] font-mono">{value}</span>
        {unit && <span className="text-[13px] leading-[1.5] text-muted-foreground">{unit}</span>}
        {delta != null && (
          <span className={cn('ml-2 text-[11px] leading-[1.4] font-medium tracking-[0.04em]', delta >= 0 ? 'text-status-ok' : 'text-status-err')}>
            {delta >= 0 ? '+' : ''}{delta}%
          </span>
        )}
      </div>
      {/* Always reserve the sparkline row (h-8) so cards with and without a chart
          stay the SAME height in a grid — a missing sparkline used to make the
          Approvals / Auto-rate cards shorter than Runs, mis-aligning the row. */}
      {sparkline && sparkline.length > 1
        ? <Sparkline data={sparkline} accent="accent" />
        : <div className="h-8 w-full" aria-hidden />}
    </div>
  );
}

export default MetricCard;
