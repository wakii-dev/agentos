/**
 * Ô số + nhóm ô của tab "Tổng quan". Mỗi ô là một `Link` có `aria-label` đủ nghĩa (spec
 * portal-topbar-dashboard-overview R-6); màu theo token ngữ nghĩa. Số do backend tính, ở đây chỉ trình bày.
 */
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/format";
import { t } from "@/lib/i18n";
import { MSG } from "@/components/insights/OverviewPanel.messages";

const FOCUS = "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
const CELL = "flex flex-col gap-1 rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)] transition duration-200";

export function StatCell({ to, label, value, tone, extra, children }: {
  to: string;
  label: string;
  value: string;
  /** Lớp màu token của con số (vd `text-status-err`); mặc định `text-ink`. */
  tone?: string;
  /** Liên kết phụ dưới số (vd "N phiếu chờ quá 24 giờ") — là liên kết RIÊNG, không lồng trong liên kết chính. */
  extra?: { to: string; text: string };
  children?: ReactNode;
}) {
  return (
    <div className={CELL} data-testid="overview-cell">
      <Link
        to={to}
        aria-label={t(MSG.linkAria, { label, value })}
        className={cn("flex flex-col gap-1 rounded-lg hover:text-accent", FOCUS)}
      >
        <span className="text-xs font-medium uppercase tracking-wide text-muted">{label}</span>
        <span className={cn("text-2xl font-semibold", tone ?? "text-ink")}>{value}</span>
      </Link>
      {extra && (
        <Link to={extra.to} className={cn("w-fit rounded text-xs text-muted underline hover:text-accent", FOCUS)}>
          {extra.text}
        </Link>
      )}
      {children}
    </div>
  );
}

export function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="mb-6">
      <h2 className="mb-3 text-sm font-semibold text-ink">{title}</h2>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{children}</div>
    </section>
  );
}

/** Danh sách ≤5 dòng của nhóm "Gợi ý": mỗi dòng là một liên kết. */
export function RankList<T>({ title, rows, empty, to, name, ariaOf, tail }: {
  title: string;
  rows: T[];
  empty: string;
  to: (row: T) => string;
  name: (row: T) => ReactNode;
  ariaOf: (row: T) => string;
  tail: (row: T) => string;
}) {
  return (
    <div className={cn(CELL, "lg:col-span-2")}>
      <h3 className="text-xs font-medium uppercase tracking-wide text-muted">{title}</h3>
      {rows.length === 0 ? (
        <p className="mt-1 text-sm text-muted">{empty}</p>
      ) : (
        <ol className="mt-1 flex flex-col gap-1">
          {rows.map((row, i) => (
            <li key={i}>
              <Link
                to={to(row)}
                aria-label={ariaOf(row)}
                className={cn("flex items-baseline justify-between gap-3 rounded-lg px-2 py-1 text-sm hover:bg-card-2", FOCUS)}
              >
                <span className="min-w-0 break-words text-ink [overflow-wrap:anywhere]">{name(row)}</span>
                <span className="shrink-0 font-semibold text-status-err">{tail(row)}</span>
              </Link>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
