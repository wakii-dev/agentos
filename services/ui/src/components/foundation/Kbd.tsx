import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

export interface KbdProps {
  children: ReactNode;
  className?: string;
}

/**
 * Keyboard shortcut indicator.
 * @example <Kbd>⌘K</Kbd>
 */
export function Kbd({ children, className }: KbdProps) {
  return (
    <kbd
      className={cn(
        'inline-flex items-center justify-center rounded border px-1.5 py-0.5 font-mono select-none',
        'text-[11px] leading-[1.4] font-medium tracking-[0.04em]',
        'border-line bg-paper-2 text-muted-foreground',
        'active:shadow-[var(--glow-accent)]',
        className,
      )}
    >
      {children}
    </kbd>
  );
}

export default Kbd;
