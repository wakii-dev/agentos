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
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  notBuilt: { id: "teach.step-item.not-built", defaultMessage: "Bước chưa dựng được", description: "Tên thay thế cho bước đang chờ chưa dựng được" },
  unnamed: { id: "teach.step-item.unnamed", defaultMessage: "Bước chưa đặt tên", description: "Tên thay thế khi bước chưa có tên" },
  waiting: { id: "teach.step-item.waiting", defaultMessage: "Đang chờ bạn trả lời", description: "Nhãn bước đang chờ người dạy trả lời" },
  youSaid: { id: "teach.step-item.you-said", defaultMessage: "Bạn đã nói: “{quote}”", description: "Trích lời người dạy gắn với bước chờ" },
  readsFrom: { id: "teach.step-item.reads-from", defaultMessage: "Đọc từ: {sources}", description: "Nguồn dữ liệu của bước" },
  system: { id: "teach.step-item.system", defaultMessage: "Hệ thống: <x>{label}</x>", description: "Hệ thống bước làm việc trên; thẻ <x> tô đậm tên hệ thống" },
  questions: { id: "teach.step-item.questions", defaultMessage: "Câu hỏi cho bước này", description: "Tiêu đề câu hỏi gắn với bước" },
  answerInChat: { id: "teach.step-item.answer-in-chat", defaultMessage: "Trả lời trong hội thoại", description: "Nút đưa con trỏ về ô hội thoại để trả lời" },
  onDevice: { id: "teach.step-item.on-device", defaultMessage: "Trên máy", description: "Nhãn bước làm trên máy của người dạy (mở trang web, tải file / gửi biểu mẫu)" },
  rules: { id: "teach.step-item.rules", defaultMessage: "Quy tắc xử lý", description: "Tiêu đề các câu quy tắc xử lý của một bước" },
  innerSteps: { id: "teach.step-item.inner-steps", defaultMessage: "Bước bên trong “{name}”", description: "Nhãn danh sách bước bên trong bước lặp; {name} = tên bước lặp" },
});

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

export interface TeachStepItemProps {
  step: TeachStepView;
  index: number;
  /** Câu quy tắc xử lý của CHÍNH bước này (`draftRuleSteps` khớp theo id thẻ) — rỗng ⇒ không hiện. */
  rules?: string[];
  /** Bước làm trên máy người dạy (thẻ có thao tác ghi từ bản ghi) ⇒ nhãn "Trên máy". */
  onDevice?: boolean;
}

export function TeachStepItem({ step, index, rules = [], onDevice = false }: TeachStepItemProps) {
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
        <h3 className="min-w-0 truncate text-sm font-medium text-ink" data-i18n="user-content">
          {step.name || t(pending ? MSG.notBuilt : MSG.unnamed)}
        </h3>
        <span className="ml-auto flex shrink-0 items-center gap-1.5">
          {onDevice && <Badge className="bg-accent/10 text-accent" data-testid="step-on-device">{t(MSG.onDevice)}</Badge>}
          {pending ? (
            <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.waiting)}</Badge>
          ) : (
            <Badge className="bg-line-soft text-muted">{step.kindLabel}</Badge>
          )}
        </span>
      </div>
      {pending && <p className="mt-1 text-xs leading-5 text-ink">{pending.reasonLabel}</p>}
      {pending?.quote && <p className="mt-1 text-xs leading-5 text-muted">{t(MSG.youSaid, { quote: pending.quote })}</p>}
      {step.mission && <p className="mt-1 text-xs leading-5 text-muted" data-i18n="user-content">{step.mission}</p>}
      {step.sources.length > 0 && (
        <p className="mt-1 text-xs text-muted">{t(MSG.readsFrom, { sources: step.sources.join(", ") })}</p>
      )}
      {step.system && (
        <p className="mt-1 text-xs text-muted" data-step-system={step.system.effects}>
          {tNode(MSG.system, { label: step.system.label, x: (chunks) => <span className="text-ink">{chunks}</span> })}
          {" · "}{step.system.effectsLabel}
        </p>
      )}
      {step.dryRun && (
        <p className={`mt-1 text-xs ${DRY_RUN_TONE[step.dryRun.status] ?? "text-muted"}`} data-testid="step-dry-run">
          {step.dryRun.label}
        </p>
      )}
      {rules.length > 0 && (
        <div className="mt-2">
          <p className="text-xs font-semibold text-muted">{t(MSG.rules)}</p>
          <ul className="mt-1 flex flex-col gap-1" data-testid="step-rules" data-i18n="user-content">
            {rules.map((sentence, i) => (
              <li key={`${i}-${sentence}`} className="text-xs leading-5 text-ink">• {sentence}</li>
            ))}
          </ul>
        </div>
      )}
      {questions.length > 0 && (
        <div className="mt-2">
          <p className="text-xs font-semibold text-status-warn">{t(MSG.questions)}</p>
          <ul className="mt-1 flex flex-col gap-1" data-testid="step-questions" data-i18n="user-content">
            {questions.map((question) => (
              <li key={question} className="text-xs leading-5 text-ink">• {question}</li>
            ))}
          </ul>
          <Button variant="ghost" className="mt-1 px-2 py-1 text-xs" onClick={focusChat}>
            {t(MSG.answerInChat)}
          </Button>
        </div>
      )}
      {step.body && step.body.length > 0 && (
        // Thân bước lặp chạy BÊN TRONG map (S2-H) — không phải một bước cấp trên riêng.
        <ol className="mt-2 flex flex-col gap-1 border-l-2 border-line pl-3" aria-label={t(MSG.innerSteps, { name: step.name })}>
          {step.body.map((inner) => (
            <li key={inner.id} className="text-xs leading-5 text-ink" data-testid="map-body-step">
              <span className="font-medium" data-i18n="user-content">{inner.name || t(MSG.unnamed)}</span>
              <span className="text-muted"> · {inner.kindLabel}</span>
              {inner.mission && <span className="block text-muted" data-i18n="user-content">{inner.mission}</span>}
            </li>
          ))}
        </ol>
      )}
    </li>
  );
}
