/**
 * Form chạy một quy trình (R-5): mỗi ô dựng từ KIỂU mà schema tham số khai (ngày/ngày
 * giờ picker, số, danh sách chọn, công tắc) — không đoán theo tên ô. Kiểm ở form bằng
 * bản phản chiếu validator server; lỗi `422 param_invalid{key, reason}` của server hiện
 * đúng ô theo `key`.
 */
import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { Button, Card, ErrorNote, Field, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { inputTypeLabel } from "@/lib/labels";
import { formatApiError } from "@/lib/teachErrors";
import { codedFieldErrors } from "@/lib/recordingStepsApi";
import type { WorkflowInput } from "@/lib/types";
import { acceptedFileTypes, isFileInput, isMultiFileInput, missingRequired } from "@/pages/workflowRunInputs";
import { TypedRunField } from "@/components/runs/TypedRunField";
import {
  choicesReady, fieldChoices, fieldError, hasOptionsSource, initialValues, typedRunPayload, type RunFieldValue,
} from "@/components/runs/runFormModel";
import { PARAM_REASON_LABELS } from "@/components/recording/paramRules";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  optionsError: { id: "work.workflows.run.options-error", defaultMessage: "Không lấy được danh sách lựa chọn.", description: "Lỗi chung khi nạp danh sách lựa chọn của form chạy" },
  fileNotStored: { id: "work.workflows.run.file-not-stored", defaultMessage: "Tệp chưa được lưu vào kho dùng cho ca làm.", description: "Lỗi khi server không trả khoá kho cho tệp tải lên" },
  uploadError: { id: "work.workflows.run.upload-error", defaultMessage: "Không tải được tệp. Vui lòng thử lại.", description: "Lỗi chung khi tải tệp lên" },
  loadError: { id: "work.workflows.run.load-error", defaultMessage: "Không tải được quy trình.", description: "Lỗi tải quy trình" },
  title: { id: "work.workflows.run.title", defaultMessage: "Chạy {name}", description: "Tiêu đề trang chạy quy trình; {name} = tên quy trình" },
  desc: { id: "work.workflows.run.desc", defaultMessage: "Cung cấp dữ liệu cho ca làm này rồi xác nhận bắt đầu.", description: "Mô tả trang chạy quy trình" },
  back: { id: "work.workflows.run.back", defaultMessage: "← Về chi tiết", description: "Nút về trang chi tiết quy trình" },
  dataTitle: { id: "work.workflows.run.data-title", defaultMessage: "Dữ liệu cho ca làm", description: "Tiêu đề thẻ dữ liệu nhập cho ca làm" },
  dataDesc: { id: "work.workflows.run.data-desc", defaultMessage: "Thông tin tại đây chỉ áp dụng cho ca làm hiện tại.", description: "Mô tả thẻ dữ liệu nhập" },
  noInputs: { id: "work.workflows.run.no-inputs", defaultMessage: "Quy trình không yêu cầu thêm dữ liệu. Bạn có thể bắt đầu ngay.", description: "Khi quy trình không cần dữ liệu nhập" },
  uploading: { id: "work.workflows.run.uploading", defaultMessage: "Đang tải tệp lên…", description: "Đang tải tệp lên" },
  uploaded: { id: "work.workflows.run.uploaded", defaultMessage: "Đã tải lên {n, plural, other {# tệp}}.", description: "Đã tải lên n tệp; {n} = số tệp (plural)" },
  startError: { id: "work.workflows.run.start-error", defaultMessage: "Không khởi chạy được. Kiểm tra dữ liệu đầu vào và thử lại.", description: "Lỗi chung khi khởi chạy quy trình" },
  starting: { id: "work.workflows.run.starting", defaultMessage: "Đang khởi chạy…", description: "Nút đang khởi chạy" },
  run: { id: "work.workflows.run.submit", defaultMessage: "Chạy", description: "Nút bắt đầu chạy quy trình" },
});

/** Lỗi `422` có tên của server → `{ô: câu}`; ô không khớp khoá nào ⇒ bỏ (hiện ở lỗi chung). */
function serverFieldErrors(error: unknown, inputs: WorkflowInput[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const item of codedFieldErrors(error)) {
    const key = item.key ?? (typeof item.loc[item.loc.length - 1] === "string" ? String(item.loc[item.loc.length - 1]) : "");
    if (inputs.some((input) => input.name === key)) out[key] = PARAM_REASON_LABELS[item.reason ?? ""] ?? item.msg;
  }
  return out;
}

export function WorkflowRunPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const [inputs, setInputs] = useState<Record<string, RunFieldValue> | null>(null);
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const [submitErrors, setSubmitErrors] = useState<Record<string, string>>({});
  const [uploads, setUploads] = useState<Record<string, string | string[]>>({});
  const [uploading, setUploading] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const uploadGeneration = useRef<Record<string, number>>({});
  const { data, isLoading, error } = useQuery({ queryKey: ["workflow", id], queryFn: () => api.getWorkflow(id) });
  // Lựa chọn nạp từ hệ thống nguồn (R-1/R-3): chỉ gọi khi có ô khai `x-agentos-options-from`;
  // không retry ngầm — lỗi hiện ở ô kèm nút Thử lại (= refetch), ô bắt buộc chặn Chạy.
  const needsOptions = !!data && data.inputs.some(hasOptionsSource);
  const optionsQuery = useQuery({
    queryKey: ["workflow-input-options", id], queryFn: () => api.workflowInputOptions(id), retry: false, enabled: needsOptions,
  });
  const optionsState = {
    data: optionsQuery.data,
    error: optionsQuery.error ? formatApiError(optionsQuery.error, t(MSG.optionsError)) : null,
    loading: optionsQuery.isFetching,
  };
  const values = inputs ?? (data ? initialValues(data.inputs) : {});
  const run = useMutation({
    mutationFn: (payload: Record<string, unknown>) => api.runWorkflow(id, payload),
    onSuccess: (result) => {
      const runId = result.run_id ?? result.id;
      if (runId) navigate(`/runs/${runId}`);
    },
  });

  function submit(definitions: WorkflowInput[]): void {
    const { payload, errors } = typedRunPayload(definitions, values, uploads, isFileInput,
      (input) => (hasOptionsSource(input) ? fieldChoices(input, optionsState) : undefined));
    setSubmitErrors(errors);
    if (Object.keys(errors).length === 0) run.mutate(payload);
  }

  async function uploadFiles(input: WorkflowInput, selected: FileList | null): Promise<void> {
    const files = Array.from(selected ?? []);
    if (files.length === 0) return;
    const generation = (uploadGeneration.current[input.name] ?? 0) + 1;
    uploadGeneration.current[input.name] = generation;
    setUploads((current) => {
      const next = { ...current };
      delete next[input.name];
      return next;
    });
    setUploadError(null);
    setUploading(input.name);
    try {
      const keys: string[] = [];
      for (const file of files) {
        const result = await api.uploadRunFile(file);
        if (!result.key) {
          // Thiếu khoá kho là lỗi của CHÍNH màn này ⇒ câu riêng, không ném rồi đọc lại `message`.
          if (uploadGeneration.current[input.name] === generation) {
            setUploadError(t(MSG.fileNotStored));
          }
          return;
        }
        keys.push(result.key);
      }
      if (uploadGeneration.current[input.name] === generation) {
        setUploads((current) => ({ ...current, [input.name]: isMultiFileInput(input) ? keys : keys[0] }));
      }
    } catch (error) {
      if (uploadGeneration.current[input.name] === generation) {
        setUploadError(formatApiError(error, t(MSG.uploadError)));
      }
    } finally {
      if (uploadGeneration.current[input.name] === generation) setUploading(null);
    }
  }

  if (isLoading) return <Spinner />;
  if (error || !data) return <ErrorNote message={t(MSG.loadError)} />;
  const serverErrors = run.isError ? serverFieldErrors(run.error, data.inputs) : {};
  const optionsFor = (input: WorkflowInput) => hasOptionsSource(input)
    ? { ...fieldChoices(input, optionsState), onRetry: () => void optionsQuery.refetch() } : undefined;
  // Fail-closed (quyết định B OQ-6): còn ô bắt buộc có nguồn mà danh sách chưa sẵn ⇒ không cho Chạy.
  const optionsBlocking = data.inputs.some((input) => hasOptionsSource(input) && !!input.required
    && !choicesReady(fieldChoices(input, optionsState)));

  return (
    <div className="ao-rise">
      <PageHeader
        title={t(MSG.title, { name: data.name })}
        desc={t(MSG.desc)}
        actions={<Button variant="ghost" onClick={() => navigate(`/workflows/${encodeURIComponent(id)}`)}>{t(MSG.back)}</Button>}
      />
      <Card>
        <h2 className="font-semibold text-ink">{t(MSG.dataTitle)}</h2>
        <p className="mt-1 text-sm text-muted">{t(MSG.dataDesc)}</p>
        {data.inputs.length === 0 ? (
          <p className="mt-4 rounded-xl bg-card-2 px-4 py-3 text-sm text-muted">{t(MSG.noInputs)}</p>
        ) : (
          <div className="mt-5 grid gap-4">
            {data.inputs.map((input: WorkflowInput) => isFileInput(input) ? (
              <Field key={input.name} id={`run-${input.name}`} label={input.label || input.name} hint={inputTypeLabel(input.type)}>
                <div className="space-y-1">
                  <input
                    id={`run-${input.name}`}
                    type="file"
                    multiple={isMultiFileInput(input)}
                    accept={acceptedFileTypes(input)}
                    required={input.required && !uploads[input.name]}
                    disabled={uploading !== null || run.isPending}
                    onChange={(event) => {
                      void uploadFiles(input, event.target.files);
                      event.target.value = "";
                    }}
                    className="block w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink file:mr-3 file:rounded-lg file:border-0 file:bg-status-info-bg file:px-3 file:py-1 file:text-accent"
                  />
                  {uploading === input.name && <p className="text-xs text-muted">{t(MSG.uploading)}</p>}
                  {uploads[input.name] && <p className="text-xs text-status-ok">{t(MSG.uploaded, { n: Array.isArray(uploads[input.name]) ? uploads[input.name].length : 1 })}</p>}
                </div>
              </Field>
            ) : (
              <TypedRunField
                key={input.name}
                input={input}
                value={values[input.name]}
                disabled={run.isPending}
                options={optionsFor(input)}
                error={serverErrors[input.name] ?? submitErrors[input.name]
                  ?? (touched[input.name] ? fieldError(input, values[input.name], optionsFor(input)) : null)}
                onChange={(next) => {
                  setInputs({ ...values, [input.name]: next });
                  if (run.isError) run.reset();
                  setSubmitErrors(({ [input.name]: _drop, ...rest }) => { void _drop; return rest; });
                }}
                onBlur={() => setTouched((current) => ({ ...current, [input.name]: true }))}
              />
            ))}
          </div>
        )}
        {uploadError && <div className="mt-4"><ErrorNote message={uploadError} /></div>}
        {run.isError && Object.keys(serverErrors).length === 0 && (
          <div className="mt-4"><ErrorNote message={formatApiError(run.error, t(MSG.startError))} /></div>
        )}
        <div className="mt-6 flex justify-end">
          <Button onClick={() => submit(data.inputs)} disabled={run.isPending || uploading !== null || !!uploadError || optionsBlocking || missingRequired(data.inputs.filter(isFileInput), {}, uploads)}>
            {run.isPending ? t(MSG.starting) : t(MSG.run)}
          </Button>
        </div>
      </Card>
    </div>
  );
}
