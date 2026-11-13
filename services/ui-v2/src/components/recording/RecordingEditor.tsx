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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  invalid: { id: "teach.recording-editor.recording-invalid", defaultMessage: "Bản ghi không hợp lệ (recording_invalid): {msg}", description: "Lỗi server: danh sách bước không hợp lệ; {msg} = thông điệp gốc của server" },
  stepsSaveError: { id: "teach.recording-editor.steps-save-error", defaultMessage: "Không lưu được danh sách bước.", description: "Lỗi chung khi lưu danh sách bước" },
  paramsSaveError: { id: "teach.recording-editor.params-save-error", defaultMessage: "Không lưu được tham số.", description: "Lỗi chung khi lưu tham số" },
  invalidValue: { id: "teach.recording-editor.invalid-value", defaultMessage: "Không hợp lệ.", description: "Lỗi tham số chung khi không biết lý do" },
  loading: { id: "teach.recording-editor.loading", defaultMessage: "Đang tải bản ghi…", description: "Spinner khi tải thao tác đã dạy" },
  openError: { id: "teach.recording-editor.open-error", defaultMessage: "Không mở được bản ghi.", description: "Lỗi mở thao tác đã dạy" },
  titleTeach: { id: "teach.recording-editor.title-teach", defaultMessage: "Các bước đã ghi", description: "Tiêu đề danh sách bước (màn Dạy việc)" },
  titleStudio: { id: "teach.recording-editor.title-studio", defaultMessage: "Các bước", description: "Tiêu đề danh sách bước (màn thư viện)" },
  version: { id: "teach.recording-editor.version", defaultMessage: "Bản v{version}", description: "Huy hiệu số phiên bản; {version} = số phiên bản" },
  effectRead: { id: "teach.recording-editor.effect-read", defaultMessage: "Chỉ đọc", description: "Huy hiệu: bản ghi chỉ đọc dữ liệu" },
  effectWrite: { id: "teach.recording-editor.effect-write", defaultMessage: "Có ghi / gửi", description: "Huy hiệu: bản ghi có ghi / gửi dữ liệu" },
  dropNoise: { id: "teach.recording-editor.drop-noise", defaultMessage: "Bỏ {n, plural, other {# bước}} có vẻ là nhiễu", description: "Nút bỏ các bước nhiễu; {n} = số bước" },
  savedNewVersion: { id: "teach.recording-editor.saved-new-version", defaultMessage: "Đã lưu thành phiên bản mới v{version}. Bằng chứng chạy thử của bản cũ không còn hiệu lực — hãy chạy thử lại.", description: "Thông báo lưu danh sách bước tạo phiên bản mới; {version} = số phiên bản" },
  saveParamsFirst: { id: "teach.recording-editor.save-params-first", defaultMessage: "Lưu hoặc hoàn tác tham số trước khi lưu danh sách bước.", description: "Cảnh báo: còn tham số chưa lưu" },
  saving: { id: "teach.recording-editor.saving", defaultMessage: "Đang lưu…", description: "Nút lưu khi đang lưu" },
  saveSteps: { id: "teach.recording-editor.save-steps", defaultMessage: "Lưu danh sách bước", description: "Nút lưu danh sách bước" },
  reset: { id: "teach.recording-editor.reset", defaultMessage: "Hoàn tác", description: "Nút hoàn tác thay đổi danh sách bước" },
  stepsUnsaved: { id: "teach.recording-editor.steps-unsaved", defaultMessage: "Danh sách bước có thay đổi chưa lưu — lưu trước rồi mới sửa tham số.", description: "Lý do khoá bảng tham số khi danh sách bước chưa lưu" },
});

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
    return coded.map((e) => (e.type === "recording_invalid" ? t(MSG.invalid, { msg: e.msg }) : e.msg)).join(" ");
  }
  return formatApiError(error, t(MSG.stepsSaveError));
}

/** Lỗi lưu tham số KHÔNG thuộc dòng nào (kỳ vọng, schema) — lỗi theo dòng hiện tại dòng. */
function paramSaveError(error: unknown, params: RecordingParam[]): string | null {
  if (!error) return null;
  const coded = codedFieldErrors(error);
  if (coded.length === 0) return formatApiError(error, t(MSG.paramsSaveError));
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
    () => errorsByIndex(params ?? [], issues, codedFieldErrors(saveParams.error), (r) => PARAM_REASON_LABELS[r ?? ""] ?? t(MSG.invalidValue)),
    [params, issues, saveParams.error],
  );

  if (stepsQ.isLoading || paramsQ.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (stepsQ.isError || paramsQ.isError || !stepsQ.data || !steps || !params) {
    return <ErrorNote message={formatApiError(stepsQ.error ?? paramsQ.error, t(MSG.openError))} />;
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
            {t(host === "teach" ? MSG.titleTeach : MSG.titleStudio)}
          </h3>
          <div className="flex flex-wrap items-center gap-2">
            <Badge className="bg-line-soft text-muted">{t(MSG.version, { version: String(view.version ?? "?") })}</Badge>
            <Badge className={view.effect === "read" ? "bg-status-ok-bg text-status-ok" : "bg-status-warn-bg text-status-warn"}>
              {t(view.effect === "read" ? MSG.effectRead : MSG.effectWrite)}
            </Badge>
            {visibleNoise.length > 0 && (
              <Button variant="ghost" disabled={locked} onClick={() => setSteps(removeSeqs(steps, visibleNoise))}>
                {t(MSG.dropNoise, { n: visibleNoise.length })}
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
            {t(MSG.savedNewVersion, { version: String(saveSteps.data.version) })}
          </p>
        )}
        {paramsDirty && stepsDirty && <p className="text-xs text-status-warn" role="status">{t(MSG.saveParamsFirst)}</p>}
        <div className="flex flex-wrap gap-2">
          <Button disabled={locked || !stepsDirty || paramsDirty} onClick={() => saveSteps.mutate()}>
            {t(saveSteps.isPending ? MSG.saving : MSG.saveSteps)}
          </Button>
          <Button variant="ghost" disabled={locked || !stepsDirty} onClick={() => setSteps(fromStepsView(view))}>{t(MSG.reset)}</Button>
        </div>
      </section>

      <RecordingParamsPanel
        params={params}
        expectations={expectations}
        onParamsChange={setParams}
        onExpectationsChange={setExpectations}
        stepOptions={stepOptions}
        errorsByIndex={paramErrors}
        lockedReason={stepsDirty ? t(MSG.stepsUnsaved) : null}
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
