/**
 * Khung chrome 5 bước cho wizard "Tạo quy trình" (bám prototype ui-portal-v2.html).
 * Presentational thuần: nhận bước hiện tại (1..5) + children của bước. Semantic token,
 * a11y (ol/li + aria-current). Không gọi API, không state điều hướng (do WizardFlow sở hữu).
 */
import type { ReactNode } from "react";
import { cn } from "@/lib/format";

export const WIZARD_STEPS = [
  "Cung cấp thông tin",
  "Nhân viên số đọc dữ liệu",
  "Dựng báo cáo & chạy thử",
  "Xem lại & lịch chạy",
  "Kích hoạt",
] as const;

export function WizardShell({
  step,
  actions,
  children,
}: {
  /** Bước hiện tại, 1-indexed (1..5). */
  step: number;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="ao-rise">
      {actions && <div className="mb-4 flex justify-end">{actions}</div>}
      <ol className="mb-7 flex gap-2 overflow-x-auto pb-2 md:grid md:grid-cols-5 md:overflow-visible" aria-label="Các bước tạo quy trình">
        {WIZARD_STEPS.map((label, i) => {
          const n = i + 1;
          const state = n === step ? "active" : n < step ? "done" : "todo";
          return (
            <li key={label} className={cn("flex min-w-[190px] items-center gap-2.5 rounded-xl border px-3 py-3 transition duration-200 md:min-w-0", state === "active" ? "border-accent/40 bg-gradient-ai-soft shadow-[var(--shadow-card)]" : "border-transparent bg-card/45 hover:bg-card-2")} aria-current={state === "active" ? "step" : undefined}>
              <span
                className={cn(
                  "flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold",
                  state === "active" && "bg-accent text-accent-ink",
                  state === "done" && "bg-status-ok-bg text-status-ok",
                  state === "todo" && "bg-line-soft text-muted",
                )}
              >
                {state === "done" ? "✓" : n}
              </span>
              <span
                className={cn(
                  "text-sm leading-5",
                  state === "active" ? "font-semibold text-ink" : "text-muted",
                )}
              >
                {label}
              </span>
            </li>
          );
        })}
      </ol>
      <div className="min-w-0">{children}</div>
    </div>
  );
}

/** Thanh điều hướng dưới mỗi bước (Quay lại / Tiếp tục). */
export function WizardNav({
  onBack,
  onNext,
  nextLabel = "Tiếp tục →",
  backLabel = "← Quay lại",
  nextDisabled,
  nextDescribedBy,
  busy,
}: {
  onBack?: () => void;
  onNext?: () => void;
  nextLabel?: string;
  backLabel?: string;
  nextDisabled?: boolean;
  /** `id` của dòng giải thích vì sao nút "tiếp" đang khoá (`aria-describedby`). */
  nextDescribedBy?: string;
  busy?: boolean;
}) {
  return (
    <div className="mt-6 flex items-center justify-between gap-3">
      {onBack ? (
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1 rounded-xl border border-line px-4 py-2 text-sm font-semibold text-ink transition hover:bg-line-soft focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          {backLabel}
        </button>
      ) : (
        <span />
      )}
      {onNext && (
        <button
          type="button"
          onClick={onNext}
          disabled={nextDisabled || busy}
          aria-describedby={nextDescribedBy}
          className="inline-flex items-center gap-2 rounded-xl bg-accent px-4 py-2 text-sm font-semibold text-accent-ink transition hover:opacity-90 disabled:pointer-events-none disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          {busy ? "Đang xử lý…" : nextLabel}
        </button>
      )}
    </div>
  );
}
