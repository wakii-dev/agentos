/**
 * Progressive detail: one key chart per view, everything else one click away. Native <details>
 * gives keyboard and screen-reader behaviour for free. The scroll fold itself belongs to the shell's
 * ScrollArea (fade, "more below" chevron, bottom spacing).
 */
import type { ReactNode } from "react";
import { ChevronRight } from "lucide-react";

export function Disclosure({ title, meta, defaultOpen = false, testId, children }: {
  title: ReactNode; meta?: ReactNode; defaultOpen?: boolean; testId?: string; children: ReactNode;
}) {
  return (
    <details open={defaultOpen} data-testid={testId} className="group rounded-xl border border-line-soft bg-card-2/30">
      <summary className="flex cursor-pointer list-none items-center gap-2 rounded-xl px-3 py-2 hover:bg-card-2 [&::-webkit-details-marker]:hidden">
        <ChevronRight size={14} aria-hidden className="shrink-0 text-muted transition-transform group-open:rotate-90" />
        <span className="min-w-0 flex-1 text-[13px] font-medium text-ink">{title}</span>
        {meta !== undefined && <span className="shrink-0 text-xs tabular-nums text-ink-2">{meta}</span>}
      </summary>
      <div className="space-y-4 border-t border-line-soft p-3">{children}</div>
    </details>
  );
}
