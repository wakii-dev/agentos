/**
 * Khung "Bước làm trên máy" của trang Dạy việc (spec `tax-reconciliation-onboarding`
 * R-3 · R-4). Chỉ hiện khi bản nháp có bước máy; mỗi bước là một
 * `TeachDeviceStepCard`. Dữ liệu chiếu qua `teachDeviceModel` (thuần), hành động từ
 * `useTeachDeviceSteps` — component không tự gọi API.
 */
import { Laptop } from "lucide-react";
import { ErrorNote } from "@/components/ui";
import { TeachDeviceStepCard } from "@/components/teach/TeachDeviceStepCard";
import { TeachMapFoldCard } from "@/components/teach/TeachMapFoldCard";
import { deviceSteps, foldBusyKey, foldProposals, reusableRecordings } from "@/components/teach/teachDeviceModel";
import type { TeachState } from "@/components/teach/teachReducer";
import type { UseTeachDeviceSteps } from "@/components/teach/useTeachDeviceSteps";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  region: { id: "teach.device-steps-panel.region", defaultMessage: "Bước làm trên máy", description: "Nhãn vùng các bước làm trên máy" },
  title: { id: "teach.device-steps-panel.title", defaultMessage: "Bước làm trên máy của bạn", description: "Tiêu đề khung các bước làm trên máy" },
  count: { id: "teach.device-steps-panel.count", defaultMessage: "{count, plural, other {# bước}}", description: "Số bước máy; {count} = số bước" },
  intro: { id: "teach.device-steps-panel.intro", defaultMessage: "Các bước này mở trang web để tải file hoặc gửi biểu mẫu ngay trên máy bạn (đăng nhập vẫn do bạn gõ). Ghi mỗi trang một lần trên Cowork; bước nào chỉ khác một giá trị thì dùng lại bản ghi và sửa tham số. Mỗi bước cần một lần “Chạy thử bước này” đạt trước khi kích hoạt.", description: "Giải thích các bước làm trên máy" },
});

export function TeachDeviceStepsPanel({
  state, actions,
}: { state: TeachState; actions: UseTeachDeviceSteps }) {
  const { device, sessionId } = state;
  const steps = deviceSteps(state.draft, device.recordings);
  if (steps.length === 0 || !sessionId) return null;
  const names = Object.fromEntries(steps.map((step) => [step.stepKey, step.name]));

  return (
    <article
      className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]"
      aria-label={t(MSG.region)}
    >
      <header className="flex items-center gap-2">
        <Laptop className="h-4 w-4 text-accent" aria-hidden="true" />
        <h2 className="text-sm font-semibold text-ink">{t(MSG.title)}</h2>
        <span className="ml-auto text-xs text-muted">{t(MSG.count, { count: steps.length })}</span>
      </header>
      <p className="mt-2 text-xs leading-5 text-muted">
        {t(MSG.intro)}
      </p>
      {device.error && <div className="mt-3"><ErrorNote message={device.error} /></div>}
      {foldProposals(state.draft).map((proposal) => (
        <div key={proposal.recording_id} className="mt-3">
          <TeachMapFoldCard
            proposal={proposal}
            busy={device.busyStep === foldBusyKey(proposal.recording_id)}
            onAccept={() => actions.acceptMapFold(proposal.recording_id)}
          />
        </div>
      ))}
      <ol className="mt-3 flex flex-col gap-2">
        {steps.map((step, index) => (
          <TeachDeviceStepCard
            key={step.stepKey}
            index={index}
            step={step}
            sessionId={sessionId}
            reusable={reusableRecordings(device.recordings, step.stepKey, names)}
            recordOpen={device.recordingStep === step.stepKey}
            busy={device.busyStep === step.stepKey}
            edits={device.paramEdits[step.stepKey]}
            onOpenRecord={() => actions.openRecord(step.stepKey)}
            onCloseRecord={actions.closeRecord}
            onAttach={(recordingId) => actions.attach(step.stepKey, recordingId)}
            onEditParam={(name, value) => actions.editParam(step.stepKey, name, value)}
            onDiscardParams={() => actions.discardParams(step.stepKey)}
            onSaveParams={(params) => actions.saveParams(step, params)}
            effectSaving={step.recording !== null && actions.effectSaving === step.recording.recording_id}
            effectError={step.recording && actions.effectError?.recordingId === step.recording.recording_id
              ? actions.effectError.message : null}
            onSetEffect={(effect) => { if (step.recording) actions.setEffect(step.recording.recording_id, effect); }}
            testRef={device.tests[step.stepKey]}
            testing={device.testingStep === step.stepKey}
            testError={device.testError?.stepKey === step.stepKey ? device.testError.message : null}
            onRunTest={(sample) => actions.runTest(step, sample)}
            paramSet={step.mapStepId ? state.form.paramSets[step.mapStepId] : undefined}
            onParamSetChange={step.mapStepId ? (next) => actions.editParamSet(step.mapStepId as string, next) : undefined}
            onRecordingSaved={() => actions.recordingChanged(step.stepKey)}
          />
        ))}
      </ol>
    </article>
  );
}
