/**
 * Trình sửa MỘT bản ghi theo id (spec teach-recorded-workflow-e2e R-3 · R-4 · R-5):
 * danh sách bước (xoá, sắp lại, gợi ý nhiễu, đọc/ghi, điểm gửi, mốc đăng nhập) + tham
 * số có kiểu + kỳ vọng chạy thử. Chạy được với bản ghi tạm của phiên dạy (`skill_id`
 * NULL) vì mọi route khoá theo id bản ghi (`/recordings/{id}/steps|params`).
 *
 * Bảng bước là `StepEditorTable host="teach"` — cùng component với màn Studio (một
 * editor, hai host); KHÔNG phải editor op-chain (ADR recording-step-list-not-opchain).
 *
 * Lưu danh sách bước ⇒ server tạo PHIÊN BẢN MỚI (`draft`) và trả `recording_id` mới;
 * editor đi theo id đó (giữ id cũ là ghi vào bản đã đóng băng — silent-wrong) và báo
 * chủ qua `onVersionChange`. State ở đây là bản đang sửa của DỮ LIỆU BẢN GHI (lưu qua
 * route của chính nó), không phải bản nháp dạy việc (INV-1 thuộc `teachReducer`).
 */
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, ErrorNote, Spinner } from "@/components/ui";
import { formatApiError } from "@/lib/teachErrors";
import {
  codedFieldErrors, recordingStepsApi, type RecordingExpectations, type RecordingParam, type RecordingStepListSaved,
} from "@/lib/recordingStepsApi";
import { StepEditorTable } from "@/components/recording/StepEditorTable";
import {
  LOGIN_BOUNDARY_ACTION, fromStepsView, isDirty, move, remove, removeSeqs, setEffect, toStepListPayload, toggleSubmit,
  type TeachStep,
} from "@/components/recording/stepEditorModel";
import { RecordingParamsPanel } from "@/components/recording/RecordingParamsPanel";
import { errorsByIndex, paramFromStep, toSchemaPayload } from "@/components/recording/paramSchemaModel";
import { PARAM_REASON_LABELS, schemaIssues } from "@/components/recording/paramRules";

export interface RecordingEditorProps {
  recordingId: string;
  /** Host hiển thị (chỉ đổi chữ); route + hành vi giống nhau. */
  host?: "studio" | "teach";
  onVersionChange?: (saved: RecordingStepListSaved) => void;
  readOnly?: boolean;
}

function stepSaveError(error: unknown): string {
  const coded = codedFieldErrors(error);
  if (coded.length > 0) {
    return coded.map((e) => (e.type === "recording_invalid" ? `Bản ghi không hợp lệ (recording_invalid): ${e.msg}` : e.msg)).join(" ");
  }
  return formatApiError(error, "Không lưu được danh sách bước.");
}

/** Lỗi lưu tham số KHÔNG thuộc dòng nào (kỳ vọng, schema) — lỗi theo dòng hiện tại dòng. */
function paramSaveError(error: unknown, params: RecordingParam[]): string | null {
  if (!error) return null;
  const coded = codedFieldErrors(error);
  if (coded.length === 0) return formatApiError(error, "Không lưu được tham số.");
  const loose = coded.filter((e) => !(e.loc[1] === "params" && typeof e.loc[2] === "number") && !params.some((p) => p.key === e.key));
  return loose.length > 0 ? loose.map((e) => e.msg).join(" ") : null;
}

export function RecordingEditor({ recordingId, host = "teach", onVersionChange, readOnly }: RecordingEditorProps) {
  const qc = useQueryClient();
  const [currentId, setCurrentId] = useState(recordingId);
  useEffect(() => setCurrentId(recordingId), [recordingId]);

  const stepsQ = useQuery({ queryKey: ["recording-steps", currentId], queryFn: () => recordingStepsApi.getSteps(currentId) });
  const paramsQ = useQuery({ queryKey: ["recording-params", currentId], queryFn: () => recordingStepsApi.getParams(currentId) });

  const [steps, setSteps] = useState<TeachStep[] | null>(null);
  const [params, setParams] = useState<RecordingParam[] | null>(null);
  const [expectations, setExpectations] = useState<RecordingExpectations | null>(null);
  useEffect(() => { if (stepsQ.data) setSteps(fromStepsView(stepsQ.data)); }, [stepsQ.data]);
  useEffect(() => {
    if (!paramsQ.data) return;
    setParams(paramsQ.data.param_schema.params);
    setExpectations(paramsQ.data.param_schema.expectations ?? null);
  }, [paramsQ.data]);

  const saveSteps = useMutation({
    mutationFn: () => recordingStepsApi.putSteps(currentId, toStepListPayload(steps ?? [])),
    onSuccess: (saved) => {
      void qc.invalidateQueries({ queryKey: ["recording-steps"] });
      void qc.invalidateQueries({ queryKey: ["recording-params"] });
      setCurrentId(saved.recording_id);
      onVersionChange?.(saved);
    },
  });
  const saveParams = useMutation({
    mutationFn: () => recordingStepsApi.putParams(currentId, toSchemaPayload(params ?? [], expectations)),
    // An ACTIVE recording is never edited in place: the server forks a new version and
    // answers ITS id (review MAP-3) — the editor follows it, like a step-list save.
    onSuccess: (view) => {
      qc.setQueryData(["recording-params", view.recording_id], view);
      if (view.recording_id !== currentId) setCurrentId(view.recording_id);
    },
  });

  const stepsDirty = !!(steps && stepsQ.data && isDirty(steps, stepsQ.data));
  const savedSchema = paramsQ.data ? JSON.stringify(toSchemaPayload(paramsQ.data.param_schema.params, paramsQ.data.param_schema.expectations ?? null)) : "";
  const paramsDirty = !!params && JSON.stringify(toSchemaPayload(params, expectations)) !== savedSchema;
  const noise = useMemo(() => new Map((stepsQ.data?.suggestions ?? []).map((h) => [h.seq, h.reason])), [stepsQ.data]);
  const issues = useMemo(() => schemaIssues(params ?? []), [params]);
  const paramErrors = useMemo(
    () => errorsByIndex(params ?? [], issues, codedFieldErrors(saveParams.error), (r) => PARAM_REASON_LABELS[r ?? ""] ?? "Không hợp lệ."),
    [params, issues, saveParams.error],
  );

  if (stepsQ.isLoading || paramsQ.isLoading) return <Spinner label="Đang tải bản ghi…" />;
  if (stepsQ.isError || paramsQ.isError || !stepsQ.data || !steps || !params) {
    return <ErrorNote message={formatApiError(stepsQ.error ?? paramsQ.error, "Không mở được bản ghi.")} />;
  }

  const view = stepsQ.data;
  const visibleNoise = view.suggestions.filter((h) => steps.some((s) => s.seq === h.seq)).map((h) => h.seq);
  const stepOptions = steps.filter((s) => s.action !== LOGIN_BOUNDARY_ACTION)
    .map((s) => ({ seq: s.seq, label: (s.description_auto ?? s.action ?? "").slice(0, 60) }));
  const locked = readOnly || saveSteps.isPending;

  return (
    <div className="flex flex-col gap-5">
      <section aria-labelledby="recording-steps-title" className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 id="recording-steps-title" className="text-sm font-semibold text-ink">
            {host === "teach" ? "Các bước đã ghi" : "Các bước"}
          </h3>
          <div className="flex flex-wrap items-center gap-2">
            <Badge className="bg-line-soft text-muted">Bản v{view.version ?? "?"}</Badge>
            <Badge className={view.effect === "read" ? "bg-status-ok-bg text-status-ok" : "bg-status-warn-bg text-status-warn"}>
              {view.effect === "read" ? "Chỉ đọc" : "Có ghi / gửi"}
            </Badge>
            {visibleNoise.length > 0 && (
              <Button variant="ghost" disabled={locked} onClick={() => setSteps(removeSeqs(steps, visibleNoise))}>
                Bỏ {visibleNoise.length} bước có vẻ là nhiễu
              </Button>
            )}
          </div>
        </div>
        <StepEditorTable
          host="teach"
          steps={steps}
          noise={noise}
          submitSeq={view.submit_seq}
          paramLabelOf={(seq) => params.find((p) => p.bind?.step_seq === seq)?.label}
          onMove={(index, delta) => setSteps(move(steps, index, delta))}
          onRemove={(id) => setSteps(remove(steps, id))}
          onEffectChange={(id, effect) => setSteps(setEffect(steps, id, effect))}
          onToggleSubmit={(id) => setSteps(toggleSubmit(steps, id))}
          onMarkParam={stepsDirty ? undefined : (step) => setParams([...params, paramFromStep(step, params)])}
          readOnly={locked}
        />
        {saveSteps.isError && <ErrorNote message={stepSaveError(saveSteps.error)} />}
        {saveSteps.isSuccess && !stepsDirty && (
          <p className="text-xs text-status-ok" role="status">
            Đã lưu thành phiên bản mới v{saveSteps.data.version}. Bằng chứng chạy thử của bản cũ không còn hiệu lực — hãy chạy thử lại.
          </p>
        )}
        {paramsDirty && stepsDirty && <p className="text-xs text-status-warn" role="status">Lưu hoặc hoàn tác tham số trước khi lưu danh sách bước.</p>}
        <div className="flex flex-wrap gap-2">
          <Button disabled={locked || !stepsDirty || paramsDirty} onClick={() => saveSteps.mutate()}>
            {saveSteps.isPending ? "Đang lưu…" : "Lưu danh sách bước"}
          </Button>
          <Button variant="ghost" disabled={locked || !stepsDirty} onClick={() => setSteps(fromStepsView(view))}>Hoàn tác</Button>
        </div>
      </section>

      <RecordingParamsPanel
        params={params}
        expectations={expectations}
        onParamsChange={setParams}
        onExpectationsChange={setExpectations}
        stepOptions={stepOptions}
        errorsByIndex={paramErrors}
        lockedReason={stepsDirty ? "Danh sách bước có thay đổi chưa lưu — lưu trước rồi mới sửa tham số." : null}
        dirty={paramsDirty}
        saving={saveParams.isPending}
        saved={saveParams.isSuccess}
        errorMessage={paramSaveError(saveParams.error, params)}
        onSave={() => saveParams.mutate()}
        onReset={() => {
          setParams(paramsQ.data?.param_schema.params ?? []);
          setExpectations(paramsQ.data?.param_schema.expectations ?? null);
        }}
        readOnly={readOnly}
      />
    </div>
  );
}
