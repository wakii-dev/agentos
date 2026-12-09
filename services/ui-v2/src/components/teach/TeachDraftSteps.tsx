/**
 * Cột phải của trang Dạy việc: thanh 4 bước ① Hiểu việc · ② Các bước · ③ Chạy thử · ④ Kích hoạt, nội dung
 * MỘT bước mỗi lúc, và thanh dưới cố định (spec `ui-ux-polish-wave-2` R-A1..R-A4).
 *
 * Bố cục: cột flex-col có chiều cao xác định (trang cho từ `lg`); thanh bước và thanh dưới `shrink-0`,
 * tabpanel là vùng cuộn DUY NHẤT (`min-h-0 scrollbar-ui lg:flex-1 lg:overflow-y-auto`). Không được thêm chủ cuộn thứ hai
 * bên trong nó: một khung cuộn lồng trong flex đang cuộn co về `clientHeight = 0`, mọi thứ bên trong —
 * kể cả nút "Chạy thử" — nằm ngoài hộp cắt, trông thấy mà không bấm được (`e2e/teach.spec.ts`,
 * "chạy thử ⇒ có phán quyết"). Dưới `lg` không đặt chiều cao nên cột hiện đủ, trang cuộn như thường.
 *
 * Bước đang mở là trạng thái hiển thị tạm (như `formOpen` của trang), KHÔNG thêm vào `teachReducer` (INV-1
 * chỉ nói dữ liệu bền): khởi tạo MỘT lần bằng `defaultTeachStep` khi bản nháp nạp xong, sau đó chỉ người
 * dùng đổi — polling/HYDRATE không giật bước.
 */
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { TeachActivatePanel } from "@/components/teach/TeachActivatePanel";
import { TeachStepActions } from "@/components/teach/TeachStepActions";
import { TeachStepsStep } from "@/components/teach/TeachStepsStep";
import { TeachTrialStep } from "@/components/teach/TeachTrialStep";
import { TeachUnderstandingStep } from "@/components/teach/TeachUnderstandingStep";
import { draftNotifyStepIds, draftRelativeDefaults } from "@/components/teach/teachActivationFollowUp";
import {
  defaultTeachStep, TEACH_STEP_IDS, teachSteps, type TeachStepId, type TeachStepStatus,
} from "@/components/teach/teachStepModel";
import type { UseTeachDeviceSteps } from "@/components/teach/useTeachDeviceSteps";
import type { UseTeachSession } from "@/components/teach/useTeachSession";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";

const MSG = defineMessages({
  region: { id: "teach.draft-panel.region", defaultMessage: "Bản nháp quy trình", description: "Nhãn vùng bản nháp quy trình" },
  tablist: { id: "teach.draft-steps.tablist", defaultMessage: "Các bước dạy việc", description: "aria-label thanh 4 bước của cột bản nháp" },
  understand: { id: "teach.draft-steps.understand", defaultMessage: "Hiểu việc", description: "Tab bước ①" },
  steps: { id: "teach.draft-steps.steps", defaultMessage: "Các bước", description: "Tab bước ②" },
  trial: { id: "teach.draft-steps.trial", defaultMessage: "Chạy thử", description: "Tab bước ③" },
  activate: { id: "teach.draft-steps.activate-tab", defaultMessage: "Kích hoạt", description: "Tab bước ④" },
  stateDone: { id: "teach.draft-steps.state-done", defaultMessage: "Đã xong", description: "Tooltip tab: bước đã xong" },
  stateWarn: { id: "teach.draft-steps.state-warn", defaultMessage: "{count, plural, other {Còn # việc cần xử lý}}", description: "Tooltip tab: số việc còn thiếu của bước" },
  stateTodo: { id: "teach.draft-steps.state-todo", defaultMessage: "Chưa tới", description: "Tooltip tab: bước chưa tới" },
});

const LABELS = { understand: MSG.understand, steps: MSG.steps, trial: MSG.trial, activate: MSG.activate } as const;

const tabId = (id: TeachStepId) => `teach-step-tab-${id}`;
const PANEL_ID = "teach-step-panel";

function StepChip({ item, index }: { item: TeachStepStatus; index: number }) {
  const tone = item.state === "done" ? "bg-status-ok-bg text-status-ok"
    : item.state === "warn" ? "bg-status-err-bg text-status-err" : "bg-line-soft text-muted";
  return (
    <span
      aria-hidden="true"
      data-step-state={item.state}
      className={cn("flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-xs font-bold", tone)}
    >
      {item.state === "done" ? "✓" : item.state === "warn" ? item.count : index + 1}
    </span>
  );
}

export interface TeachDraftStepsProps {
  teach: UseTeachSession;
  deviceActions: UseTeachDeviceSteps;
  sessionId: string | null;
  /** Mở biểu mẫu dự phòng (wizard) trên cùng phiên. */
  onOpenForm: () => void;
  /** Báo bước đang hiện lên trang (tab Bản nháp ở màn hẹp, R-A7); không đổi cách cột này chọn bước. */
  onStepChange?: (step: TeachStepId) => void;
}

export function TeachDraftSteps({ teach, deviceActions, sessionId, onOpenForm, onStepChange }: TeachDraftStepsProps) {
  const { state } = teach;
  const input = { draft: state.draft, trial: state.trial, trialStale: state.trialStale, form: state.form, held: state.held };
  const items = teachSteps(input);
  const [opened, setOpened] = useState<TeachStepId | null>(null);
  const step = opened ?? defaultTeachStep(input);
  // Khởi tạo đúng MỘT lần, lúc bản nháp nạp xong — `step` đang hiện chính là giá trị này nên không giật.
  useEffect(() => {
    if (opened === null && state.draft !== null) setOpened(defaultTeachStep(input));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- chỉ phản ứng khi bản nháp xuất hiện lần đầu
  }, [state.draft !== null]);

  useEffect(() => {
    onStepChange?.(step);
  }, [step, onStepChange]);
  const stripRef = useTabStrip();
  const tabs = useRef(new Map<TeachStepId, HTMLButtonElement>());
  const go = (next: TeachStepId) => setOpened(next);

  // Tablist chuẩn (APG): ←/→ vòng quanh, Home/End; chọn theo focus, roving tabindex.
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const at = TEACH_STEP_IDS.indexOf(step);
    const next = event.key === "ArrowRight" ? (at + 1) % TEACH_STEP_IDS.length
      : event.key === "ArrowLeft" ? (at + TEACH_STEP_IDS.length - 1) % TEACH_STEP_IDS.length
        : event.key === "Home" ? 0 : event.key === "End" ? TEACH_STEP_IDS.length - 1 : -1;
    if (next < 0) return;
    event.preventDefault();
    go(TEACH_STEP_IDS[next]);
    tabs.current.get(TEACH_STEP_IDS[next])?.focus();
  };

  return (
    <section className="flex min-h-0 min-w-0 flex-1 flex-col gap-3" aria-label={t(MSG.region)}>
      <div
        ref={stripRef}
        role="tablist"
        aria-label={t(MSG.tablist)}
        onKeyDown={onKeyDown}
        className={cn("flex shrink-0 gap-1", TAB_STRIP_CLASS)}
      >
        {items.map((item, index) => {
          const selected = item.id === step;
          const title = item.state === "done" ? t(MSG.stateDone)
            : item.state === "warn" ? t(MSG.stateWarn, { count: item.count }) : t(MSG.stateTodo);
          return (
            <button
              key={item.id}
              ref={(node) => { if (node) tabs.current.set(item.id, node); else tabs.current.delete(item.id); }}
              type="button"
              role="tab"
              id={tabId(item.id)}
              aria-selected={selected}
              aria-controls={PANEL_ID}
              tabIndex={selected ? 0 : -1}
              title={title}
              onClick={() => go(item.id)}
              className={cn(
                "flex min-w-0 flex-1 items-center justify-center gap-2 rounded-xl border px-3 py-2 text-sm transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                selected ? "border-accent/40 bg-gradient-ai-soft font-semibold text-ink shadow-[var(--shadow-card)]" : "border-transparent bg-card/45 text-muted hover:bg-card-2 hover:text-ink",
              )}
            >
              <StepChip item={item} index={index} />
              <span className="truncate">{t(LABELS[item.id])}</span>
            </button>
          );
        })}
      </div>

      <div
        role="tabpanel"
        id={PANEL_ID}
        aria-labelledby={tabId(step)}
        className="min-h-0 min-w-0 scrollbar-ui lg:flex-1 lg:overflow-y-auto lg:pr-1"
      >
        {step === "understand" && <TeachUnderstandingStep draft={state.draft} />}
        {step === "steps" && (
          <TeachStepsStep
            state={state}
            dispatch={teach.dispatch}
            onSay={teach.sendMessage}
            deviceActions={deviceActions}
            onOpenForm={onOpenForm}
            sessionId={sessionId}
          />
        )}
        {step === "trial" && (
          <TeachTrialStep trial={state.trial} trialStale={state.trialStale} trialError={state.trialError} />
        )}
        {step === "activate" && (
          <TeachActivatePanel
            form={state.form}
            onFormChange={(patch) => teach.dispatch({ type: "FORM_CHANGED", patch })}
            owners={teach.owners}
            hasNotifyStep={draftNotifyStepIds(state.draft).length > 0}
            formSaveError={state.formSaveError}
            activating={state.activating}
            activateError={state.activateError}
            held={state.held}
            onPublishHeld={teach.publishHeld}
            previewInputs={draftRelativeDefaults(state.draft)}
          />
        )}
      </div>

      {/* Đang giữ kích hoạt (#1585): "Phát hành" nằm trong ④ (TeachHeldActivation), thanh dưới ẩn. */}
      {state.held === null && (
        <TeachStepActions
          step={step}
          draft={state.draft}
          trial={state.trial}
          trialStale={state.trialStale}
          trialRunning={state.trialRunning}
          activating={state.activating}
          form={state.form}
          onGo={go}
          onRunTrial={teach.runTrial}
          onActivate={teach.activate}
        />
      )}
    </section>
  );
}