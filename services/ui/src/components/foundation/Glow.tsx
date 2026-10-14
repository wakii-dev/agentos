import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

export interface GlowProps {
  children: ReactNode;
  tone?: 'accent' | 'ai';
  className?: string;
}

/**
 * Utility wrapper applying glow box-shadow.
 * @example <Glow tone="ai"><Button /></Glow>
 */
export function Glow({ children, tone = 'accent', className }: GlowProps) {
  return (
    <span
      className={cn('inline-flex', className)}
      style={{ boxShadow: tone === 'ai' ? 'var(--glow-ai)' : 'var(--glow-accent)' }}
    >
      {children}
    </span>
  );
}

export default Glow;
