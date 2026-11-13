/** Titled block inside a profile tab. */
import type { ReactNode } from "react";

export function Section({ title, hint, actions, children, testId }: {
  title: ReactNode; hint?: ReactNode; actions?: ReactNode; children: ReactNode; testId?: string;
}) {
  return (
    <section data-testid={testId} className="flex flex-col gap-2">
      <header className="flex items-center justify-between gap-2">
        <h3 className="m-0 text-[11px] font-semibold uppercase tracking-wide text-muted">{title}</h3>
        {actions}
      </header>
      {children}
      {hint && <p className="m-0 text-[11px] leading-4 text-muted">{hint}</p>}
    </section>
  );
}

export function BulletList({ items }: { items: string[] }) {
  return (
    <ul className="m-0 flex list-none flex-col gap-1 p-0">
      {items.map((it) => (
        <li key={it} className="flex items-start gap-2 text-sm text-ink-2">
          <span aria-hidden className="mt-2 h-1 w-1 shrink-0 rounded-full bg-accent" />
          <span>{it}</span>
        </li>
      ))}
    </ul>
  );
}

/** Key/value row for tables (salary, tokens). */
export function Row({ label, value, strong, hint }: { label: ReactNode; value: ReactNode; strong?: boolean; hint?: ReactNode }) {
  return (
    <div className={strong ? "flex items-baseline justify-between gap-3 border-t border-line pt-1.5 text-sm font-semibold text-ink" : "flex items-baseline justify-between gap-3 text-sm text-ink-2"}>
      <span className="min-w-0">
        {label}
        {hint && <span className="block text-[11px] font-normal leading-4 text-muted">{hint}</span>}
      </span>
      <span className="shrink-0 tabular-nums">{value}</span>
    </div>
  );
}
