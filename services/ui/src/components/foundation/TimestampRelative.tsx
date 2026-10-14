import { useMemo } from 'react';
import { formatDistanceToNow, format } from 'date-fns';
import { vi } from 'date-fns/locale';
import { cn } from '@/lib/utils';

export interface TimestampRelativeProps {
  value: string | Date;
  formatMode?: 'relative' | 'absolute' | 'both';
  className?: string;
}

/**
 * Relative timestamp with absolute tooltip on hover.
 * @example <TimestampRelative value="2026-05-22T10:00:00Z" />
 */
export function TimestampRelative({ value, formatMode = 'relative', className }: TimestampRelativeProps) {
  const date = useMemo(() => (value instanceof Date ? value : new Date(value)), [value]);
  const absolute = useMemo(() => format(date, 'dd/MM/yyyy HH:mm', { locale: vi }), [date]);
  const relative = useMemo(() => formatDistanceToNow(date, { addSuffix: true, locale: vi }), [date]);

  const display = formatMode === 'absolute' ? absolute : formatMode === 'both' ? `${relative} (${absolute})` : relative;

  return (
    <time
      dateTime={date.toISOString()}
      title={absolute}
      className={cn('text-[13px] leading-[1.4] font-mono text-muted-foreground', className)}
    >
      {display}
    </time>
  );
}

export default TimestampRelative;
