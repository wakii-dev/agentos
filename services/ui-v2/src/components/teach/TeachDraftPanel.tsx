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
import type { TeachDraft, TeachTrialVerdict } from "@/lib/teachApi";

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
    // (`lg:overflow-y-auto`). Khung này KHÔNG được là chủ cuộn thứ hai: là flex
    // child với `min-h-0` + `overflow-y-auto` bên trong một cột flex đang cuộn,
    // nó co về **clientHeight = 0** (đo thật: `scrollHeight` 1466 / `clientHeight`
    // 0 ở 1440×900) nên mọi thứ bên trong — kể cả nút "Chạy thử" — nằm ngoài hộp
    // cắt: trông thấy nhưng `elementFromPoint` trả `null`, tức người dùng KHÔNG
    // bấm được. E2E `e2e/teach.spec.ts` ("chạy thử ⇒ có phán quyết") là test đỏ
    // khi bỏ bản sửa này.
    <section className="flex flex-col gap-4" aria-label="Bản nháp quy trình">
      <article className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]">
        <header className="flex items-center gap-2">
          <ClipboardList className="h-4 w-4 text-accent" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-ink">Hệ thống hiểu việc của bạn</h2>
        </header>
        {understanding.summary === "" ? (
          <p className="mt-3 text-sm leading-6 text-muted">
            Chưa có gì — hãy mô tả việc bên trái hoặc kéo một file mẫu vào.
          </p>
        ) : (
          <p className="mt-3 text-sm leading-6 text-ink">{understanding.summary}</p>
        )}

        {understanding.dataSources.length > 0 && (
          <dl className="mt-4 flex flex-col gap-2">
            <dt className="text-xs font-semibold uppercase tracking-wide text-muted">Dữ liệu dùng tới</dt>
            {understanding.dataSources.map((source) => (
              <dd key={`${source.name}-${source.description}`} className="text-sm leading-6 text-ink">
                <span className="font-medium">{source.name || "Nguồn chưa đặt tên"}</span>
                {source.description && <span className="text-muted"> — {source.description}</span>}
              </dd>
            ))}
          </dl>
        )}

        {understanding.rules.length > 0 && (
          <div className="mt-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-muted">Quy tắc đã ghi nhận</p>
            <ul className="mt-1 flex flex-col gap-1">
              {understanding.rules.map((rule) => (
                <li key={rule} className="text-sm leading-6 text-ink">• {rule}</li>
              ))}
            </ul>
          </div>
        )}

        {understanding.openQuestions.length > 0 && (
          <div className="mt-4 rounded-xl border border-status-warn/30 bg-status-warn-bg px-3 py-2">
            <p className="text-xs font-semibold text-status-warn">Còn thiếu thông tin</p>
            <ul className="mt-1 flex flex-col gap-1">
              {understanding.openQuestions.map((question) => (
                <li key={question} className="text-sm leading-6 text-ink">• {question}</li>
              ))}
            </ul>
          </div>
        )}

        {understanding.notes.length > 0 && (
          <div className="mt-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-muted">Ghi chú của hệ thống</p>
            <ul className="mt-1 flex flex-col gap-1">
              {understanding.notes.map((note) => (
                <li key={note} className="text-sm leading-6 text-muted">• {note}</li>
              ))}
            </ul>
          </div>
        )}

        {understanding.approvals.length > 0 && (
          <p className="mt-4 text-sm leading-6 text-muted">
            Có bước cần người duyệt: {understanding.approvals.join("; ")}.
          </p>
        )}
      </article>

      <article className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]">
        <header className="flex items-center gap-2">
          <ListChecks className="h-4 w-4 text-accent" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-ink">Các bước sẽ làm</h2>
          <span className="ml-auto text-xs text-muted">{steps.length} bước</span>
        </header>
        {steps.length === 0 ? (
          <div className="mt-3">
            <EmptyState
              title="Chưa dựng được bước nào"
              hint="Mô tả thêm hoặc kéo file mẫu vào — hệ thống sẽ đề xuất các bước để bạn xem lại."
            />
          </div>
        ) : (
          <ol className="mt-3 flex flex-col gap-2">
            {steps.map((step, index) => (
              <li key={step.id} className="rounded-xl border border-line bg-card-2 px-3 py-2">
                <div className="flex items-center gap-2">
                  <span className="grid h-6 w-6 shrink-0 place-items-center rounded-lg bg-accent/10 text-xs font-semibold text-accent">
                    {index + 1}
                  </span>
                  <h3 className="min-w-0 truncate text-sm font-medium text-ink">
                    {step.name || "Bước chưa đặt tên"}
                  </h3>
                  <Badge className="ml-auto shrink-0 bg-line-soft text-muted">{step.kindLabel}</Badge>
                </div>
                {step.mission && <p className="mt-1 text-xs leading-5 text-muted">{step.mission}</p>}
                {step.sources.length > 0 && (
                  <p className="mt-1 text-xs text-muted">Đọc từ: {step.sources.join(", ")}</p>
                )}
                {step.system && (
                  <p className="mt-1 text-xs text-muted" data-step-system={step.system.effects}>
                    Hệ thống: <span className="text-ink">{step.system.label}</span>
                    {" · "}{step.system.effectsLabel}
                  </p>
                )}
                {step.body && step.body.length > 0 && (
                  // Thân bước lặp chạy BÊN TRONG map (S2-H) — không phải một bước cấp trên riêng.
                  <ol className="mt-2 flex flex-col gap-1 border-l-2 border-line pl-3" aria-label={`Bước bên trong “${step.name}”`}>
                    {step.body.map((inner) => (
                      <li key={inner.id} className="text-xs leading-5 text-ink" data-testid="map-body-step">
                        <span className="font-medium">{inner.name || "Bước chưa đặt tên"}</span>
                        <span className="text-muted"> · {inner.kindLabel}</span>
                        {inner.mission && <span className="block text-muted">{inner.mission}</span>}
                      </li>
                    ))}
                  </ol>
                )}
              </li>
            ))}
          </ol>
        )}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Button variant="ghost" onClick={onOpenForm} disabled={!draft}>
            <SlidersHorizontal className="h-4 w-4" aria-hidden="true" /> Xem chi tiết
          </Button>
          <Button onClick={onRunTrial} disabled={!draft || trialRunning || steps.length === 0}>
            <FlaskConical className="h-4 w-4" aria-hidden="true" /> Chạy thử
          </Button>
          {trialRunning && <Spinner label="Đang chạy thử…" />}
        </div>
        <p className="mt-2 text-xs leading-5 text-muted">
          “Xem chi tiết” mở biểu mẫu từng bước trên cùng bản nháp này — sửa ở đó, hội thoại thấy ngay.
        </p>
      </article>

      <article className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]">
        <header className="flex items-center gap-2">
          <FlaskConical className="h-4 w-4 text-accent" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-ink">Kết quả chạy thử</h2>
          {verdict && (
            <Badge className={`ml-auto ${TRIAL_ROW_TONE[verdict.status] ?? "bg-line-soft text-muted"}`}>
              {verdict.label}
            </Badge>
          )}
        </header>
        {trialError && <div className="mt-3"><ErrorNote message={trialError} /></div>}
        {!verdict && !trialError && (
          <p className="mt-3 text-sm leading-6 text-muted">Chưa chạy thử lần nào.</p>
        )}
        {verdict && trialStale && (
          <p className="mt-3 rounded-xl bg-status-warn-bg px-3 py-2 text-sm leading-6 text-status-warn">
            Bản nháp đã thay đổi sau lần chạy thử này — hãy chạy lại để chắc chắn.
          </p>
        )}
        {verdict && verdict.rows.length > 0 && (
          <ul className="mt-3 flex flex-col gap-2">
            {verdict.rows.map((row) => (
              <li key={row.id} className="rounded-xl border border-line bg-card-2 px-3 py-2">
                <div className="flex items-center gap-2">
                  <h3 className="min-w-0 truncate text-sm font-medium text-ink">{row.name}</h3>
                  <Badge className={`ml-auto shrink-0 ${TRIAL_ROW_TONE[row.status] ?? "bg-line-soft text-muted"}`}>
                    {row.statusLabel}
                  </Badge>
                </div>
                {row.note && <p className="mt-1 text-xs leading-5 text-muted">{row.note}</p>}
              </li>
            ))}
          </ul>
        )}
        {verdict && verdict.blocking.length > 0 && (
          <ul className="mt-3 flex flex-col gap-1">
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
