import { cn } from '@/lib/utils';

export interface StatusBadgeProps {
  status: 'ok' | 'warn' | 'err' | 'info' | 'neutral';
  label: string;
  /** Pulse animation for live/running status */
  pulse?: boolean;
  size?: 'sm' | 'md';
}

/**
 * Status indicator with colored dot + text (replaces pastel pill pattern).
 * @example <StatusBadge status="ok" label="Hoàn tất" />
 */
export function StatusBadge({ status, label, pulse, size = 'md' }: StatusBadgeProps) {
  return (
    <span className={cn('inline-flex items-center gap-1.5', size === 'sm' ? 'text-[11px] leading-[1.4] tracking-[0.04em] font-medium' : 'text-[13px] leading-[1.5] font-medium')}>
      <span
        className={cn(
          'inline-block rounded-full',
          size === 'sm' ? 'h-1.5 w-1.5' : 'h-2 w-2',
          pulse && 'animate-pulse-dot',
        )}
        style={{ background: `var(--status-${status})` }}
        aria-hidden
      />
      <span style={{ color: `var(--status-${status})` }}>{label}</span>
    </span>
  );
}

export default StatusBadge;
