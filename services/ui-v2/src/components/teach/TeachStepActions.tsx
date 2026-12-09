/**
 * Thanh dưới cố định của cột phải trang Dạy việc (spec `ui-ux-polish-wave-2` R-A4): MỘT nút "việc tiếp
 * theo" của bước đang mở + đúng MỘT dòng lý do khi bị khoá.
 *
 *   ① "Tiếp: Các bước" · ② "Chạy thử" · ③ chưa đạt ⇒ "Chạy thử lại"/"Chạy thử", đạt ⇒ "Tiếp: Kích hoạt" ·
 *   ④ "Kích hoạt quy trình".
 *
 * Lý do khoá tính MỘT chỗ: ④ = `activationBlockReason` (thiếu tên → thiếu người phụ trách → cổng
 * `activationReadiness`), ②/③ = `activationReadiness.reason`. Một lúc chỉ một phần tử lý do hiện
 * (`teach-activate-blocked` ở ④, `teach-readiness-reason` ở ②/③) và nút trỏ tới nó bằng `aria-describedby`.
 * PRESENTATIONAL: không state, không gọi API.
 */
import type { ReactNode } from "react";
import { FlaskConical, Rocket } from "lucide-react";
import { Button, Spinner } from "@/components/ui";
import { activationReadiness, draftSteps } from "@/components/teach/teachDraftModel";
import { activationBlockReason, type TeachActivateForm } from "@/components/teach/TeachActivatePanel";
import type { TeachStepId } from "@/components/teach/teachStepModel";
import type { ActivateInput } from "@/components/teach/useTeachSession";
import type { TeachDraft, TeachTrialVerdict } from "@/lib/teachApi";
import { defineMessages, t } from "@/lib/i18n";

/** `id` của dòng lý do — nút trỏ tới nó (`aria-describedby`). */
const REASON_ID = "teach-step-reason";

const MSG = defineMessages({
  nextSteps: { id: "teach.draft-steps.next-steps", defaultMessage: "Tiếp: Các bước", description: "Nút thanh dưới ở bước ①: sang bước ② Các bước" },
  nextActivate: { id: "teach.draft-steps.next-activate", defaultMessage: "Tiếp: Kích hoạt", description: "Nút thanh dưới ở bước ③ khi chạy thử đạt: sang bước ④ Kích hoạt" },
  trial: { id: "teach.draft-panel.trial", defaultMessage: "Chạy thử", description: "Nút chạy thử bản nháp" },
  trialAgain: { id: "teach.draft-steps.trial-again", defaultMessage: "Chạy thử lại", description: "Nút chạy thử lại khi kết quả chạy thử chưa đạt" },
  trialRunning: { id: "teach.draft-panel.trial-running", defaultMessage: "Đang chạy thử…", description: "Spinner khi đang chạy thử" },
  activate: { id: "teach.draft-steps.activate", defaultMessage: "Kích hoạt quy trình", description: "Nút kích hoạt quy trình ở thanh dưới của bước ④" },
  activating: { id: "teach.activate-panel.activating", defaultMessage: "Đang kích hoạt…", description: "Spinner khi đang kích hoạt" },
});

export interface TeachStepActionsProps {
  step: TeachStepId;
  draft: TeachDraft | null;
  trial: TeachTrialVerdict | null;
  trialStale: boolean;
  trialRunning: boolean;
  activating: boolean;
  /** `state.form` — chỉ đọc (tên + người phụ trách + lịch để dựng payload kích hoạt). */
  form: TeachActivateForm;
  /** Mở một bước (trạng thái hiển thị tạm của trang). */
  onGo: (step: TeachStepId) => void;
  onRunTrial: () => void;
  onActivate: (input: ActivateInput) => void;
}

export function TeachStepActions({
  step, draft, trial, trialStale, trialRunning, activating, form, onGo, onRunTrial, onActivate,
}: TeachStepActionsProps) {
  const readiness = activationReadiness({ draft, trial, trialStale });
  const gate = readiness.ready ? "" : readiness.reason;
  const cannotRunTrial = !draft || trialRunning || draftSteps(draft).length === 0;

  let button: ReactNode;
  let reason = "";
  let reasonId: string | undefined;
  let busy: string | null = null;

  if (step === "understand") {
    button = <Button onClick={() => onGo("steps")}>{t(MSG.nextSteps)}</Button>;
  } else if (step === "activate") {
    const block = activationBlockReason(form, gate);
    reason = activating ? "" : block;
    const schedule = form.schedule;
    button = (
      <Button
        disabled={block !== "" || activating}
        aria-describedby={reason !== "" ? REASON_ID : undefined}
        onClick={() => onActivate({
          worker_id: form.workerId,
          workflow_name: form.name.trim(),
          schedule_mode: form.scheduleMode,
          // Cron 5 trường được `parse_schedule` nhận nguyên văn; múi giờ đi cùng (R-12, B-2).
          ...(form.scheduleMode === "auto" && schedule ? { schedule: schedule.cron.trim(), timezone: schedule.timezone } : {}),
        })}
      >
        <Rocket className="h-4 w-4" aria-hidden="true" /> {t(MSG.activate)}
      </Button>
    );
    busy = activating ? t(MSG.activating) : null;
  } else {
    reason = readiness.reason;
    const describedBy = reason !== "" ? REASON_ID : undefined;
    if (step === "trial" && readiness.ready) {
      button = <Button onClick={() => onGo("activate")} aria-describedby={describedBy}>{t(MSG.nextActivate)}</Button>;
    } else {
      button = (
        <Button
          disabled={cannotRunTrial}
          aria-describedby={describedBy}
          onClick={() => { onRunTrial(); onGo("trial"); }}
        >
          <FlaskConical className="h-4 w-4" aria-hidden="true" /> {t(step === "trial" && trial ? MSG.trialAgain : MSG.trial)}
        </Button>
      );
    }
    busy = trialRunning ? t(MSG.trialRunning) : null;
  }
  if (reason !== "") reasonId = REASON_ID;

  return (
    <div className="flex shrink-0 flex-col gap-2 border-t border-line pt-3" data-testid="teach-step-actions">
      <div className="flex flex-wrap items-center gap-3">
        {button}
        {busy && <Spinner label={busy} />}
      </div>
      {reasonId && (
        <p
          id={reasonId}
          className="text-xs leading-5 text-muted"
          data-testid={step === "activate" ? "teach-activate-blocked" : "teach-readiness-reason"}
        >
          {reason}
        </p>
      )}
    </div>
  );
}