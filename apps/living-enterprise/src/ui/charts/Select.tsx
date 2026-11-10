/** A token-styled native select: keeps the platform's keyboard and screen-reader behaviour. */
import type { ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import clsx from "clsx";

export function Select({ label, value, onChange, className, testId, children }: {
  label: string; value: string; onChange: (v: string) => void; className?: string; testId?: string; children: ReactNode;
}) {
  return (
    <span className={clsx("relative inline-flex items-center", className)}>
      <select aria-label={label} data-testid={testId} value={value} onChange={(e) => onChange(e.target.value)} className="h-8 w-full appearance-none rounded-lg border border-line bg-card-2 pl-2.5 pr-7 text-xs text-ink hover:bg-card-solid">
        {children}
      </select>
      <ChevronDown size={13} aria-hidden className="pointer-events-none absolute right-2 text-muted" />
    </span>
  );
}
