/**
 * Kích hoạt quy trình vừa dạy (spec v3-teach-byot O-1 · O-7).
 *
 * Luật cứng: **không kích hoạt được khi chưa chọn nhân viên số phụ trách.** Một
 * quy trình vô chủ là quy trình không ai kiểm soát được quyền chạy và không có
 * người duyệt (O-3/O-4) — nên nút bị khoá và nói rõ lý do, chứ không kích hoạt
 * rồi gán chủ sau. Backend `POST /teach/{id}/activate` chặn lần hai (fail-loud ở
 * cả hai phía — rules §8.5).
 *
 * PRESENTATIONAL: danh sách ứng viên + trạng thái đến từ prop; bấm kích hoạt gọi
 * callback của trang. Lịch chạy là DỮ LIỆU (R-12): `SchedulePicker` dùng chung
 * (`components/wizard/schedule/`) — cron 5 trường + múi giờ, gửi nguyên cron khi kích hoạt.
 *
 * KHÔNG `useState` (TD-0583, rules §3.4 INV-1): tên, lịch và nhân viên số phụ trách
 * là `state.form` của `teachReducer` — CÙNG field mà bước 4 của biểu mẫu dự phòng
 * sửa — nên chọn ở bề mặt này thì bề mặt kia thấy, và tên gợi ý từ bản nháp tới
 * qua `HYDRATE` (`hydratedForm`) chứ không qua một bản sao đồng bộ tay ở đây.
 *
 * #1585: kích hoạt bị giữ ở "đã kiểm" vì thiếu kết nối của chủ sở hữu (`state.held`) ⇒
 * nút kích hoạt nhường chỗ cho `TeachHeldActivation` (khung kết nối + "Phát hành") để không
 * tạo quy trình thứ hai.
 */
import { Rocket } from "lucide-react";
import { Button, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { SchedulePicker } from "@/components/wizard/schedule/SchedulePicker";
import { DEFAULT_SCHEDULE } from "@/components/wizard/schedule/scheduleModel";
import { TeachNotifyRecipients } from "@/components/teach/TeachNotifyRecipients";
import { TeachOwnerPicker } from "@/components/teach/TeachOwnerPicker";
import { TeachHeldActivation } from "@/components/teach/TeachHeldActivation";
import type { HeldActivation } from "@/lib/teachActivationApi";
import type { TeachFormPatch, TeachFormState } from "@/components/teach/teachReducer";
import type { OwnerCandidates } from "@/components/wizard/ownerCandidates";

/** Chỗ import cũ (wizard bước 4) vẫn dùng được — component nay sống ở file riêng. */
export { TeachOwnerPicker, type TeachOwnerPickerProps } from "@/components/teach/TeachOwnerPicker";

/** Field của `state.form` mà bảng kích hoạt đọc — chỉ đọc, ghi qua `onFormChange`. */
export type TeachActivateForm = Pick<
  TeachFormState, "name" | "scheduleMode" | "scheduleFreq" | "scheduleTime" | "workerId"
> & Partial<Pick<TeachFormState, "notifyExtras" | "schedule">>;

export interface TeachActivatePanelProps {
  /** `state.form` của `teachReducer` — tên gợi ý từ bản nháp đã nằm sẵn trong đó. */
  form: TeachActivateForm;
  /** Ghi một lần sửa về reducer (`FORM_CHANGED`) — writer duy nhất. */
  onFormChange: (patch: TeachFormPatch) => void;
  owners: OwnerCandidates;
  /** Bản nháp có bước gửi tin (notify)? `false` ⇒ ẩn mục người nhận; không truyền ⇒ hiện. */
  hasNotifyStep?: boolean;
  /** Chưa đủ điều kiện kích hoạt (chưa chạy thử, bản nháp đổi…). */
  blockedReason: string;
  /** Lần lưu bản nháp (danh sách / người nhận / múi giờ) bị từ chối — chữ tiếng Việt. */
  formSaveError?: string | null;
  activating: boolean;
  activateError: string | null;
  /** Mặc định ngày tương đối của bản nháp (`draftRelativeDefaults`) — xem trước lịch giải chúng. */
  previewInputs?: Record<string, unknown>;
  /** Quy trình đã lưu ở `tested`, chờ gắn kết nối (#1585) ⇒ khung kết nối + nút Phát hành. */
  held?: HeldActivation | null;
  onPublishHeld?: () => void;
  onActivate: (input: {
    worker_id: string;
    workflow_name: string;
    schedule_mode: "manual" | "auto";
    schedule?: string;
    timezone?: string;
  }) => void;
}

/** `id` của dòng "vì sao chưa kích hoạt được" — nút trỏ tới nó (`aria-describedby`). */
const BLOCKED_REASON_ID = "teach-activate-blocked-reason";

export function TeachActivatePanel({
  form, onFormChange, owners, hasNotifyStep, blockedReason, formSaveError, activating, activateError, onActivate,
  previewInputs, held = null, onPublishHeld,
}: TeachActivatePanelProps) {
  const { name, scheduleMode: mode, workerId } = form;
  const schedule = form.schedule ?? DEFAULT_SCHEDULE;

  const nameReady = name.trim() !== "";
  const ownerReady = workerId !== "";
  const canActivate = nameReady && ownerReady && blockedReason === "" && !activating;
  const showBlocked = !canActivate && !activating;

  const activateControls = (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          disabled={!canActivate}
          aria-describedby={showBlocked ? BLOCKED_REASON_ID : undefined}
          onClick={() =>
            onActivate({
              worker_id: workerId,
              workflow_name: name.trim(),
              schedule_mode: mode,
              // Cron 5 trường được `parse_schedule` nhận nguyên văn; múi giờ đi cùng (R-12, B-2).
              ...(mode === "auto" ? { schedule: schedule.cron.trim(), timezone: schedule.timezone } : {}),
            })
          }
        >
          <Rocket className="h-4 w-4" aria-hidden="true" /> Kích hoạt quy trình
        </Button>
        {activating && <Spinner label="Đang kích hoạt…" />}
      </div>
      {showBlocked && (
        <p id={BLOCKED_REASON_ID} className="text-xs leading-5 text-muted" data-testid="teach-activate-blocked">
          {!nameReady
            ? "Hãy đặt tên cho quy trình."
            : !ownerReady
              ? "Hãy chọn nhân viên số phụ trách quy trình này."
              : blockedReason}
        </p>
      )}
    </>
  );

  return (
    <section className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]" aria-label="Kích hoạt quy trình">
      <header className="flex items-center gap-2">
        <Rocket className="h-4 w-4 text-accent" aria-hidden="true" />
        <h2 className="text-sm font-semibold text-ink">Kích hoạt</h2>
      </header>

      <div className="mt-4 flex flex-col gap-4">
        <Field id="teach-wf-name" label="Tên quy trình">
          <TextInput
            id="teach-wf-name"
            value={name}
            onChange={(event) => onFormChange({ name: event.target.value })}
            placeholder="VD: Đối soát sổ phụ MB hằng ngày"
          />
        </Field>

        <TeachOwnerPicker
          owners={owners}
          value={workerId}
          onChange={(next) => onFormChange({ workerId: next })}
        />

        <fieldset className="flex flex-col gap-2">
          <legend className="text-sm font-medium text-ink">Khi nào chạy?</legend>
          {([
            { value: "manual", label: "Tôi tự bấm chạy khi cần" },
            { value: "auto", label: "Tự chạy theo lịch" },
          ] as const).map((option) => (
            <label key={option.value} className="flex cursor-pointer items-center gap-2 text-sm text-ink">
              <input type="radio" name="teach-schedule-mode" checked={mode === option.value}
                onChange={() => onFormChange({ scheduleMode: option.value })} className="accent-accent" />
              {option.label}
            </label>
          ))}
          {/* Lịch là dữ liệu (R-12): MỘT bộ chọn cron + múi giờ dùng chung (components/wizard/schedule). */}
          {mode === "auto" && (
            <SchedulePicker idPrefix="teach-schedule" value={schedule} defaultInputs={previewInputs}
              onChange={(next) => onFormChange({ schedule: next })} />
          )}
        </fieldset>

        {hasNotifyStep !== false && (
          <TeachNotifyRecipients
            extras={form.notifyExtras ?? []}
            onChange={(next) => onFormChange({ notifyExtras: next })}
          />
        )}

        {formSaveError && <ErrorNote message={formSaveError} />}
        {activateError && <ErrorNote message={activateError} />}

        {held ? (
          <TeachHeldActivation held={held} publishing={activating} onPublish={() => onPublishHeld?.()} />
        ) : activateControls}
      </div>
    </section>
  );
}
