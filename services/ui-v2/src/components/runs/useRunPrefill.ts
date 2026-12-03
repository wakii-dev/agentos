/**
 * Form chạy mở từ một ca cũ (`/workflows/:wf/run?from=<run_id>`, spec run-rerun R-2, D-8): nạp dữ
 * liệu đầu vào của ca đó (`GET /v2/runs/{id}/inputs`) và dựng giá trị ban đầu của form. Lỗi của
 * "Chạy lại" (422 theo ô) đi theo router state `rerunErrors` để form báo đúng ô (R-3).
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useLocation, useSearchParams } from "react-router-dom";
import { api } from "@/lib/api";
import type { CodedFieldError } from "@/lib/recordingStepsApi";
import type { WorkflowInput } from "@/lib/types";
import { isFileInput, isMultiFileInput } from "@/pages/workflowRunInputs";
import { codedErrorKey, prefillFromRun, type RunPrefill } from "@/components/runs/runFormModel";

/** Router state mà nút "Chạy lại" gửi sang form khi server báo lỗi theo ô. */
export interface RerunNavigationState {
  rerunErrors?: CodedFieldError[];
}

function carriedErrors(state: unknown): CodedFieldError[] {
  const items = (state as RerunNavigationState | null)?.rerunErrors;
  return Array.isArray(items) ? items.filter((item) => !!item && Array.isArray(item.loc)) : [];
}

/** Khoá tệp của ô còn đúng là khoá của ca cũ (người dùng chưa chọn tệp mới). */
export function sameUpload(a: string | string[] | undefined, b: string | string[] | undefined): boolean {
  if (a === undefined || b === undefined) return false;
  return JSON.stringify(a) === JSON.stringify(b);
}

export function useRunPrefill(visible: WorkflowInput[], workflowReady: boolean) {
  const [params] = useSearchParams();
  const fromRunId = params.get("from");
  const location = useLocation();
  const [carried, setCarried] = useState<CodedFieldError[]>(() => carriedErrors(location.state));
  const query = useQuery({
    queryKey: ["run-inputs", fromRunId], queryFn: () => api.getRunInputs(fromRunId ?? ""),
    enabled: !!fromRunId, retry: false, staleTime: Infinity,
  });
  const prefill: RunPrefill | null = query.data && workflowReady
    ? prefillFromRun(visible, query.data, isFileInput, isMultiFileInput) : null;
  return {
    /** Đang nạp dữ liệu ca cũ — form chờ, không để người dùng gõ rồi bị ghi đè. */
    loading: !!fromRunId && query.isPending,
    error: query.error,
    prefill,
    dropped: query.data?.dropped_inputs ?? [],
    /** Ca cũ có mốc thời gian (R-4): giá trị tương đối giải theo mốc đó; không có ⇒ theo lúc chạy lại. */
    hasClock: query.data?.has_clock ?? false,
    /** Chỉ gửi `rerun_of` khi đã đọc được ca cũ (cùng cổng quyền với server). */
    rerunOf: query.data && fromRunId ? fromRunId : undefined,
    carried,
    /** Người dùng sửa ô ⇒ bỏ lỗi mang sang của ô đó. */
    clearCarried: (name: string) => setCarried((items) => (items.some((item) => codedErrorKey(item) === name)
      ? items.filter((item) => codedErrorKey(item) !== name) : items)),
  };
}
