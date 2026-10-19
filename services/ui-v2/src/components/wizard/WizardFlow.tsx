import { useEffect, useRef, useState } from "react";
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
import { buildScheduleNL, FREQ_LABELS, type ScheduleFreq } from "@/components/wizard/schedule";
import { useOwnerCandidates } from "@/components/wizard/ownerCandidates";
import type { TaughtRecording, WizardFiles } from "@/components/wizard/wizardTypes";
import { resumeWizardStep, STEP_PHASE } from "@/components/wizard/wizardResume";
import { scheduleFieldsFromCron } from "@/components/wizard/schedule";
import type { WorkflowPresentation } from "@/lib/types";

interface ActivationResult {
  workflow_id: string;
  status: string;
  schedule_mode: "manual" | "auto";
  cron?: string | null;
}

/**
 * Điều phối wizard bước 2→5 cho một session đã tạo/mở lại (state server-owned qua session_id).
 * Sở hữu state điều hướng + config lịch + activate. Dạy portal nằm ở bước 1 (WizardEntry).
 */
export function WizardFlow({
  sessionId,
  initialFiles,
  onExit,
}: {
  sessionId: string;
  initialFiles: WizardFiles | null;
  onExit: () => void;
}) {
  const navigate = useNavigate();
  const [step, setStep] = useState(2);
  const [name, setName] = useState("");
  const [mode, setMode] = useState<"manual" | "auto">("manual");
  const [freq, setFreq] = useState<ScheduleFreq>("daily");
  const [time, setTime] = useState("07:00");
  // Nhân viên số phụ trách — BẮT BUỘC để kích hoạt (ADR-0058 · O-7). Giữ ở đây vì
  // WizardFlow là chủ state điều hướng + cấu hình kích hoạt của biểu mẫu này; bước 4
  // chỉ nhận giá trị + setter (không state song song — rules §3.4 INV-1). Không ghi vào
  // `form_draft`: cửa Dạy việc cũng không nhớ lựa chọn này, nên hai bề mặt giống nhau.
  const [workerId, setWorkerId] = useState("");
  const owners = useOwnerCandidates();
  const [activated, setActivated] = useState<ActivationResult | null>(null);
  // recordings mutable (re-teach ở bước 2 đổi recording_id của 1 source_key).
  const [recordings, setRecordings] = useState<TaughtRecording[]>(() => initialFiles?.recordings ?? []);
  const [teaching, setTeaching] = useState<{ sourceKey: string } | null>(null);
  const namedRef = useRef(false);
  const resumedRef = useRef(false);

  const { data: draft, isLoading, error, refetch: refetchDraft } = useQuery({
    queryKey: ["draft", sessionId],
    queryFn: () => api.getDraft(sessionId),
  });

  // BFF get_draft trả {ok, data:{name, phase,...}} — bóc data ra để đọc.
  const draftData = (draft?.data ?? draft) as Record<string, unknown> | undefined;
  const persistedActivation = draftData?.activation as ActivationResult | undefined;
  const activationResult = activated ?? persistedActivation;
  const activatedWorkflowId = activationResult?.workflow_id ?? "";
  const { data: activatedWorkflow, isLoading: loadingWorkflow, error: workflowError } = useQuery({
    queryKey: ["workflow", activatedWorkflowId],
    queryFn: () => api.getWorkflow(activatedWorkflowId),
    enabled: step === 5 && !!activatedWorkflowId,
  });

  // Prefill tên từ draft một lần (không ghi đè khi user đã gõ).
  useEffect(() => {
    if (draftData && !namedRef.current) {
      const dn = (draftData.name as string) || "";
      if (dn) setName(dn);
      const saved = (draftData.form_draft ?? {}) as Record<string, unknown>;
      if (saved.scheduleMode === "auto" || saved.scheduleMode === "manual") setMode(saved.scheduleMode);
      if (typeof saved.schedule === "string" && saved.schedule) {
        const fields = scheduleFieldsFromCron(saved.schedule);
        setFreq(typeof saved.scheduleFreq === "string" && saved.scheduleFreq in FREQ_LABELS
          ? saved.scheduleFreq as ScheduleFreq : fields.freq);
        setTime(typeof saved.scheduleTime === "string" && /^\d{2}:\d{2}$/.test(saved.scheduleTime)
          ? saved.scheduleTime : fields.time);
      }
      namedRef.current = true;
    }
  }, [draftData]);

  // Restore the last durable v2 step once. Legacy drafts whose phase stayed at
  // recruit self-heal from their persisted proposal/graph.
  useEffect(() => {
    if (!draftData || resumedRef.current) return;
    resumedRef.current = true;
    const restored = resumeWizardStep(draftData);
    setStep(restored);
    void api.patchDraft(sessionId, { phase: STEP_PHASE[restored as keyof typeof STEP_PHASE] });
  }, [draftData, sessionId]);

  // Step 3 persists its latest build independently. Re-read it whenever step 4 opens.
  useEffect(() => {
    if (step === 4) void refetchDraft();
  }, [step, refetchDraft]);

  useEffect(() => {
    if (!namedRef.current || step !== 4) return;
    const timer = window.setTimeout(() => {
      const trimmed = name.trim();
      if (trimmed) void api.patchDraft(sessionId, {
        name: trimmed,
        form_draft: { workflow_name: trimmed, scheduleMode: mode, scheduleFreq: freq, scheduleTime: time, schedule: mode === "auto" ? buildScheduleNL(freq, time) : "" },
      });
    }, 500);
    return () => window.clearTimeout(timer);
  }, [name, mode, freq, time, sessionId, step]);

  const goToStep = (next: 2 | 3 | 4 | 5) => {
    setStep(next);
    void api.patchDraft(sessionId, { phase: STEP_PHASE[next] });
  };

  const activate = useMutation({
    mutationFn: async () => {
      const workflowName = name.trim();
      const schedule = mode === "auto" ? buildScheduleNL(freq, time) : "";
      await api.patchDraft(sessionId, {
        name: workflowName,
        form_draft: { workflow_name: workflowName, scheduleMode: mode, scheduleFreq: freq, scheduleTime: time, schedule },
      });
      // `worker_id` là bắt buộc ở cửa kích hoạt (cùng cửa với Dạy việc): thiếu ⇒ 422.
      // Bước 4 khoá nút khi chưa chọn, nên tới đây nó luôn có giá trị thật.
      const response = await api.activate(sessionId, {
        worker_id: workerId,
        workflow_name: workflowName,
        schedule,
        schedule_mode: mode,
      });
      const data = (response.data ?? response) as ActivationResult;
      if (!data.workflow_id) throw new Error("Phản hồi kích hoạt thiếu mã quy trình.");
      return data;
    },
    onSuccess: (result) => {
      setActivated(result);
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

  if (isLoading) return <Spinner label="Đang mở bản nháp…" />;
  if (error || !draft) return <ErrorNote message="Không mở được bản nháp." />;

  const scheduleLabel =
    mode === "auto"
      ? `Tự động: ${FREQ_LABELS[freq].toLowerCase()} lúc ${time}.`
      : "Chạy thủ công — bạn tự bấm chạy mỗi khi cần.";
  const summary = (draftData?.presentation ?? null) as WorkflowPresentation | null;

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
        <Step3BuildTrial sessionId={sessionId} onBack={() => goToStep(2)} onNext={() => goToStep(4)} />
      )}

      {step === 4 && (
        <>
          <Step4ReviewSchedule
            name={name} setName={setName}
            mode={mode} setMode={setMode}
            freq={freq} setFreq={setFreq}
            time={time} setTime={setTime}
            workerId={workerId} setWorkerId={setWorkerId} owners={owners}
            summary={summary}
            scheduleLabel={scheduleLabel}
            loadingSummary={isLoading}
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
                activation={activationResult!}
                onTeachMore={onExit}
                onGoRun={() => navigate(`/workflows/${encodeURIComponent(activatedWorkflowId)}`)}
              />
      )}
    </WizardShell>
  );
}
