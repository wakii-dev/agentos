import { useCallback, useEffect, useRef } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { Button, Spinner, ErrorNote } from "@/components/ui";
import { WizardShell } from "@/components/wizard/WizardShell";
import { Step2ReadData } from "@/components/wizard/steps/Step2ReadData";
import { showMeEnabled } from "@/components/wizard/steps/ExpectedResultUpload";
import { Step3BuildTrial } from "@/components/wizard/steps/Step3BuildTrial";
import { Step4ReviewSchedule } from "@/components/wizard/steps/Step4ReviewSchedule";
import { Step5Activated } from "@/components/wizard/steps/Step5Activated";
import { buildScheduleNL, FREQ_LABELS } from "@/components/wizard/schedule";
import { STEP_PHASE } from "@/components/wizard/wizardResume";
import type { WizardStep } from "@/components/teach/teachReducer";
import type { UseTeachSession } from "@/components/teach/useTeachSession";
import type { FullValidateStatus } from "@/lib/types";
import type { TeachActivation } from "@/lib/teachApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  missingWorkflowId: { id: "teach.wizard-flow.missing-workflow-id", defaultMessage: "Phản hồi kích hoạt thiếu mã quy trình.", description: "Lỗi: phản hồi kích hoạt không có mã quy trình" },
  openingDraft: { id: "teach.wizard-flow.opening-draft", defaultMessage: "Đang mở bản nháp…", description: "Đang tải bản nháp dạy việc" },
  draftError: { id: "teach.wizard-flow.draft-error", defaultMessage: "Không mở được bản nháp.", description: "Lỗi mở bản nháp" },
  scheduleAuto: { id: "teach.wizard-flow.schedule-auto", defaultMessage: "Tự động: {freq} lúc {time}.", description: "Tóm tắt lịch tự động; {freq} = tần suất viết thường, {time} = HH:mm" },
  scheduleManual: { id: "teach.wizard-flow.schedule-manual", defaultMessage: "Chạy thủ công — bạn tự bấm chạy mỗi khi cần.", description: "Tóm tắt lịch: chạy thủ công" },
  backToList: { id: "teach.wizard-flow.back-to-list", defaultMessage: "← Về danh sách", description: "Nút thoát biểu mẫu về danh sách" },
  activating: { id: "teach.wizard-flow.activating", defaultMessage: "Đang kích hoạt…", description: "Đang kích hoạt quy trình" },
  activateError: { id: "teach.wizard-flow.activate-error", defaultMessage: "Không kích hoạt được — kiểm tra tên, lịch và trạng thái chạy thử rồi thử lại.", description: "Lỗi kích hoạt quy trình" },
  noActivated: { id: "teach.wizard-flow.no-activated", defaultMessage: "Chưa tìm thấy quy trình đã kích hoạt.", description: "Không có mã quy trình sau kích hoạt" },
  loadingActivated: { id: "teach.wizard-flow.loading-activated", defaultMessage: "Đang tải quy trình đã kích hoạt…", description: "Đang tải quy trình vừa kích hoạt" },
  activatedError: { id: "teach.wizard-flow.activated-error", defaultMessage: "Không tải được thông tin quy trình đã kích hoạt.", description: "Lỗi tải quy trình vừa kích hoạt" },
});

/** Bước 2 không nhận bản ghi portal nào từ biểu mẫu (xem chỗ dùng). Hằng để tham chiếu ổn định. */
const NO_PORTAL_RECORDINGS: never[] = [];

/**
 * Điều phối biểu mẫu dự phòng (bước 2→5) của MỘT phiên dạy việc.
 *
 * Nó KHÔNG sở hữu state: mọi thứ bền (bước đang dở, tên, lịch, cách tính, đội đã
 * dựng, kết quả kích hoạt) nằm trong `teachReducer` — writer duy nhất của phiên —
 * và đến đây qua `teach` (R-5 · INV-1 §3.4). Trước R-5 file này giữ 6 `useState`
 * cộng một query bản nháp thứ hai (`["draft", sessionId]`) trỏ vào **cùng** cổng
 * `GET /v2/setup/teach/{id}` mà trang Dạy việc đang đọc: hai bản sao của một sự
 * thật, nên sửa ở bề mặt này thì bề mặt kia không biết.
 *
 * Việc còn lại của component: gọi API (điều hướng bước ⇒ ghi `phase`, debounce ghi
 * `form_draft`, kích hoạt) rồi `dispatch` kết quả về store. Bước 1 (dạy portal) ở
 * cửa Dạy việc, không ở đây.
 */
export function WizardFlow({
  teach,
  sessionId,
  onExit,
}: {
  /** Phiên dạy việc đang mở — state + writer duy nhất. */
  teach: UseTeachSession;
  sessionId: string;
  onExit: () => void;
}) {
  const navigate = useNavigate();
  const { state, dispatch, owners, refreshDraft, patchDraft } = teach;
  const { form, build, draft } = state;
  const { step } = form;

  // Đã tự chữa `phase` cho phiên này chưa — handle của một việc chạy MỘT lần, không
  // phải dữ liệu hiển thị (cùng lý do `useTeachSession` giữ `abortChat` bằng ref).
  const healedPhase = useRef(false);
  // Bản `form_draft` vừa gửi — mỗi lần ghi xong bản nháp được nạp lại (`patchDraft` ⇒
  // `refreshDraft`), nên không có dấu này thì effect ghi tên/lịch tự gửi lại mãi.
  const lastFormSent = useRef<string | null>(null);

  const activation = state.activation;
  const activatedWorkflowId = activation?.workflow_id ?? "";
  const { data: activatedWorkflow, isLoading: loadingWorkflow, error: workflowError } = useQuery({
    queryKey: ["workflow", activatedWorkflowId],
    queryFn: () => api.getWorkflow(activatedWorkflowId),
    enabled: step === 5 && !!activatedWorkflowId,
  });

  const goToStep = useCallback((next: WizardStep) => {
    dispatch({ type: "STEP_CHANGED", step: next });
    // Ghi kèm `draft_version` (D-13): cửa kia ghi trước ⇒ 409 ⇒ reducer nạp lại, không đè.
    void patchDraft({ phase: STEP_PHASE[next] });
  }, [dispatch, patchDraft]);

  // `FullValidatePanel` báo trạng thái lên từ trong một `useEffect` có chính callback
  // này trong deps ⇒ nó PHẢI ổn định, nếu không mỗi lần render lại là một lượt báo
  // mới. (Reducer cũng chặn vòng lặp: trạng thái không đổi thì trả về chính state cũ.)
  const onFullValidateChange = useCallback(
    (status: FullValidateStatus | undefined) => dispatch({ type: "FULL_VALIDATE_CHANGED", status }),
    [dispatch],
  );

  // Bản nháp cũ có thể đứng mãi ở `phase: "recruit"` dù đã dựng xong đội; bước thật
  // được suy trong reducer (`resumedStep`), nên ghi lại đúng bước đó để các bề mặt
  // khác (danh sách bản nháp) không hiện một phiên dở dang hơn thực tế.
  useEffect(() => {
    if (!draft || healedPhase.current) return;
    healedPhase.current = true;
    if (draft.phase !== STEP_PHASE[form.step]) {
      void patchDraft({ phase: STEP_PHASE[form.step] });
    }
  }, [draft, form.step, patchDraft]);

  // Bước 3 ghi cách tính/đội của nó bằng cổng riêng (`PATCH …/setup-state`), nên mở
  // bước 4 là nạp lại bản nháp để tóm tắt quy trình (`presentation`) đúng bản mới nhất.
  useEffect(() => {
    if (step === 4) refreshDraft();
  }, [step, refreshDraft]);

  // Tên + lịch là bản nháp bền: gõ xong 500ms thì ghi, để F5 / mở lại không mất.
  useEffect(() => {
    if (!draft || step !== 4) return;
    const trimmed = form.name.trim();
    if (!trimmed) return;
    const body = {
      name: trimmed,
      form_draft: {
        workflow_name: trimmed,
        scheduleMode: form.scheduleMode,
        scheduleFreq: form.scheduleFreq,
        scheduleTime: form.scheduleTime,
        schedule: form.scheduleMode === "auto" ? buildScheduleNL(form.scheduleFreq, form.scheduleTime) : "",
      },
    };
    const key = JSON.stringify(body);
    if (key === lastFormSent.current) return;
    const timer = window.setTimeout(() => {
      lastFormSent.current = key;
      void patchDraft(body).then((saved) => { if (!saved) lastFormSent.current = null; });
    }, 500);
    return () => window.clearTimeout(timer);
  }, [draft, step, patchDraft, form.name, form.scheduleMode, form.scheduleFreq, form.scheduleTime]);

  const activate = useMutation({
    mutationFn: async (): Promise<TeachActivation> => {
      const workflowName = form.name.trim();
      const schedule = form.scheduleMode === "auto"
        ? buildScheduleNL(form.scheduleFreq, form.scheduleTime)
        : "";
      const saved = await patchDraft({
        name: workflowName,
        form_draft: {
          workflow_name: workflowName,
          scheduleMode: form.scheduleMode,
          scheduleFreq: form.scheduleFreq,
          scheduleTime: form.scheduleTime,
          schedule,
        },
      });
      // 409: cửa kia vừa ghi ⇒ bản nháp đã được nạp lại; không kích hoạt trên bản cũ.
      if (!saved) throw new Error("draft_version_stale");
      // `worker_id` là bắt buộc ở cửa kích hoạt (cùng cửa với Dạy việc): thiếu ⇒ 422.
      // Bước 4 khoá nút khi chưa chọn, nên tới đây nó luôn có giá trị thật.
      const response = await api.activate(sessionId, {
        worker_id: form.workerId,
        workflow_name: workflowName,
        schedule,
        schedule_mode: form.scheduleMode,
      });
      const data = (response.data ?? response) as TeachActivation;
      if (!data.workflow_id) throw new Error(t(MSG.missingWorkflowId));
      return data;
    },
    onSuccess: (result) => {
      dispatch({ type: "ACTIVATED", activation: result });
      goToStep(5);
    },
  });

  if (teach.loadingDraft) return <Spinner label={t(MSG.openingDraft)} />;
  if (teach.draftError || !draft) return <ErrorNote message={t(MSG.draftError)} />;

  const scheduleLabel =
    form.scheduleMode === "auto"
      ? t(MSG.scheduleAuto, { freq: t(FREQ_LABELS[form.scheduleFreq]).toLowerCase(), time: form.scheduleTime })
      : t(MSG.scheduleManual);

  return (
    <WizardShell
      step={step}
      actions={<Button variant="ghost" onClick={onExit}>{t(MSG.backToList)}</Button>}
    >
      {step === 2 && (
        // Biểu mẫu mở từ trang Dạy việc không mang bản ghi portal nào theo (bản nháp
        // chưa lưu chúng), nên không có nguồn portal để dạy lại ở đây (TD-0595).
        <Step2ReadData
          sessionId={sessionId}
          recordings={NO_PORTAL_RECORDINGS}
          showMeEnabled={showMeEnabled(draft as { intake_from_example_enabled?: boolean })}
          onBack={onExit}
          onNext={() => goToStep(3)}
        />
      )}

      {step === 3 && (
        <Step3BuildTrial
          sessionId={sessionId}
          build={build}
          onColumnsChange={(columns) => dispatch({ type: "COLUMNS_CHANGED", columns })}
          onOutputConfigChange={(config) => dispatch({ type: "OUTPUT_CONFIG_CHANGED", config })}
          onOutputConfigSeed={(config) => dispatch({ type: "OUTPUT_CONFIG_SEEDED", config })}
          onBuilt={(built) => dispatch({ type: "BUILD_DONE", built })}
          onBuildCleared={() => dispatch({ type: "BUILD_CLEARED" })}
          onFullValidateChange={onFullValidateChange}
          onBack={() => goToStep(2)}
          onNext={() => goToStep(4)}
        />
      )}

      {step === 4 && (
        <>
          <Step4ReviewSchedule
            name={form.name} setName={(name) => dispatch({ type: "FORM_CHANGED", patch: { name } })}
            mode={form.scheduleMode}
            setMode={(scheduleMode) => dispatch({ type: "FORM_CHANGED", patch: { scheduleMode } })}
            freq={form.scheduleFreq}
            setFreq={(scheduleFreq) => dispatch({ type: "FORM_CHANGED", patch: { scheduleFreq } })}
            time={form.scheduleTime}
            setTime={(scheduleTime) => dispatch({ type: "FORM_CHANGED", patch: { scheduleTime } })}
            workerId={form.workerId}
            setWorkerId={(workerId) => dispatch({ type: "FORM_CHANGED", patch: { workerId } })}
            owners={owners}
            summary={draft.presentation ?? null}
            scheduleLabel={scheduleLabel}
            loadingSummary={teach.loadingDraft}
            onBack={() => goToStep(3)}
            onNext={() => activate.mutate()}
          />
          {activate.isPending && <div className="mt-3"><Spinner label={t(MSG.activating)} /></div>}
          {activate.isError && (
            <div className="mt-3">
              <ErrorNote message={t(MSG.activateError)} />
            </div>
          )}
        </>
      )}

      {step === 5 && (
        !activatedWorkflowId ? <ErrorNote message={t(MSG.noActivated)} />
          : loadingWorkflow ? <Spinner label={t(MSG.loadingActivated)} />
            : workflowError || !activatedWorkflow ? <ErrorNote message={t(MSG.activatedError)} />
              : <Step5Activated
                workflow={activatedWorkflow}
                // `schedule_mode` của hợp đồng là chuỗi mở; màn này chỉ phân biệt
                // tự động/thủ công, nên thu hẹp tại đây thay vì nói dối kiểu.
                activation={{ schedule_mode: activation?.schedule_mode === "auto" ? "auto" : "manual" }}
                onTeachMore={onExit}
                onGoRun={() => navigate(`/workflows/${encodeURIComponent(activatedWorkflowId)}`)}
              />
      )}
    </WizardShell>
  );
}
