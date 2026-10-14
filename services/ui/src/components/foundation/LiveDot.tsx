import { cn } from '@/lib/utils';

export interface LiveDotProps {
  /** Enable pulse animation */
  pulse?: boolean;
  className?: string;
}

/**
 * 6px accent dot indicating live/active status.
 * @example <LiveDot pulse />
 */
export function LiveDot({ pulse = true, className }: LiveDotProps) {
  return (
    <span
      className={cn('inline-block h-1.5 w-1.5 rounded-full bg-accent', pulse && 'animate-pulse-dot', className)}
      aria-hidden
    />
  );
}

export default LiveDot;
