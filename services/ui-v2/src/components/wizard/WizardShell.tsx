/**
 * Khung chrome 5 bước cho wizard "Tạo quy trình" (bám prototype ui-portal-v2.html).
 * Presentational thuần: nhận bước hiện tại (1..5) + children của bước. Semantic token,
 * a11y (ol/li + aria-current). Không gọi API, không state điều hướng (do WizardFlow sở hữu).
 */
import type { ReactNode } from "react";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  step1: { id: "teach.wizard-shell.step-provide-info", defaultMessage: "Cung cấp thông tin", description: "Bước 1 của biểu mẫu tạo quy trình" },
  step2: { id: "teach.wizard-shell.step-read-data", defaultMessage: "Nhân viên số đọc dữ liệu", description: "Bước 2: nhân viên số đọc dữ liệu nguồn" },
  step3: { id: "teach.wizard-shell.step-build-trial", defaultMessage: "Dựng báo cáo & chạy thử", description: "Bước 3: dựng báo cáo và chạy thử" },
  step4: { id: "teach.wizard-shell.step-review-schedule", defaultMessage: "Xem lại & lịch chạy", description: "Bước 4: xem lại và đặt lịch" },
  step5: { id: "teach.wizard-shell.step-activate", defaultMessage: "Kích hoạt", description: "Bước 5: kích hoạt quy trình" },
  stepsAria: { id: "teach.wizard-shell.steps-aria", defaultMessage: "Các bước tạo quy trình", description: "aria-label danh sách bước" },
  next: { id: "teach.wizard-shell.next", defaultMessage: "Tiếp tục →", description: "Nút sang bước sau (mặc định)" },
  back: { id: "teach.wizard-shell.back", defaultMessage: "← Quay lại", description: "Nút về bước trước (mặc định)" },
  busy: { id: "teach.wizard-shell.busy", defaultMessage: "Đang xử lý…", description: "Nút tiếp đang bận" },
});

/** Nhãn 5 bước — descriptor, dịch lúc render. */
export const WIZARD_STEPS = [MSG.step1, MSG.step2, MSG.step3, MSG.step4, MSG.step5] as const;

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
      <ol className="mb-7 flex gap-2 scrollbar-ui overflow-x-auto pb-2 md:grid md:grid-cols-5 md:overflow-visible" aria-label={t(MSG.stepsAria)}>
        {WIZARD_STEPS.map((label, i) => {
          const n = i + 1;
          const state = n === step ? "active" : n < step ? "done" : "todo";
          return (
            <li key={label.id} className={cn("flex min-w-[190px] items-center gap-2.5 rounded-xl border px-3 py-3 transition duration-200 md:min-w-0", state === "active" ? "border-accent/40 bg-gradient-ai-soft shadow-[var(--shadow-card)]" : "border-transparent bg-card/45 hover:bg-card-2")} aria-current={state === "active" ? "step" : undefined}>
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
                {t(label)}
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
  nextLabel = t(MSG.next),
  backLabel = t(MSG.back),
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
          {busy ? t(MSG.busy) : nextLabel}
        </button>
      )}
    </div>
  );
}
