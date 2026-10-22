/**
 * Danh sách tham số của một bước lặp (map) — typed client cho thẻ "Bước làm trên máy"
 * (spec `teach-recorded-workflow-e2e` R-5 · R-7 · R-20; hợp đồng `WorkflowParamSet*`; BE `services/api/routes_workflow_param_sets.py`). Schema tham số
 * của bản ghi đọc qua `lib/recordingStepsApi.ts::getParams` (một client, không bản thứ hai).
 *
 * Các dòng là DỮ LIỆU (`workflow_param_sets`), không phải N bước copy. Trong lúc dạy,
 * quy trình chưa có mã (kích hoạt mới sinh `workflow_id`) nên dòng nằm trong
 * `teachReducer.state.form.paramSets` và được LƯU ngay sau khi kích hoạt (handoff S2-I1
 * AD-S2I1-3). Giá trị do MỘT validator ở server kiểm (`param_invalid`, 422).
 *
 * Mọi request qua `lib/http.ts::call` (rules §3.7).
 */
import { ApiError, call } from "@/lib/http";
import type { RecordingParam, RecordingParamsView } from "@/lib/recordingStepsApi";

export type { RecordingParam, RecordingParamsView };

export type ParamScalar = string | number | boolean;

export interface WorkflowParamSetRow {
  /** Mã dòng do server sinh (`wpr_…`); bỏ trống cho dòng mới. */
  row_key?: string | null;
  /** Nhãn dòng hiện ở lượt chạy + hộp đăng nhập ("Đà Nẵng"). */
  label: string;
  values: Record<string, ParamScalar>;
}

/** `fresh` = mỗi dòng một tài khoản ⇒ hồ sơ trình duyệt cách ly theo dòng (R-20b). */
export type LoginPolicy = "fresh" | "shared";

export interface WorkflowParamSet {
  param_set_id: string;
  workflow_id: string;
  step_id: string;
  login_policy: LoginPolicy;
  rows: WorkflowParamSetRow[];
  status: "active" | "archived";
  /** Tham số `iterate` của bản ghi thân bước lặp = cột có kiểu của bảng (review UI-3). */
  iterate_params?: RecordingParam[];
}

export const teachParamSetApi = {
  /** Danh sách đang dùng; bước lặp chưa có danh sách ⇒ `null` (server 404). */
  async get(workflowId: string, stepId: string): Promise<WorkflowParamSet | null> {
    try {
      return await call<WorkflowParamSet>(
        `/workflows/${encodeURIComponent(workflowId)}/param-sets/${encodeURIComponent(stepId)}`,
      );
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    }
  },

  put(
    workflowId: string,
    stepId: string,
    body: { login_policy: LoginPolicy; rows: WorkflowParamSetRow[] },
  ): Promise<WorkflowParamSet> {
    return call(
      `/workflows/${encodeURIComponent(workflowId)}/param-sets/${encodeURIComponent(stepId)}`,
      { method: "PUT", body },
    );
  },

};

/** Các tham số được LẶP theo dòng (`mode: iterate`) — mỗi cái là một cột của bảng. */
export function iterateParams(view: RecordingParamsView | null | undefined): RecordingParam[] {
  return (view?.param_schema?.params ?? []).filter((param) => param.mode === "iterate");
}
