/**
 * Một bước trong "Các bước sẽ làm" (khung bản nháp Dạy việc). PRESENTATIONAL — mọi thứ đã
 * được chiếu sẵn ở `teachDraftModel` / `teachPendingModel`, ở đây chỉ hiển thị.
 *
 * Bước CHỜ (teach-compose-v2 R-5, D-6): hiện ngay tại chỗ của nó trong luồng, kèm lý do và câu
 * hỏi gắn với nó (R-9). Người dạy trả lời TRONG HỘI THOẠI — nút "Trả lời trong hội thoại" chỉ
 * đưa con trỏ về ô nhập; KHÔNG có trình sửa thao tác ở đây (INV-2, ADR no-opchain).
 */
import { Badge, Button } from "@/components/ui";
import type { TeachStepView } from "@/components/teach/teachDraftModel";

/** Id ô nhập hội thoại (`TeachChatPanel`) — đích của nút trả lời. */
const CHAT_INPUT_ID = "teach-message";

const DRY_RUN_TONE: Record<string, string> = {
  pass: "text-status-ok",
  fail: "text-status-err",
  no_rows: "text-status-warn",
  unknown: "text-status-warn",
};

function focusChat() {
  const input = document.getElementById(CHAT_INPUT_ID);
  if (input instanceof HTMLTextAreaElement || input instanceof HTMLInputElement) input.focus();
}

export function TeachStepItem({ step, index }: { step: TeachStepView; index: number }) {
  const pending = step.pending;
  const questions = step.questions ?? [];
  return (
    <li
      className={`rounded-xl border px-3 py-2 ${pending ? "border-status-warn/40 bg-status-warn-bg" : "border-line bg-card-2"}`}
      data-testid={pending ? "pending-step" : "draft-step"}
      data-pending-reason={pending?.reason || undefined}
    >
      <div className="flex items-center gap-2">
        <span className="grid h-6 w-6 shrink-0 place-items-center rounded-lg bg-accent/10 text-xs font-semibold text-accent">
          {index + 1}
        </span>
        <h3 className="min-w-0 truncate text-sm font-medium text-ink">
          {step.name || (pending ? "Bước chưa dựng được" : "Bước chưa đặt tên")}
        </h3>
        {pending ? (
          <Badge className="ml-auto shrink-0 bg-status-warn-bg text-status-warn">Đang chờ bạn trả lời</Badge>
        ) : (
          <Badge className="ml-auto shrink-0 bg-line-soft text-muted">{step.kindLabel}</Badge>
        )}
      </div>
      {pending && <p className="mt-1 text-xs leading-5 text-ink">{pending.reasonLabel}</p>}
      {pending?.quote && <p className="mt-1 text-xs leading-5 text-muted">Bạn đã nói: “{pending.quote}”</p>}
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
      {step.dryRun && (
        <p className={`mt-1 text-xs ${DRY_RUN_TONE[step.dryRun.status] ?? "text-muted"}`} data-testid="step-dry-run">
          {step.dryRun.label}
        </p>
      )}
      {questions.length > 0 && (
        <div className="mt-2">
          <p className="text-xs font-semibold text-status-warn">Câu hỏi cho bước này</p>
          <ul className="mt-1 flex flex-col gap-1" data-testid="step-questions">
            {questions.map((question) => (
              <li key={question} className="text-xs leading-5 text-ink">• {question}</li>
            ))}
          </ul>
          <Button variant="ghost" className="mt-1 px-2 py-1 text-xs" onClick={focusChat}>
            Trả lời trong hội thoại
          </Button>
        </div>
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
  );
}
