import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

export interface HeroGradientProps {
  variant?: 'subtle' | 'full';
  children: ReactNode;
  className?: string;
}

/**
 * Utility wrapper applying hero gradient background.
 * @example <HeroGradient variant="subtle"><Card /></HeroGradient>
 */
export function HeroGradient({ variant = 'subtle', children, className }: HeroGradientProps) {
  return (
    <div
      className={cn(className)}
      style={{ background: variant === 'full' ? 'var(--gradient-hero)' : 'var(--gradient-hero-subtle)' }}
    >
      {children}
    </div>
  );
}

export default HeroGradient;
