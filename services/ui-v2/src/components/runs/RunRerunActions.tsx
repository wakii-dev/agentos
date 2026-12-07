/**
 * Hai nút chạy lại trên màn chi tiết ca làm (spec run-rerun R-1, R-2, D-8). Chỉ hiện khi server
 * trả `can_rerun` (người gọi quyết). "Chạy lại": hộp xác nhận → đọc dữ liệu ca cũ → tạo ca mới
 * qua đúng cửa chạy `POST /v2/workflows/{wf}/run` kèm `rerun_of` → sang trang ca mới. Server báo
 * lỗi theo ô (422) ⇒ sang form sửa `?from=` mang lỗi theo router state (R-3). "Sửa dữ liệu rồi
 * chạy": mở form đã điền sẵn.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Pencil, RotateCcw } from "lucide-react";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { api } from "@/lib/api";
import { codedFieldErrors } from "@/lib/recordingStepsApi";
import { formatApiError } from "@/lib/teachErrors";
import { defineMessages, t } from "@/lib/i18n";
import type { RunInputs } from "@/lib/runInputsTypes";
import { isFileInput, isMultiFileInput, runFormSections } from "@/pages/workflowRunInputs";
import { isStoredInput } from "@/lib/workflowTemplatesApi";
import { codedErrorKey, prefillFromRun, rerunMissingRequired, rerunPayload } from "@/components/runs/runFormModel";
import type { RerunNavigationState } from "@/components/runs/useRunPrefill";

const MSG = defineMessages({
  rerun: { id: "work.run-result.rerun", defaultMessage: "Chạy lại", description: "Nút chạy lại ca làm với dữ liệu cũ (spec run-rerun R-1)" },
  edit: { id: "work.run-result.rerun-edit", defaultMessage: "Sửa dữ liệu rồi chạy", description: "Nút mở form chạy đã điền sẵn dữ liệu của ca này (spec run-rerun R-2)" },
  title: { id: "work.run-result.rerun-title", defaultMessage: "Chạy lại ca làm này?", description: "Tiêu đề hộp xác nhận chạy lại ca làm" },
  body: { id: "work.run-result.rerun-body", defaultMessage: "Ca mới chạy theo bản mới nhất của quy trình, dùng lại dữ liệu và tệp của ca này.", description: "Hộp xác nhận chạy lại: phiên bản quy trình và dữ liệu dùng lại (spec run-rerun R-1, R-3)" },
  clockKept: { id: "work.run-result.rerun-clock-kept", defaultMessage: "Mốc thời gian giữ như ca này: giá trị như «tháng trước» tính theo lúc ca này chạy.", description: "Hộp xác nhận chạy lại: ca cũ có mốc thời gian (spec run-rerun R-4)" },
  clockNow: { id: "work.run-result.rerun-clock-now", defaultMessage: "Ca này không lưu mốc thời gian: giá trị như «tháng trước» tính theo lúc chạy lại.", description: "Hộp xác nhận chạy lại: ca cũ không có mốc thời gian (spec run-rerun R-4)" },
  dropped: { id: "work.run-result.rerun-dropped", defaultMessage: "Bản mới không còn các ô: {names}. Dữ liệu của các ô này không được dùng.", description: "Hộp xác nhận chạy lại: ô của ca cũ không còn trong bản mới (spec run-rerun R-3); {names} = danh sách mã ô" },
  confirm: { id: "work.run-result.rerun-confirm", defaultMessage: "Chạy lại", description: "Nút xác nhận trong hộp chạy lại ca làm" },
  starting: { id: "work.run-result.rerun-starting", defaultMessage: "Đang khởi chạy…", description: "Nút xác nhận chạy lại khi đang tạo ca mới" },
  cancel: { id: "work.run-result.rerun-cancel", defaultMessage: "Huỷ", description: "Nút huỷ trong hộp chạy lại ca làm" },
  loadError: { id: "work.run-result.rerun-load-error", defaultMessage: "Không lấy được dữ liệu của ca này để chạy lại.", description: "Lỗi đọc dữ liệu ca cũ trong hộp chạy lại" },
  startError: { id: "work.run-result.rerun-start-error", defaultMessage: "Không chạy lại được. Thử lại hoặc chọn «Sửa dữ liệu rồi chạy».", description: "Lỗi chung khi tạo ca chạy lại" },
});

/**
 * Lỗi `422` gắn được vào một ô: có `key`, hoặc `loc` đúng dạng `["body", "inputs", <ô>]`. Lỗi
 * kiểu của chính body (vd `loc: ["body", "inputs"]`) không phải lỗi ô ⇒ hiện trong hộp thoại.
 */
const keyedErrors = (error: unknown) => codedFieldErrors(error).filter((item) => codedErrorKey(item) !== ""
  && (!!item.key || (item.loc.length === 3 && item.loc[0] === "body" && item.loc[1] === "inputs")));

const editUrl = (workflowId: string, runId: string) =>
  `/workflows/${encodeURIComponent(workflowId)}/run?from=${encodeURIComponent(runId)}`;

export function RunRerunActions({ runId, workflowId }: { runId: string; workflowId: string }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const inputs = useQuery({
    queryKey: ["run-inputs", runId], queryFn: () => api.getRunInputs(runId), enabled: open, retry: false,
  });
  const start = useMutation({
    mutationFn: async (source: RunInputs) => {
      const wf = source.workflow_id || workflowId;
      // Ô nhiều tệp gửi mảng, ô một tệp gửi chuỗi — theo định nghĩa của bản mới nhất (như form chạy).
      const definition = await queryClient.fetchQuery({ queryKey: ["workflow", wf], queryFn: () => api.getWorkflow(wf) });
      // Bản mới có ô bắt buộc mà ca cũ không có ⇒ không gửi, sang form sửa báo đúng ô (R-3).
      const sections = runFormSections(definition.inputs ?? []);
      const visible = [...sections.main, ...sections.advanced];
      const missing = rerunMissingRequired(visible,
        prefillFromRun(visible, source, isFileInput, isMultiFileInput), isFileInput, isStoredInput);
      if (missing.length > 0) return { missing };
      return api.runWorkflow(wf, rerunPayload(source, definition.inputs ?? [], isMultiFileInput), { rerunOf: runId });
    },
    onSuccess: (result, source) => {
      if ("missing" in result && Array.isArray(result.missing)) {
        const state: RerunNavigationState = { rerunErrors: result.missing };
        setOpen(false);
        navigate(editUrl(source.workflow_id || workflowId, runId), { state });
        return;
      }
      const newId = result.run_id ?? result.id;
      setOpen(false);
      if (newId) navigate(`/runs/${encodeURIComponent(newId)}`);
    },
    onError: (error, source) => {
      // Dữ liệu cũ không qua được kiểm của bản mới ⇒ form sửa báo đúng ô (R-3, R-7).
      const fieldErrors = keyedErrors(error);
      if (fieldErrors.length === 0) return;
      const state: RerunNavigationState = { rerunErrors: fieldErrors };
      setOpen(false);
      navigate(editUrl(source.workflow_id || workflowId, runId), { state });
    },
  });
  const close = () => {
    setOpen(false);
    start.reset();
  };
  const source = inputs.data;

  return (
    <>
      <Button type="button" onClick={() => setOpen(true)}>
        <RotateCcw className="h-4 w-4" aria-hidden="true" /> {t(MSG.rerun)}
      </Button>
      <Button type="button" variant="ghost" onClick={() => navigate(editUrl(workflowId, runId))}>
        <Pencil className="h-4 w-4" aria-hidden="true" /> {t(MSG.edit)}
      </Button>
      <Modal
        open={open}
        onClose={close}
        title={t(MSG.title)}
        footer={
          <>
            <Button type="button" variant="ghost" onClick={close}>{t(MSG.cancel)}</Button>
            <Button type="button" disabled={!source || start.isPending} onClick={() => source && start.mutate(source)}>
              {start.isPending ? t(MSG.starting) : t(MSG.confirm)}
            </Button>
          </>
        }
      >
        {inputs.isPending && <Spinner />}
        {inputs.error && <ErrorNote message={formatApiError(inputs.error, t(MSG.loadError))} />}
        {source && (
          <div className="flex flex-col gap-2 text-sm text-ink">
            <p>{t(MSG.body)}</p>
            <p>{t(source.has_clock ? MSG.clockKept : MSG.clockNow)}</p>
            {source.dropped_inputs.length > 0 && (
              <p className="text-muted">{t(MSG.dropped, { names: source.dropped_inputs.join(", ") })}</p>
            )}
          </div>
        )}
        {start.isError && keyedErrors(start.error).length === 0 && (
          <div className="mt-3"><ErrorNote message={formatApiError(start.error, t(MSG.startError))} /></div>
        )}
      </Modal>
    </>
  );
}
