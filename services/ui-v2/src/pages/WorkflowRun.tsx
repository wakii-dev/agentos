/**
 * Form chạy một quy trình (R-5): mỗi ô dựng từ KIỂU mà schema tham số khai (ngày/ngày
 * giờ picker, số, danh sách chọn, công tắc) — không đoán theo tên ô. Kiểm ở form bằng
 * bản phản chiếu validator server; lỗi `422 param_invalid{key, reason}` của server hiện
 * đúng ô theo `key`.
 */
import { useRef, useState, type ReactElement } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { Button, Card, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { formatApiError } from "@/lib/teachErrors";
import { codedFieldErrors } from "@/lib/recordingStepsApi";
import type { WorkflowInput } from "@/lib/types";
import { sameUpload, useRunPrefill } from "@/components/runs/useRunPrefill";
import {
  deriveHint, formColumns, isFileInput, isMultiFileInput, missingRequired, runFieldSpanClass, runFormGridClass,
  runFormSections,
} from "@/pages/workflowRunInputs";
import { TypedRunField } from "@/components/runs/TypedRunField";
import { RunFileField } from "@/components/runs/RunFileField";
import {
  isSampleInput, isStoredInput, sampleTemplatesQueryKey, storedTemplatesQueryKey, workflowTemplatesApi,
} from "@/lib/workflowTemplatesApi";
import {
  choicesReady, fieldChoices, fieldError, fieldErrorsFromCoded, hasOptionsSource, initialValues, typedRunPayload,
  type RunFieldValue,
} from "@/components/runs/runFormModel";
import { defineMessages, t } from "@/lib/i18n";
import { workflowDisplayName } from "@/lib/workflowName";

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
  startError: { id: "work.workflows.run.start-error", defaultMessage: "Không khởi chạy được. Kiểm tra dữ liệu đầu vào và thử lại.", description: "Lỗi chung khi khởi chạy quy trình" },
  starting: { id: "work.workflows.run.starting", defaultMessage: "Đang khởi chạy…", description: "Nút đang khởi chạy" },
  blocked: { id: "work.workflows.run.blocked-by-options", defaultMessage: "Chưa chạy được: có ô bắt buộc chưa lấy được danh sách để chọn (xem thông báo ngay dưới ô đó).", description: "Lý do nút Chạy bị khoá khi ô bắt buộc có nguồn chưa có danh sách" },
  run: { id: "work.workflows.run.submit", defaultMessage: "Chạy", description: "Nút bắt đầu chạy quy trình" },
  advanced: { id: "work.workflows.run.advanced", defaultMessage: "Tuỳ chọn nâng cao", description: "Tiêu đề mục thu gọn chứa các ô không bắt buộc ít dùng của form chạy" },
  prefillError: { id: "work.workflows.run.prefill-error", defaultMessage: "Không lấy được dữ liệu của ca trước — nhập dữ liệu như một ca mới.", description: "Lỗi khi mở form từ ca cũ (?from=) mà không đọc được dữ liệu của ca đó (spec run-rerun R-2)" },
  prefilled: { id: "work.workflows.run.prefilled", defaultMessage: "Form đã điền sẵn dữ liệu của ca trước. Mốc thời gian giữ như ca trước.", description: "Ghi chú khi form chạy được điền sẵn từ ca cũ có mốc thời gian (spec run-rerun R-2, R-4)" },
  prefilledNoClock: { id: "work.workflows.run.prefilled-no-clock", defaultMessage: "Form đã điền sẵn dữ liệu của ca trước. Mốc thời gian tính theo lúc chạy lại.", description: "Ghi chú khi form chạy được điền sẵn từ ca cũ không lưu mốc thời gian (spec run-rerun R-4)" },
  dropped: { id: "work.workflows.run.dropped", defaultMessage: "Bản mới của quy trình không còn các ô: {names}. Dữ liệu cũ của các ô này không được dùng.", description: "Ô của ca cũ không còn trong bản mới nhất (dropped_inputs, spec run-rerun R-3); {names} = danh sách mã ô" },
});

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
  // R-1/R-2/R-3: ô nào hiện, ở phần nào — một chỗ (`runFormSections`); ô ẩn không bao giờ gửi.
  const sections = runFormSections(data?.inputs ?? []);
  const visible = [...sections.main, ...sections.advanced];
  const needsOptions = !!data && visible.some(hasOptionsSource);
  const optionsQuery = useQuery({
    queryKey: ["workflow-input-options", id], queryFn: () => api.workflowInputOptions(id), retry: false, enabled: needsOptions,
  });
  // Chỉ "đang nạp" khi chưa có danh sách: refetch nền (remount sau staleTime) giữ danh sách cũ, không khoá form.
  const optionsLoading = optionsQuery.isPending || (optionsQuery.isFetching && !optionsQuery.data);
  const optionsState = {
    data: optionsQuery.data,
    error: optionsQuery.error ? formatApiError(optionsQuery.error, t(MSG.optionsError)) : null,
    loading: optionsLoading,
  };
  // R-11: ô tệp `stored` đã có mẫu lưu ⇒ không bắt buộc chọn tệp (lượt chạy dùng mẫu đã lưu).
  // Lỗi tải ⇒ coi như chưa có mẫu (fail-closed: ô bắt buộc vẫn đòi tệp).
  const storedQuery = useQuery({
    queryKey: storedTemplatesQueryKey(id), queryFn: () => workflowTemplatesApi.list(id), retry: false,
    enabled: !!data && visible.some(isStoredInput),
  });
  const storedOf = (input: WorkflowInput) => (isStoredInput(input)
    ? storedQuery.data?.inputs.find((entry) => entry.input_name === input.name)?.latest ?? null : null);
  // spec run-input-sample-file R-4: ô `sample` có file mẫu ⇒ nút "Tải file mẫu". File mẫu KHÔNG
  // bao giờ thay tệp của lượt chạy (R-3) — `required` giữ nguyên; lỗi tải ⇒ chỉ không có nút.
  const sampleQuery = useQuery({
    queryKey: sampleTemplatesQueryKey(id), queryFn: () => workflowTemplatesApi.list(id, "sample"), retry: false,
    enabled: !!data && visible.some(isSampleInput),
  });
  const sampleOf = (input: WorkflowInput) => (isSampleInput(input)
    ? sampleQuery.data?.inputs.find((entry) => entry.input_name === input.name)?.latest ?? null : null);
  // spec run-rerun R-2: `?from=<run_id>` ⇒ điền sẵn dữ liệu ca cũ đúng MỘT lần (không ghi đè chỗ đã sửa).
  const rerun = useRunPrefill(visible, !!data);
  const [prefillApplied, setPrefillApplied] = useState(false);
  if (rerun.prefill && !prefillApplied) {
    setPrefillApplied(true);
    setInputs(rerun.prefill.values);
    setUploads(rerun.prefill.uploads);
  }
  const values = inputs ?? (data ? initialValues(visible) : {});
  const run = useMutation({
    mutationFn: (payload: Record<string, unknown>) => (rerun.rerunOf
      ? api.runWorkflow(id, payload, { rerunOf: rerun.rerunOf }) : api.runWorkflow(id, payload)),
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
    rerun.clearCarried(input.name);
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

  if (isLoading || rerun.loading) return <Spinner />;
  if (error || !data) return <ErrorNote message={t(MSG.loadError)} />;
  const serverErrors = run.isError ? fieldErrorsFromCoded(codedFieldErrors(run.error), visible) : {};
  const carriedErrors = fieldErrorsFromCoded(rerun.carried, visible);
  const optionsFor = (input: WorkflowInput) => {
    if (!hasOptionsSource(input)) return undefined;
    const state = fieldChoices(input, optionsState);
    // Nguyên nhân không tự hết (tắt/chưa cấu hình/không đủ quyền/phải đăng nhập SSO) ⇒ không mời Thử lại.
    return { ...state, onRetry: state.retryable === false ? undefined : () => void optionsQuery.refetch() };
  };
  // Fail-closed (quyết định B OQ-6): còn ô bắt buộc có nguồn mà danh sách chưa sẵn ⇒ không cho Chạy.
  const optionsBlocking = visible.some((input) => hasOptionsSource(input) && !!input.required
    && !choicesReady(fieldChoices(input, optionsState)));
  // R-9: lưới 2 cột chỉ khi định nghĩa khai `form.columns: 2` — mỗi ô nằm trong một ô lưới (ô rộng
  // chiếm cả dòng), thứ tự DOM/bàn phím = thứ tự khai báo; không khai ⇒ DOM như cũ.
  const columns = formColumns(data);
  const inCell = (input: WorkflowInput, field: ReactElement) => (columns === 2
    ? <div key={input.name} className={runFieldSpanClass(columns, input)}>{field}</div> : field);
  const field = (input: WorkflowInput) => inCell(input, isFileInput(input) ? (
    <RunFileField
      key={input.name}
      input={input}
      stored={storedOf(input)}
      sample={sampleOf(input)}
      uploaded={uploads[input.name]}
      reusedNames={sameUpload(uploads[input.name], rerun.prefill?.uploads[input.name])
        ? rerun.prefill?.fileNames[input.name] : undefined}
      error={serverErrors[input.name] ?? carriedErrors[input.name]}
      uploading={uploading === input.name}
      disabled={uploading !== null || run.isPending}
      onFiles={(files) => void uploadFiles(input, files)}
    />
  ) : (
    <TypedRunField
      key={input.name}
      input={input}
      value={values[input.name]}
      disabled={run.isPending}
      options={optionsFor(input)}
      extraHint={deriveHint(input, data.inputs)}
      error={serverErrors[input.name] ?? submitErrors[input.name] ?? carriedErrors[input.name]
        ?? (touched[input.name] ? fieldError(input, values[input.name], optionsFor(input)) : null)}
      onChange={(next) => {
        setInputs({ ...values, [input.name]: next });
        if (run.isError) run.reset();
        rerun.clearCarried(input.name);
        setSubmitErrors(({ [input.name]: _drop, ...rest }) => { void _drop; return rest; });
      }}
      onBlur={() => setTouched((current) => ({ ...current, [input.name]: true }))}
    />
  ));
  // Dòng lý do chỉ render khi hết nạp; `aria-describedby` của nút Chạy dùng cùng điều kiện để không trỏ tới phần tử chưa có.
  const showBlockedReason = optionsBlocking && !optionsLoading;

  return (
    <div className="ao-rise">
      <PageHeader
        title={t(MSG.title, { name: workflowDisplayName(data.name, id).text })}
        desc={t(MSG.desc)}
        actions={<Button variant="ghost" onClick={() => navigate(`/workflows/${encodeURIComponent(id)}`)}>{t(MSG.back)}</Button>}
      />
      <Card>
        <h2 className="font-semibold text-ink">{t(MSG.dataTitle)}</h2>
        <p className="mt-1 text-sm text-muted">{t(MSG.dataDesc)}</p>
        {rerun.prefill && <p className="mt-2 text-sm text-muted" role="status">{t(rerun.hasClock ? MSG.prefilled : MSG.prefilledNoClock)}</p>}
        {rerun.dropped.length > 0 && <p className="mt-1 text-sm text-muted">{t(MSG.dropped, { names: rerun.dropped.join(", ") })}</p>}
        {rerun.error && <div className="mt-3"><ErrorNote message={formatApiError(rerun.error, t(MSG.prefillError))} /></div>}
        {visible.length === 0 ? (
          <p className="mt-4 rounded-xl bg-card-2 px-4 py-3 text-sm text-muted">{t(MSG.noInputs)}</p>
        ) : (
          <>
            {sections.main.length > 0 && <div className={runFormGridClass(columns)}>{sections.main.map(field)}</div>}
            {sections.advanced.length > 0 && (
              // Mặc định đóng; mở sẵn khi một ô trong đó đang có lỗi để người dùng thấy ngay.
              <details className="mt-5 rounded-xl border border-line-soft bg-card-2 px-4 py-3"
                open={sections.advanced.some((input) => !!(serverErrors[input.name] ?? submitErrors[input.name] ?? carriedErrors[input.name])) || undefined}>
                <summary className="cursor-pointer text-sm font-medium text-muted">{t(MSG.advanced)}</summary>
                <div className={runFormGridClass(columns)}>{sections.advanced.map(field)}</div>
              </details>
            )}
          </>
        )}
        {uploadError && <div className="mt-4"><ErrorNote message={uploadError} /></div>}
        {run.isError && Object.keys(serverErrors).length === 0 && (
          <div className="mt-4"><ErrorNote message={formatApiError(run.error, t(MSG.startError))} /></div>
        )}
        <div className="mt-6 flex flex-col items-end gap-2">
          {showBlockedReason && <p id="run-blocked-reason" className="text-sm text-muted">{t(MSG.blocked)}</p>}
          <Button aria-describedby={showBlockedReason ? "run-blocked-reason" : undefined} onClick={() => submit(visible)} disabled={run.isPending || uploading !== null || !!uploadError || optionsBlocking || missingRequired(visible.filter((input) => isFileInput(input) && !storedOf(input)), {}, uploads)
            || (visible.some(isStoredInput) && storedQuery.isLoading)}>
            {run.isPending ? t(MSG.starting) : t(MSG.run)}
          </Button>
        </div>
      </Card>
    </div>
  );
}
