/**
 * Khung một khối của tab "Tổng quan" (spec insights-ticket-dashboard R-1, R-10): tiêu đề + nội dung; khối
 * `null` (vai chưa khai trong gói phòng ban) hiện "Chưa cấu hình" ngay trong thẻ đó — không hiện 0, không ẩn.
 */
import type { ReactNode } from "react";
import { cn } from "@/lib/format";
import { t } from "@/lib/i18n";
import { MSG } from "@/components/insights/OverviewPanel.messages";

export function OverviewCard({ title, configured = true, aside, className, children, testId }: {
  title: string;
  configured?: boolean;
  /** Phần phụ cạnh tiêu đề (vd tổng ticket bấm được). */
  aside?: ReactNode;
  className?: string;
  children?: ReactNode;
  testId?: string;
}) {
  return (
    <section
      aria-label={title}
      data-testid={testId}
      className={cn("flex min-w-0 h-full flex-col gap-3 rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]", className)}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold text-ink">{title}</h3>
        {configured && aside}
      </div>
      {configured ? children : <NotConfigured />}
    </section>
  );
}

/** "Chưa cấu hình" cho một khối hoặc một phần của khối. */
export function NotConfigured() {
  return (
    <div className="rounded-xl border border-dashed border-line bg-card-2 px-4 py-6 text-center" data-testid="not-configured">
      <p className="text-sm font-semibold text-ink">{t(MSG.notConfigured)}</p>
      <p className="mt-1 text-xs text-muted">{t(MSG.notConfiguredHint)}</p>
    </div>
  );
}

/** Dòng trống của một khối khi kỳ không có dữ liệu (khác "Chưa cấu hình" và khác lỗi). */
export function EmptyLine({ text = t(MSG.emptyPeriod) }: { text?: string }) {
  return <p className="rounded-xl border border-dashed border-line bg-card-2 px-4 py-3 text-center text-sm text-muted">{text}</p>;
}
