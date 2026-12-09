/**
 * Bước ③ "Chạy thử" của cột phải trang Dạy việc (spec `ui-ux-polish-wave-2` R-A2): kết quả lần chạy
 * thử gần nhất, đã chiếu qua `trialView` (thuần). Nút chạy thử và lý do chưa kích hoạt được nằm ở
 * thanh dưới (`TeachStepActions`) — bước này chỉ đọc.
 */
import { FlaskConical } from "lucide-react";
import { Badge, ErrorNote } from "@/components/ui";
import { trialView } from "@/components/teach/teachDraftModel";
import { TeachTrialOutput } from "@/components/teach/TeachTrialOutput";
import type { TeachTrialVerdict } from "@/lib/teachApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  trialResult: { id: "teach.draft-panel.trial-result", defaultMessage: "Kết quả chạy thử", description: "Tiêu đề thẻ kết quả chạy thử" },
  noTrial: { id: "teach.draft-panel.no-trial", defaultMessage: "Chưa chạy thử lần nào.", description: "Khi chưa có lần chạy thử" },
  trialStale: { id: "teach.draft-panel.trial-stale", defaultMessage: "Bản nháp đã thay đổi sau lần chạy thử này — hãy chạy lại để chắc chắn.", description: "Cảnh báo kết quả chạy thử đã cũ" },
  upstreamPending: { id: "teach.draft-panel.upstream-pending", defaultMessage: "Chạy trên dữ liệu chưa qua bước đang chờ — kết quả sẽ đổi khi bước đó dựng xong.", description: "Ghi chú: bước chạy trên dữ liệu chưa qua bước đang chờ" },
});

const TRIAL_ROW_TONE: Record<string, string> = {
  pass: "bg-status-ok-bg text-status-ok",
  error: "bg-status-err-bg text-status-err",
  warning: "bg-status-warn-bg text-status-warn",
  skipped: "bg-line-soft text-muted",
  simulated: "bg-status-warn-bg text-status-warn",
};

export interface TeachTrialStepProps {
  trial: TeachTrialVerdict | null;
  trialStale: boolean;
  trialError: string | null;
}

export function TeachTrialStep({ trial, trialStale, trialError }: TeachTrialStepProps) {
  const verdict = trialView(trial);
  return (
    <article className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]">
      <header className="flex items-center gap-2">
        <FlaskConical className="h-4 w-4 text-accent" aria-hidden="true" />
        <h2 className="text-sm font-semibold text-ink">{t(MSG.trialResult)}</h2>
        {verdict && (
          <Badge className={`ml-auto ${TRIAL_ROW_TONE[verdict.status] ?? "bg-line-soft text-muted"}`}>
            {verdict.label}
          </Badge>
        )}
      </header>
      {trialError && <div className="mt-3"><ErrorNote message={trialError} /></div>}
      {!verdict && !trialError && (
        <p className="mt-3 text-sm leading-6 text-muted">{t(MSG.noTrial)}</p>
      )}
      {verdict && trialStale && (
        <p className="mt-3 rounded-xl bg-status-warn-bg px-3 py-2 text-sm leading-6 text-status-warn">
          {t(MSG.trialStale)}
        </p>
      )}
      {verdict && verdict.rows.length > 0 && (
        <ul className="mt-3 flex flex-col gap-2">
          {verdict.rows.map((row) => (
            <li key={row.id} className="rounded-xl border border-line bg-card-2 px-3 py-2">
              <div className="flex items-center gap-2">
                <h3 className="min-w-0 truncate text-sm font-medium text-ink" data-i18n="user-content">{row.name}</h3>
                <Badge className={`ml-auto shrink-0 ${TRIAL_ROW_TONE[row.status] ?? "bg-line-soft text-muted"}`}>
                  {row.statusLabel}
                </Badge>
              </div>
              {row.note && <p className="mt-1 text-xs leading-5 text-muted" data-i18n="user-content">{row.note}</p>}
              {row.upstreamPending && (
                <p className="mt-1 text-xs leading-5 text-status-warn">
                  {t(MSG.upstreamPending)}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
      {verdict?.output && <TeachTrialOutput output={verdict.output} />}
      {verdict && verdict.blocking.length > 0 && (
        <ul className="mt-3 flex flex-col gap-1" data-i18n="user-content">
          {verdict.blocking.map((issue) => (
            <li key={issue} className="text-sm leading-6 text-status-err">• {issue}</li>
          ))}
        </ul>
      )}
    </article>
  );
}