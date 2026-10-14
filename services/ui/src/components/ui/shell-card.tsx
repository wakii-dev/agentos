import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

interface ShellCardProps {
  title?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}

export function ShellCard({ title, action, children, className }: ShellCardProps) {
  return (
    <div className={cn('bg-paper border border-line-soft rounded-lg p-5', className)} style={{ boxShadow: 'var(--depth-1)' }}>
      {(title || action) && (
        <div className="flex items-center justify-between mb-4">
          {title && <h3 className="text-[16px] leading-[1.4] font-semibold text-ink">{title}</h3>}
          {action}
        </div>
      )}
      {children}
    </div>
  );
}
