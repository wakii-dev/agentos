import { useMemo } from 'react';
import { cn } from '@/lib/utils';

export interface DiffViewerProps {
  before: unknown;
  after: unknown;
  mode?: 'json' | 'text';
  className?: string;
}

function toLines(val: unknown, mode: 'json' | 'text'): string[] {
  if (mode === 'text' && typeof val === 'string') return val.split('\n');
  return JSON.stringify(val, null, 2).split('\n');
}

/**
 * Side-by-side diff viewer for JSON or text.
 * @example <DiffViewer before={{a:1}} after={{a:2}} mode="json" />
 */
export function DiffViewer({ before, after, mode = 'json', className }: DiffViewerProps) {
  const leftLines = useMemo(() => toLines(before, mode), [before, mode]);
  const rightLines = useMemo(() => toLines(after, mode), [after, mode]);
  const maxLen = Math.max(leftLines.length, rightLines.length);

  return (
    <div className={cn('grid grid-cols-2 gap-px overflow-auto rounded-md border border-line-soft text-[13px] leading-[1.4] font-mono', className)}>
      <div className="overflow-auto">
        {Array.from({ length: maxLen }, (_, i) => {
          const line = leftLines[i] ?? '';
          const changed = line !== (rightLines[i] ?? '');
          return (
            <div key={i} className={cn('px-2 py-0.5 whitespace-pre', changed && 'bg-status-err-bg')}>
              {line}
            </div>
          );
        })}
      </div>
      <div className="overflow-auto border-l border-line-soft">
        {Array.from({ length: maxLen }, (_, i) => {
          const line = rightLines[i] ?? '';
          const changed = line !== (leftLines[i] ?? '');
          return (
            <div key={i} className={cn('px-2 py-0.5 whitespace-pre', changed && 'bg-status-ok-bg')}>
              {line}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default DiffViewer;
