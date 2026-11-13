/**
 * Khung bản nháp bên cạnh hội thoại (spec v3-teach-byot O-1 · O-2).
 *
 * Nó trả lời đúng ba câu người dùng cần: *hệ thống hiểu việc của tôi thế nào*,
 * *nó sẽ làm những bước nào*, *chạy thử ra sao*. Mọi thứ đọc từ bản nháp durable
 * đã được chiếu qua `teachDraftModel` (thuần) — component không tự suy luận.
 *
 * "Xem chi tiết" KHÔNG mở một editor mới (rules §3.5 — ui-v2 cố ý không có bề mặt
 * sửa các bước xử lý): nó mở **wizard hiện có** trên CÙNG phiên, như biểu mẫu dự
 * phòng. Sửa ở đó ghi vào server; đóng ra là hội thoại nạp lại và thấy ngay.
 */
import { ClipboardList, FlaskConical, ListChecks, SlidersHorizontal } from "lucide-react";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import {
  activationReadiness, draftSteps, draftUnderstanding, trialView,
} from "@/components/teach/teachDraftModel";
import { TeachStepItem } from "@/components/teach/TeachStepItem";
import { TeachTrialOutput } from "@/components/teach/TeachTrialOutput";
import type { TeachDraft, TeachTrialVerdict } from "@/lib/teachApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  region: { id: "teach.draft-panel.region", defaultMessage: "Bản nháp quy trình", description: "Nhãn vùng bản nháp quy trình" },
  understanding: { id: "teach.draft-panel.understanding", defaultMessage: "Hệ thống hiểu việc của bạn", description: "Tiêu đề thẻ: hệ thống hiểu việc thế nào" },
  understandingEmpty: { id: "teach.draft-panel.understanding-empty", defaultMessage: "Chưa có gì — hãy mô tả việc bên trái hoặc kéo một file mẫu vào.", description: "Gợi ý khi bản nháp chưa có tóm tắt" },
  dataSources: { id: "teach.draft-panel.data-sources", defaultMessage: "Dữ liệu dùng tới", description: "Tiêu đề danh sách nguồn dữ liệu" },
  unnamedSource: { id: "teach.draft-panel.unnamed-source", defaultMessage: "Nguồn chưa đặt tên", description: "Tên thay thế khi nguồn dữ liệu chưa có tên" },
  rules: { id: "teach.draft-panel.rules", defaultMessage: "Quy tắc đã ghi nhận", description: "Tiêu đề danh sách quy tắc" },
  openQuestions: { id: "teach.draft-panel.open-questions", defaultMessage: "Còn thiếu thông tin", description: "Tiêu đề danh sách câu hỏi còn mở" },
  notes: { id: "teach.draft-panel.notes", defaultMessage: "Ghi chú của hệ thống", description: "Tiêu đề danh sách ghi chú của hệ thống" },
  approvals: { id: "teach.draft-panel.approvals", defaultMessage: "Có bước cần người duyệt: {steps}.", description: "Câu liệt kê bước cần duyệt; {steps} = danh sách bước nối bằng “; ”" },
  steps: { id: "teach.draft-panel.steps", defaultMessage: "Các bước sẽ làm", description: "Tiêu đề thẻ các bước" },
  stepCount: { id: "teach.draft-panel.step-count", defaultMessage: "{count, plural, other {# bước}}", description: "Số bước của bản nháp" },
  noSteps: { id: "teach.draft-panel.no-steps", defaultMessage: "Chưa dựng được bước nào", description: "Tiêu đề trạng thái rỗng khi chưa có bước" },
  noStepsHint: { id: "teach.draft-panel.no-steps-hint", defaultMessage: "Mô tả thêm hoặc kéo file mẫu vào — hệ thống sẽ đề xuất các bước để bạn xem lại.", description: "Gợi ý trạng thái rỗng khi chưa có bước" },
  details: { id: "teach.draft-panel.details", defaultMessage: "Xem chi tiết", description: "Nút mở biểu mẫu chi tiết từng bước" },
  trial: { id: "teach.draft-panel.trial", defaultMessage: "Chạy thử", description: "Nút chạy thử bản nháp" },
  trialRunning: { id: "teach.draft-panel.trial-running", defaultMessage: "Đang chạy thử…", description: "Spinner khi đang chạy thử" },
  detailsHint: { id: "teach.draft-panel.details-hint", defaultMessage: "“Xem chi tiết” mở biểu mẫu từng bước trên cùng bản nháp này — sửa ở đó, hội thoại thấy ngay.", description: "Giải thích nút Xem chi tiết" },
  trialResult: { id: "teach.draft-panel.trial-result", defaultMessage: "Kết quả chạy thử", description: "Tiêu đề thẻ kết quả chạy thử" },
  noTrial: { id: "teach.draft-panel.no-trial", defaultMessage: "Chưa chạy thử lần nào.", description: "Khi chưa có lần chạy thử" },
  trialStale: { id: "teach.draft-panel.trial-stale", defaultMessage: "Bản nháp đã thay đổi sau lần chạy thử này — hãy chạy lại để chắc chắn.", description: "Cảnh báo kết quả chạy thử đã cũ" },
  upstreamPending: { id: "teach.draft-panel.upstream-pending", defaultMessage: "Chạy trên dữ liệu chưa qua bước đang chờ — kết quả sẽ đổi khi bước đó dựng xong.", description: "Ghi chú: bước chạy trên dữ liệu chưa qua bước đang chờ" },
});

export interface TeachDraftPanelProps {
  draft: TeachDraft | null;
  trial: TeachTrialVerdict | null;
  trialStale: boolean;
  trialRunning: boolean;
  trialError: string | null;
  onRunTrial: () => void;
  /** Mở biểu mẫu dự phòng (wizard) trên cùng phiên. */
  onOpenForm: () => void;
}

const TRIAL_ROW_TONE: Record<string, string> = {
  pass: "bg-status-ok-bg text-status-ok",
  error: "bg-status-err-bg text-status-err",
  warning: "bg-status-warn-bg text-status-warn",
  skipped: "bg-line-soft text-muted",
  simulated: "bg-status-warn-bg text-status-warn",
};

export function TeachDraftPanel({
  draft, trial, trialStale, trialRunning, trialError, onRunTrial, onOpenForm,
}: TeachDraftPanelProps) {
  const steps = draftSteps(draft);
  const understanding = draftUnderstanding(draft);
  const verdict = trialView(trial);
  const readiness = activationReadiness({ draft, trial, trialStale });

  return (
    // MỘT chủ cuộn duy nhất cho cột phải, và nó là `TeachWorkflowPage`
    // (`scrollbar-ui lg:overflow-y-auto`). Khung này KHÔNG được là chủ cuộn thứ hai: là flex
    // child với `min-h-0` + `scrollbar-ui overflow-y-auto` bên trong một cột flex đang cuộn,
    // nó co về **clientHeight = 0** (đo thật: `scrollHeight` 1466 / `clientHeight`
    // 0 ở 1440×900) nên mọi thứ bên trong — kể cả nút "Chạy thử" — nằm ngoài hộp
    // cắt: trông thấy nhưng `elementFromPoint` trả `null`, tức người dùng KHÔNG
    // bấm được. E2E `e2e/teach.spec.ts` ("chạy thử ⇒ có phán quyết") là test đỏ
    // khi bỏ bản sửa này.
    <section className="flex flex-col gap-4" aria-label={t(MSG.region)}>
      <article className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]">
        <header className="flex items-center gap-2">
          <ClipboardList className="h-4 w-4 text-accent" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-ink">{t(MSG.understanding)}</h2>
        </header>
        {understanding.summary === "" ? (
          <p className="mt-3 text-sm leading-6 text-muted">
            {t(MSG.understandingEmpty)}
          </p>
        ) : (
          <p className="mt-3 text-sm leading-6 text-ink" data-i18n="user-content">{understanding.summary}</p>
        )}

        {understanding.dataSources.length > 0 && (
          <dl className="mt-4 flex flex-col gap-2">
            <dt className="text-xs font-semibold uppercase tracking-wide text-muted">{t(MSG.dataSources)}</dt>
            {understanding.dataSources.map((source) => (
              <dd key={`${source.name}-${source.description}`} className="text-sm leading-6 text-ink" data-i18n="user-content">
                <span className="font-medium">{source.name || t(MSG.unnamedSource)}</span>
                {source.description && <span className="text-muted"> — {source.description}</span>}
              </dd>
            ))}
          </dl>
        )}

        {understanding.rules.length > 0 && (
          <div className="mt-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-muted">{t(MSG.rules)}</p>
            <ul className="mt-1 flex flex-col gap-1" data-i18n="user-content">
              {understanding.rules.map((rule) => (
                <li key={rule} className="text-sm leading-6 text-ink">• {rule}</li>
              ))}
            </ul>
          </div>
        )}

        {understanding.openQuestions.length > 0 && (
          <div className="mt-4 rounded-xl border border-status-warn/30 bg-status-warn-bg px-3 py-2">
            <p className="text-xs font-semibold text-status-warn">{t(MSG.openQuestions)}</p>
            <ul className="mt-1 flex flex-col gap-1" data-i18n="user-content">
              {understanding.openQuestions.map((question) => (
                <li key={question} className="text-sm leading-6 text-ink">• {question}</li>
              ))}
            </ul>
          </div>
        )}

        {understanding.notes.length > 0 && (
          <div className="mt-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-muted">{t(MSG.notes)}</p>
            <ul className="mt-1 flex flex-col gap-1" data-i18n="user-content">
              {understanding.notes.map((note) => (
                <li key={note} className="text-sm leading-6 text-muted">• {note}</li>
              ))}
            </ul>
          </div>
        )}

        {understanding.approvals.length > 0 && (
          <p className="mt-4 text-sm leading-6 text-muted">
            {t(MSG.approvals, { steps: understanding.approvals.join("; ") })}
          </p>
        )}
      </article>

      <article className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]">
        <header className="flex items-center gap-2">
          <ListChecks className="h-4 w-4 text-accent" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-ink">{t(MSG.steps)}</h2>
          <span className="ml-auto text-xs text-muted">{t(MSG.stepCount, { count: steps.length })}</span>
        </header>
        {steps.length === 0 ? (
          <div className="mt-3">
            <EmptyState
              title={t(MSG.noSteps)}
              hint={t(MSG.noStepsHint)}
            />
          </div>
        ) : (
          <ol className="mt-3 flex flex-col gap-2">
            {steps.map((step, index) => <TeachStepItem key={step.id} step={step} index={index} />)}
          </ol>
        )}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Button variant="ghost" onClick={onOpenForm} disabled={!draft}>
            <SlidersHorizontal className="h-4 w-4" aria-hidden="true" /> {t(MSG.details)}
          </Button>
          <Button onClick={onRunTrial} disabled={!draft || trialRunning || steps.length === 0}>
            <FlaskConical className="h-4 w-4" aria-hidden="true" /> {t(MSG.trial)}
          </Button>
          {trialRunning && <Spinner label={t(MSG.trialRunning)} />}
        </div>
        <p className="mt-2 text-xs leading-5 text-muted">
          {t(MSG.detailsHint)}
        </p>
      </article>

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
        {readiness.reason !== "" && (
          <p className="mt-3 text-xs leading-5 text-muted" data-testid="teach-readiness-reason">
            {readiness.reason}
          </p>
        )}
      </article>
    </section>
  );
}
