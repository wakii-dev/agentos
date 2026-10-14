import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

export interface ToolbarProps {
  children: ReactNode;
  className?: string;
}

/**
 * Horizontal toolbar layout for filter rows and action bars.
 * @example <Toolbar><Select /><Button /></Toolbar>
 */
export function Toolbar({ children, className }: ToolbarProps) {
  return (
    <div className={cn('flex items-center gap-2 flex-wrap', className)} role="toolbar">
      {children}
    </div>
  );
}

export default Toolbar;
