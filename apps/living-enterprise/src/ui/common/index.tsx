/**
 * Shared UI primitives (glass panels, chips, buttons, tabs, metric cells). Tokens only — see
 * src/styles.css. Every control is keyboard reachable and carries an accessible name.
 */
import { type ButtonHTMLAttributes, type ReactNode, useId } from "react";
import clsx from "clsx";
import { COMMON, t, type Message } from "@/i18n";
import { useShowDemoLabels } from "./demoLabels";

export { useDemoLabels, useShowDemoLabels } from "./demoLabels";

export function Panel({ title, subtitle, actions, children, className, testId }: {
  title?: ReactNode; subtitle?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; testId?: string;
}) {
  return (
    <section data-testid={testId} className={clsx("glass rounded-[var(--radius-card)] p-4 animate-rise", className)}>
      {(title || actions) && (
        <header className="mb-3 flex items-start justify-between gap-3">
          <div className="min-w-0">
            {title && <h2 className="truncate text-[15px] font-semibold tracking-tight text-ink">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-1.5">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

type Tone = "ok" | "warn" | "err" | "info" | "idle" | "offline" | "ai" | "automation" | "neutral";

const TONE_CLASS: Record<Tone, string> = {
  ok: "bg-status-ok-bg text-status-ok",
  warn: "bg-status-warn-bg text-status-warn",
  err: "bg-status-err-bg text-status-err",
  info: "bg-status-info-bg text-status-info",
  idle: "bg-status-idle-bg text-status-idle",
  offline: "bg-status-idle-bg text-status-offline",
  ai: "bg-ai-soft text-ai",
  automation: "bg-automation-soft text-automation",
  neutral: "bg-card-2 text-ink-2 border border-line",
};

export function Chip({ tone = "neutral", children, className, pulse, testId }: { tone?: Tone; children: ReactNode; className?: string; pulse?: boolean; testId?: string }) {
  return (
    <span data-testid={testId} className={clsx("inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-medium leading-4", TONE_CLASS[tone], className)}>
      {pulse && <span className="h-1.5 w-1.5 rounded-full bg-current animate-pulse-soft" aria-hidden />}
      {children}
    </span>
  );
}

/** Provenance tag next to every number (meta-prompt §10/§12). */
export function Provenance({ kind }: { kind: "simulated" | "measured" | "estimated" }) {
  const msg = kind === "measured" ? COMMON.measured : kind === "estimated" ? COMMON.estimated : COMMON.simulated;
  const tone: Tone = kind === "measured" ? "ok" : kind === "estimated" ? "warn" : "idle";
  return <Chip tone={tone} className="uppercase tracking-wide">{t(msg)}</Chip>;
}

/** Hidden unless Settings → "Hiện nhãn DEMO" is on (common/demoLabels.ts): every badge, one switch. */
export function DemoBadge() {
  if (!useShowDemoLabels()) return null;
  return <Chip tone="warn" className="uppercase tracking-wider" testId="demo-badge">{t(COMMON.demo)}</Chip>;
}

type Variant = "primary" | "ghost" | "outline" | "danger";
const VARIANT_CLASS: Record<Variant, string> = {
  primary: "bg-accent text-accent-ink hover:brightness-110 shadow-[var(--shadow-card)]",
  ghost: "text-ink-2 hover:bg-card-2 hover:text-ink",
  outline: "border border-line text-ink hover:bg-card-2",
  danger: "bg-status-err-bg text-status-err hover:brightness-110",
};

export function Button({ variant = "outline", size = "md", className, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" | "lg" }) {
  return (
    <button
      type="button"
      className={clsx(
        "inline-flex items-center justify-center gap-1.5 rounded-xl font-medium transition disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "h-7 px-2.5 text-xs" : size === "lg" ? "h-11 px-5 text-sm" : "h-9 px-3.5 text-sm",
        VARIANT_CLASS[variant], className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}

export function IconButton({ label, className, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button type="button" aria-label={label} title={label} className={clsx("inline-flex h-8 w-8 items-center justify-center rounded-lg text-ink-2 transition hover:bg-card-2 hover:text-ink disabled:opacity-50", className)} {...rest}>
      {children}
    </button>
  );
}

export function Tabs<T extends string>({ value, onChange, items, label }: { value: T; onChange: (v: T) => void; items: { id: T; label: Message }[]; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="flex gap-1 rounded-xl bg-card-2 p-1">
      {items.map((it) => (
        <button
          key={it.id} role="tab" type="button" aria-selected={value === it.id}
          onClick={() => onChange(it.id)}
          className={clsx("flex-1 rounded-lg px-2 py-1.5 text-xs font-medium transition", value === it.id ? "bg-accent-soft text-ink" : "text-muted hover:text-ink")}
        >
          {t(it.label)}
        </button>
      ))}
    </div>
  );
}

/** A labelled metric. `value` null ⇒ N/A (never 0, never ∞). */
export function Metric({ label, value, hint, provenance, size = "md", testId }: {
  label: ReactNode; value: string | null; hint?: ReactNode; provenance?: "simulated" | "measured" | "estimated"; size?: "sm" | "md" | "lg"; testId?: string;
}) {
  const id = useId();
  return (
    <div data-testid={testId} className="min-w-0 rounded-xl border border-line-soft bg-card-2/60 px-3 py-2">
      <div id={id} className="truncate text-[11px] uppercase tracking-wide text-muted">{label}</div>
      <div aria-labelledby={id} className={clsx("mt-0.5 font-semibold tabular-nums text-ink", size === "lg" ? "text-2xl" : size === "sm" ? "text-sm" : "text-lg")}>
        {value ?? t(COMMON.na)}
      </div>
      {(hint || provenance) && (
        <div className="mt-1 flex items-center gap-1.5 text-[11px] text-muted">
          {hint}
          {provenance && <Provenance kind={provenance} />}
        </div>
      )}
    </div>
  );
}

export function Divider() {
  return <hr className="my-3 border-line-soft" />;
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="rounded border border-line bg-card-2 px-1 font-mono text-[10px] text-muted">{children}</kbd>;
}

/** A real switch: role + aria-checked, Space/Enter from the native button, focus ring from :focus-visible. */
export function Switch({ label, checked, onChange, hint, testId }: { label: string; checked: boolean; onChange: () => void; hint?: string; testId?: string }) {
  return (
    <button type="button" role="switch" aria-checked={checked} onClick={onChange} data-testid={testId} className="flex w-full items-center justify-between gap-2 border-t border-line-soft px-2.5 py-1.5 text-left text-xs text-ink first:border-t-0 hover:bg-card-2">
      <span className="min-w-0">
        <span className="block">{label}</span>
        {hint && <span className="block text-[11px] leading-4 text-muted">{hint}</span>}
      </span>
      <span aria-hidden className={clsx("relative h-[18px] w-8 shrink-0 rounded-full border transition-colors", checked ? "border-accent bg-accent" : "border-line-strong bg-card-2")}>
        <span className={clsx("absolute top-px h-3.5 w-3.5 rounded-full bg-ink transition-transform", checked ? "translate-x-[15px]" : "translate-x-px")} />
      </span>
    </button>
  );
}
