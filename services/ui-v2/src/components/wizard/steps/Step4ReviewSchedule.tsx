import { Card, Field, TextInput } from "@/components/ui";
import { WizardNav } from "@/components/wizard/WizardShell";
import { ScheduleControls } from "@/components/wizard/ScheduleControls";
import { TeachOwnerPicker } from "@/components/teach/TeachActivatePanel";
import type { ScheduleFreq } from "@/components/wizard/schedule";
import type { OwnerCandidates } from "@/components/wizard/ownerCandidates";
import type { WorkflowPresentation } from "@/lib/types";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  needName: { id: "teach.step4-review-schedule.need-name", defaultMessage: "Hãy đặt tên cho quy trình.", description: "Lý do khoá nút kích hoạt: chưa đặt tên" },
  needOwner: { id: "teach.step4-review-schedule.need-owner", defaultMessage: "Hãy chọn nhân viên số phụ trách quy trình này.", description: "Lý do khoá nút kích hoạt: chưa chọn nhân viên số phụ trách" },
  noBuild: { id: "teach.step4-review-schedule.no-build", defaultMessage: "Chưa có bản quy trình đã dựng. Quay lại bước 3 để kiểm tra.", description: "Chưa có bản quy trình đã dựng (lý do khoá + ô tóm tắt)" },
  intro: { id: "teach.step4-review-schedule.intro", defaultMessage: "Đặt tên, chọn người phụ trách và cách chạy rồi kích hoạt.", description: "Hướng dẫn đầu bước 4" },
  nameLabel: { id: "teach.step4-review-schedule.name-label", defaultMessage: "🏷️ Tên gọi nhớ cho quy trình", description: "Nhãn ô tên quy trình" },
  nameHint: { id: "teach.step4-review-schedule.name-hint", defaultMessage: "Giúp bạn tìm lại trong danh sách.", description: "Gợi ý dưới ô tên quy trình" },
  howRun: { id: "teach.step4-review-schedule.how-run", defaultMessage: "🕒 Bạn muốn chạy quy trình này thế nào?", description: "Tiêu đề thẻ chọn cách chạy/lịch" },
  summary: { id: "teach.step4-review-schedule.summary", defaultMessage: "Tóm tắt quy trình", description: "Tiêu đề thẻ tóm tắt quy trình" },
  steps: { id: "teach.step4-review-schedule.steps", defaultMessage: "Các bước sẽ làm", description: "Tiêu đề danh sách các bước của quy trình" },
  noSteps: { id: "teach.step4-review-schedule.no-steps", defaultMessage: "Chưa có mô tả bước xử lý. Quay lại bước 3 để kiểm tra.", description: "Khi quy trình chưa có mô tả bước" },
  loading: { id: "teach.step4-review-schedule.loading", defaultMessage: "Đang tải bản quy trình…", description: "Đang tải bản quy trình đã dựng" },
  scheduleSummary: { id: "teach.step4-review-schedule.schedule-summary", defaultMessage: "Tóm tắt lịch chạy", description: "Tiêu đề thẻ tóm tắt lịch chạy" },
  activate: { id: "teach.step4-review-schedule.activate", defaultMessage: "✓ Kích hoạt nhân viên số →", description: "Nút kích hoạt nhân viên số (bước tiếp)" },
});

/** `id` của dòng "vì sao chưa kích hoạt được" — nút kích hoạt trỏ tới nó (TD-0566). */
const BLOCKED_REASON_ID = "wizard-activate-blocked-reason";

/**
 * Bước 4 — Xem lại & lịch chạy. Đặt tên + chọn **nhân viên số phụ trách** + chọn thủ
 * công/tự động + tần suất/giờ. "2 ca làm kế tiếp" là DỰ KIẾN tính client-side (workflow
 * chưa tồn tại trước activate). State do WizardFlow sở hữu → truyền qua props; activate
 * (bước 5) gửi `worker_id` + schedule (chuỗi) + mode.
 *
 * Chủ sở hữu là BẮT BUỘC (ADR-0058; spec `v3-stage3-unblock` O-7): một quy trình vô chủ
 * không có gì để chặn quyền chạy (O-3) hay để chọn người duyệt (O-4). Cửa kích hoạt
 * `POST /v2/setup/teach/{id}/activate` 422 khi thiếu, nên nút ở đây khoá + nói rõ lý do
 * thay vì để người dùng bấm vào một lỗi — giống hệt trang Dạy việc, và dùng CHÍNH bộ
 * chọn của nó (`TeachOwnerPicker`), không dựng bộ chọn thứ hai.
 */
export function Step4ReviewSchedule({
  name, setName,
  mode, setMode,
  freq, setFreq,
  time, setTime,
  workerId, setWorkerId, owners,
  summary, scheduleLabel, loadingSummary,
  onBack, onNext,
}: {
  name: string;
  setName: (v: string) => void;
  mode: "manual" | "auto";
  setMode: (v: "manual" | "auto") => void;
  freq: ScheduleFreq;
  setFreq: (v: ScheduleFreq) => void;
  time: string;
  setTime: (v: string) => void;
  workerId: string;
  setWorkerId: (v: string) => void;
  owners: OwnerCandidates;
  summary: WorkflowPresentation | null;
  scheduleLabel: string;
  loadingSummary: boolean;
  onBack: () => void;
  onNext: () => void;
}) {
  const nameReady = name.trim() !== "";
  const ownerReady = workerId !== "";
  const blockedReason = !nameReady
    ? t(MSG.needName)
    : !ownerReady
      ? t(MSG.needOwner)
      : !summary
        ? t(MSG.noBuild)
        : "";

  return (
    <div>
      <p className="mb-4 text-sm text-muted">{t(MSG.intro)}</p>

      <Card className="mb-4">
        <Field id="job-name" label={t(MSG.nameLabel)} hint={t(MSG.nameHint)}>
          <TextInput id="job-name" value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
      </Card>

      <Card className="mb-4">
        <TeachOwnerPicker
          owners={owners}
          value={workerId}
          onChange={setWorkerId}
          idPrefix="wizard-owner"
        />
      </Card>

      <Card className="mb-4">
        <h3 className="mb-3 font-semibold text-ink">{t(MSG.howRun)}</h3>
        <ScheduleControls mode={mode} setMode={setMode} freq={freq} setFreq={setFreq} time={time} setTime={setTime} />
      </Card>

      <Card className="mb-4">
        <h3 className="mb-2 font-semibold text-ink">{t(MSG.summary)}</h3>
        {summary ? (
          <>
            <p className="mb-3 text-sm text-ink" data-i18n="user-content">{summary.overview}</p>
            <h4 className="mb-1 text-sm font-medium text-ink">{t(MSG.steps)}</h4>
            {summary.steps.length > 0 ? (
              <ol className="list-decimal space-y-1 pl-5 text-sm text-ink" data-i18n="user-content">
                {summary.steps.map((item, index) => <li key={index}>{item}</li>)}
              </ol>
            ) : <p className="text-sm text-muted">{t(MSG.noSteps)}</p>}
          </>
        ) : <p className="text-sm text-muted">{t(loadingSummary ? MSG.loading : MSG.noBuild)}</p>}
      </Card>

      <Card className="mb-4">
        <h3 className="mb-1 font-semibold text-ink">{t(MSG.scheduleSummary)}</h3>
        <p className="text-sm text-ink">{scheduleLabel}</p>
      </Card>

      <WizardNav
        onBack={onBack}
        onNext={onNext}
        nextLabel={t(MSG.activate)}
        nextDisabled={blockedReason !== ""}
        nextDescribedBy={blockedReason !== "" ? BLOCKED_REASON_ID : undefined}
      />
      {blockedReason !== "" && (
        <p id={BLOCKED_REASON_ID} className="mt-2 text-xs leading-5 text-muted" data-testid="wizard-activate-blocked">
          {blockedReason}
        </p>
      )}
    </div>
  );
}
