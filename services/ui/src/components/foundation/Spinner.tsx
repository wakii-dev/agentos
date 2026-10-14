import { cn } from '@/lib/utils';

const SIZES = { sm: 14, md: 18, lg: 24 } as const;

export interface SpinnerProps {
  size?: 'sm' | 'md' | 'lg';
  tone?: 'accent' | 'muted';
  className?: string;
}

/**
 * Circular loading spinner with aria-busy.
 * @example <Spinner size="md" tone="accent" />
 */
export function Spinner({ size = 'md', tone = 'accent', className }: SpinnerProps) {
  const px = SIZES[size];
  return (
    <svg
      width={px}
      height={px}
      viewBox="0 0 24 24"
      fill="none"
      className={cn('animate-spin', tone === 'accent' ? 'text-accent' : 'text-muted-foreground', className)}
      aria-busy="true"
      role="status"
    >
      <circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="2.5" strokeDasharray="50 20" strokeLinecap="round" />
    </svg>
  );
}

export default Spinner;
