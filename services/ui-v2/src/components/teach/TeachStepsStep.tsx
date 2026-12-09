/**
 * Bước ② "Các bước" của cột phải trang Dạy việc (spec `ui-ux-polish-wave-2` R-A2): bài "Dạy từng bước"
 * (chỉ phiên có bài dạy), danh sách bước — mỗi bước kèm câu quy tắc xử lý của chính nó (`draftRuleSteps`,
 * thao tác hệ thống SẼ chạy; khác "quy tắc đã ghi nhận" ở bước ① là điều người dạy NÓI), khung bước làm
 * trên máy, quy tắc chưa biểu diễn được, và nút "Xem chi tiết". Chỉ đọc + các thao tác sẵn có của từng
 * khung; không thêm bề mặt sửa thao tác (INV-2).
 */
import type { Dispatch } from "react";
import { ListChecks, SlidersHorizontal } from "lucide-react";
import { Button, EmptyState } from "@/components/ui";
import { draftSteps } from "@/components/teach/teachDraftModel";
import { draftRuleGaps, draftRuleSteps } from "@/components/teach/teachRulesModel";
import { deviceCardIds } from "@/components/teach/teachStepModel";
import { TeachDeviceStepsPanel } from "@/components/teach/TeachDeviceStepsPanel";
import { TeachLessonPanel } from "@/components/teach/TeachLessonPanel";
import { TeachStepItem } from "@/components/teach/TeachStepItem";
import type { TeachAction, TeachState } from "@/components/teach/teachReducer";
import type { UseTeachDeviceSteps } from "@/components/teach/useTeachDeviceSteps";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  steps: { id: "teach.draft-panel.steps", defaultMessage: "Các bước sẽ làm", description: "Tiêu đề thẻ các bước" },
  stepCount: { id: "teach.draft-panel.step-count", defaultMessage: "{count, plural, other {# bước}}", description: "Số bước của bản nháp" },
  noSteps: { id: "teach.draft-panel.no-steps", defaultMessage: "Chưa dựng được bước nào", description: "Tiêu đề trạng thái rỗng khi chưa có bước" },
  noStepsHint: { id: "teach.draft-panel.no-steps-hint", defaultMessage: "Mô tả thêm hoặc kéo file mẫu vào — hệ thống sẽ đề xuất các bước để bạn xem lại.", description: "Gợi ý trạng thái rỗng khi chưa có bước" },
  details: { id: "teach.draft-panel.details", defaultMessage: "Xem chi tiết", description: "Nút mở biểu mẫu chi tiết từng bước" },
  detailsHint: { id: "teach.draft-panel.details-hint", defaultMessage: "“Xem chi tiết” mở biểu mẫu từng bước trên cùng bản nháp này — sửa ở đó, hội thoại thấy ngay.", description: "Giải thích nút Xem chi tiết" },
  rulesIntro: { id: "teach.rules-panel.intro", defaultMessage: "Hệ thống làm đúng các quy tắc dưới đây mỗi lần chạy. Muốn đổi, hãy nói ở khung hội thoại (ví dụ “bỏ các dòng có số tiền bằng 0”).", description: "Giải thích: sửa quy tắc bằng hội thoại" },
  gaps: { id: "teach.rules-panel.gaps", defaultMessage: "Quy tắc chưa biểu diễn được", description: "Tiêu đề danh sách quy tắc hệ thống chưa biểu diễn được" },
  gapStep: { id: "teach.rules-panel.gap-step", defaultMessage: " — bước “{name}”", description: "Hậu tố: quy tắc thuộc bước {name} (giữ dấu cách đầu)" },
  gapTag: { id: "teach.rules-panel.gap-tag", defaultMessage: " · chưa biểu diễn được", description: "Hậu tố đánh dấu quy tắc chưa biểu diễn được (giữ dấu cách đầu)" },
  gapsHint: { id: "teach.rules-panel.gaps-hint", defaultMessage: "Hệ thống chưa làm được các quy tắc này — nói lại cụ thể hơn ở khung hội thoại (cột nào, điều kiện gì).", description: "Gợi ý cách xử lý quy tắc chưa biểu diễn được" },
});

export interface TeachStepsStepProps {
  state: TeachState;
  dispatch: Dispatch<TeachAction>;
  /** Gửi một câu vào hội thoại (bài dạy từng bước). */
  onSay: (text: string) => void;
  deviceActions: UseTeachDeviceSteps;
  /** Mở biểu mẫu dự phòng (wizard) trên cùng phiên. */
  onOpenForm: () => void;
  sessionId: string | null;
}

export function TeachStepsStep({ state, dispatch, onSay, deviceActions, onOpenForm, sessionId }: TeachStepsStepProps) {
  const { draft } = state;
  const steps = draftSteps(draft);
  const rules = new Map(draftRuleSteps(draft).map((item) => [item.stepId, item.sentences]));
  const onDevice = deviceCardIds(draft);
  const gaps = draftRuleGaps(draft);
  return (
    <div className="flex flex-col gap-4">
      {/* Dạy từng bước (teach-compose-v2): chỉ phiên dạy theo vòng mới có bài dạy — phiên khác server
          trả 404 ⇒ khung tự ẩn. State nằm trong teachReducer (INV-1). */}
      <TeachLessonPanel
        sessionId={sessionId}
        lesson={state.lesson}
        dispatch={dispatch}
        onSay={onSay}
        chatBusy={state.sending}
      />
      <article className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]">
        <header className="flex items-center gap-2">
          <ListChecks className="h-4 w-4 text-accent" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-ink">{t(MSG.steps)}</h2>
          <span className="ml-auto text-xs text-muted">{t(MSG.stepCount, { count: steps.length })}</span>
        </header>
        {steps.length === 0 ? (
          <div className="mt-3">
            <EmptyState title={t(MSG.noSteps)} hint={t(MSG.noStepsHint)} />
          </div>
        ) : (
          <>
            {rules.size > 0 && <p className="mt-2 text-xs leading-5 text-muted">{t(MSG.rulesIntro)}</p>}
            <ol className="mt-3 flex flex-col gap-2">
              {steps.map((step, index) => (
                <TeachStepItem
                  key={step.id}
                  step={step}
                  index={index}
                  rules={rules.get(step.id)}
                  onDevice={onDevice.has(step.id)}
                />
              ))}
            </ol>
          </>
        )}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Button variant="ghost" onClick={onOpenForm} disabled={!draft}>
            <SlidersHorizontal className="h-4 w-4" aria-hidden="true" /> {t(MSG.details)}
          </Button>
        </div>
        <p className="mt-2 text-xs leading-5 text-muted">{t(MSG.detailsHint)}</p>
      </article>

      <TeachDeviceStepsPanel state={state} actions={deviceActions} />

      {gaps.length > 0 && (
        <div className="rounded-xl border border-status-warn/30 bg-status-warn-bg px-3 py-2" data-testid="teach-rule-gaps">
          <p className="text-xs font-semibold text-status-warn">{t(MSG.gaps)}</p>
          <ul className="mt-1 flex flex-col gap-1">
            {gaps.map((gap) => (
              <li key={gap.key} className="text-sm leading-6 text-ink">
                <span data-i18n="user-content">• “{gap.sentence}”</span>{gap.stepName && <span className="text-muted">{t(MSG.gapStep, { name: gap.stepName })}</span>}
                <span className="text-muted">{t(MSG.gapTag)}</span>
              </li>
            ))}
          </ul>
          <p className="mt-1 text-xs leading-5 text-muted">{t(MSG.gapsHint)}</p>
        </div>
      )}
    </div>
  );
}