import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { Button, Spinner, ErrorNote } from "@/components/ui";
import { WizardShell } from "@/components/wizard/WizardShell";
import { RecordingStudio } from "@/components/wizard/RecordingStudio";
import { Step2ReadData } from "@/components/wizard/steps/Step2ReadData";
import { Step3BuildTrial } from "@/components/wizard/steps/Step3BuildTrial";
import { Step4ReviewSchedule } from "@/components/wizard/steps/Step4ReviewSchedule";
import { Step5Activated } from "@/components/wizard/steps/Step5Activated";
import { buildScheduleNL, FREQ_LABELS } from "@/components/wizard/schedule";
import type { TaughtRecording, WizardFiles } from "@/components/wizard/wizardTypes";
import { STEP_PHASE } from "@/components/wizard/wizardResume";
import type { WizardStep } from "@/components/teach/teachReducer";
import type { UseTeachSession } from "@/components/teach/useTeachSession";
import type { FullValidateStatus } from "@/lib/types";
import type { TeachActivation } from "@/lib/teachApi";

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
  initialFiles,
  onExit,
}: {
  /** Phiên dạy việc đang mở — state + writer duy nhất. */
  teach: UseTeachSession;
  sessionId: string;
  initialFiles: WizardFiles | null;
  onExit: () => void;
}) {
  const navigate = useNavigate();
  const { state, dispatch, owners, refreshDraft } = teach;
  const { form, build, draft } = state;
  const { step } = form;

  // recordings/teaching là bề mặt DẠY LẠI một nguồn portal — không phải bản nháp:
  // `recordings` là danh sách bản ghi đang hiển thị, `teaching` là "studio đang mở
  // hay không" (trạng thái tạm của giao diện, như `formOpen` ở trang Dạy việc).
  const [recordings, setRecordings] = useState<TaughtRecording[]>(() => initialFiles?.recordings ?? []);
  const [teaching, setTeaching] = useState<{ sourceKey: string } | null>(null);
  // Đã tự chữa `phase` cho phiên này chưa — handle của một việc chạy MỘT lần, không
  // phải dữ liệu hiển thị (cùng lý do `useTeachSession` giữ `abortChat` bằng ref).
  const healedPhase = useRef(false);

  const activation = state.activation;
  const activatedWorkflowId = activation?.workflow_id ?? "";
  const { data: activatedWorkflow, isLoading: loadingWorkflow, error: workflowError } = useQuery({
    queryKey: ["workflow", activatedWorkflowId],
    queryFn: () => api.getWorkflow(activatedWorkflowId),
    enabled: step === 5 && !!activatedWorkflowId,
  });

  const goToStep = useCallback((next: WizardStep) => {
    dispatch({ type: "STEP_CHANGED", step: next });
    void api.patchDraft(sessionId, { phase: STEP_PHASE[next] });
  }, [dispatch, sessionId]);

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
      void api.patchDraft(sessionId, { phase: STEP_PHASE[form.step] });
    }
  }, [draft, form.step, sessionId]);

  // Bước 3 ghi cách tính/đội của nó bằng cổng riêng (`PATCH …/setup-state`), nên mở
  // bước 4 là nạp lại bản nháp để tóm tắt quy trình (`presentation`) đúng bản mới nhất.
  useEffect(() => {
    if (step === 4) refreshDraft();
  }, [step, refreshDraft]);

  // Tên + lịch là bản nháp bền: gõ xong 500ms thì ghi, để F5 / mở lại không mất.
  useEffect(() => {
    if (!draft || step !== 4) return;
    const timer = window.setTimeout(() => {
      const trimmed = form.name.trim();
      if (trimmed) void api.patchDraft(sessionId, {
        name: trimmed,
        form_draft: {
          workflow_name: trimmed,
          scheduleMode: form.scheduleMode,
          scheduleFreq: form.scheduleFreq,
          scheduleTime: form.scheduleTime,
          schedule: form.scheduleMode === "auto" ? buildScheduleNL(form.scheduleFreq, form.scheduleTime) : "",
        },
      });
    }, 500);
    return () => window.clearTimeout(timer);
  }, [draft, step, sessionId, form.name, form.scheduleMode, form.scheduleFreq, form.scheduleTime]);

  const activate = useMutation({
    mutationFn: async (): Promise<TeachActivation> => {
      const workflowName = form.name.trim();
      const schedule = form.scheduleMode === "auto"
        ? buildScheduleNL(form.scheduleFreq, form.scheduleTime)
        : "";
      await api.patchDraft(sessionId, {
        name: workflowName,
        form_draft: {
          workflow_name: workflowName,
          scheduleMode: form.scheduleMode,
          scheduleFreq: form.scheduleFreq,
          scheduleTime: form.scheduleTime,
          schedule,
        },
      });
      // `worker_id` là bắt buộc ở cửa kích hoạt (cùng cửa với Dạy việc): thiếu ⇒ 422.
      // Bước 4 khoá nút khi chưa chọn, nên tới đây nó luôn có giá trị thật.
      const response = await api.activate(sessionId, {
        worker_id: form.workerId,
        workflow_name: workflowName,
        schedule,
        schedule_mode: form.scheduleMode,
      });
      const data = (response.data ?? response) as TeachActivation;
      if (!data.workflow_id) throw new Error("Phản hồi kích hoạt thiếu mã quy trình.");
      return data;
    },
    onSuccess: (result) => {
      dispatch({ type: "ACTIVATED", activation: result });
      goToStep(5);
    },
  });

  // Dạy lại (ghi đè) một nguồn portal từ bước 2 — mở studio full-screen; xong cập nhật
  // recording_id của source_key đó để thẻ portal fetch lại bằng bản ghi mới.
  if (teaching) {
    return (
      <RecordingStudio
        skillId={teaching.sourceKey}
        teamSessionId={sessionId}
        onStopped={(rid) => {
          setRecordings((rs) => rs.map((r) => (r.sourceKey === teaching.sourceKey ? { ...r, recordingId: rid } : r)));
          setTeaching(null);
        }}
        onExit={() => setTeaching(null)}
      />
    );
  }

  if (teach.loadingDraft) return <Spinner label="Đang mở bản nháp…" />;
  if (teach.draftError || !draft) return <ErrorNote message="Không mở được bản nháp." />;

  const scheduleLabel =
    form.scheduleMode === "auto"
      ? `Tự động: ${FREQ_LABELS[form.scheduleFreq].toLowerCase()} lúc ${form.scheduleTime}.`
      : "Chạy thủ công — bạn tự bấm chạy mỗi khi cần.";

  return (
    <WizardShell
      step={step}
      actions={<Button variant="ghost" onClick={onExit}>← Về danh sách</Button>}
    >
      {step === 2 && (
        <Step2ReadData
          sessionId={sessionId}
          recordings={recordings}
          onReteach={(sk) => setTeaching({ sourceKey: sk })}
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
          {activate.isPending && <div className="mt-3"><Spinner label="Đang kích hoạt…" /></div>}
          {activate.isError && (
            <div className="mt-3">
              <ErrorNote message="Không kích hoạt được — kiểm tra tên, lịch và trạng thái chạy thử rồi thử lại." />
            </div>
          )}
        </>
      )}

      {step === 5 && (
        !activatedWorkflowId ? <ErrorNote message="Chưa tìm thấy quy trình đã kích hoạt." />
          : loadingWorkflow ? <Spinner label="Đang tải quy trình đã kích hoạt…" />
            : workflowError || !activatedWorkflow ? <ErrorNote message="Không tải được thông tin quy trình đã kích hoạt." />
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
