/**
 * Phần BIỂU MẪU của state phiên dạy (wizard bước 2→5 + bảng "Kích hoạt") — hàm thuần.
 *
 * KHÔNG phải state container thứ hai: `teachReducer` (writer DUY NHẤT, rules §3.4 INV-1) ủy
 * các hành động biểu mẫu cho hàm dưới đây — tách file chỉ vì ngân sách 500 LOC (§6.2, nợ
 * D-3 của S2-I1), cùng mẫu với `teachDeviceReducer` / `teachLiveReducer`.
 *
 * Luật mới ở đây (spec `teach-recorded-workflow-e2e` R-7 · R-12 · R-15, INV-1): danh sách
 * tham số, người nhận thêm và múi giờ gõ TRƯỚC khi kích hoạt là bản nháp BỀN — sửa ⇒ cờ
 * `formEdits.<khoá>` (HYDRATE không đè chữ đang gõ) ⇒ `useTeachFormDraft` ghi
 * `PATCH form_draft` (gộp nông). Lần ghi lỗi ⇒ `FORM_SAVE_FAILED` (nói rõ, không nuốt).
 */
import { syncedScheduleForm } from "@/components/teach/teachReducerHydrate";
import type { DescribeColumn, DeriveResponse, FullValidateStatus, OutputConfig } from "@/lib/types";
import type { TeachFormPatch, TeachState, WizardStep } from "@/components/teach/teachReducer";

export type TeachFormAction =
  /** Người dùng sửa một field biểu mẫu (tên / lịch / nhân viên số phụ trách / danh sách / người nhận). */
  | { type: "FORM_CHANGED"; patch: TeachFormPatch }
  | { type: "STEP_CHANGED"; step: WizardStep }
  /** Người dùng sửa cách tính các cột ở bước 3. */
  | { type: "COLUMNS_CHANGED"; columns: DescribeColumn[] }
  /** Người dùng đổi định dạng/tên file kết quả. */
  | { type: "OUTPUT_CONFIG_CHANGED"; config: OutputConfig }
  /** Mầm mặc định suy từ file kết quả mẫu — CHỈ áp khi chưa có lựa chọn nào. */
  | { type: "OUTPUT_CONFIG_SEEDED"; config: OutputConfig }
  | { type: "BUILD_DONE"; built: DeriveResponse }
  | { type: "BUILD_CLEARED" }
  | { type: "FULL_VALIDATE_CHANGED"; status: FullValidateStatus | undefined }
  /** Ghi `form_draft` (danh sách / người nhận / lịch) bị server từ chối — chữ tiếng Việt. */
  | { type: "FORM_SAVE_FAILED"; message: string }
  /** Ghi `form_draft` thành công ⇒ bỏ câu lỗi cũ. */
  | { type: "FORM_SAVED" };

const FORM_ACTIONS: ReadonlySet<string> = new Set([
  "FORM_CHANGED", "STEP_CHANGED", "COLUMNS_CHANGED", "OUTPUT_CONFIG_CHANGED", "OUTPUT_CONFIG_SEEDED",
  "BUILD_DONE", "BUILD_CLEARED", "FULL_VALIDATE_CHANGED", "FORM_SAVE_FAILED", "FORM_SAVED",
]);

export function isFormAction(action: { type: string }): action is TeachFormAction {
  return FORM_ACTIONS.has(action.type);
}

/** Thuần: cùng (state, action) ⇒ cùng kết quả. */
export function reduceForm(state: TeachState, action: TeachFormAction): TeachState {
  switch (action.type) {
    case "FORM_CHANGED": {
      const patch = action.patch;
      const touchedSchedule = "scheduleMode" in patch || "scheduleFreq" in patch
        || "scheduleTime" in patch || "schedule" in patch;
      return {
        ...state,
        form: syncedScheduleForm(state.form, patch),
        formEdits: {
          ...state.formEdits,
          ...("name" in patch ? { name: true } : {}),
          ...(touchedSchedule ? { schedule: true } : {}),
          ...("paramSets" in patch ? { paramSets: true } : {}),
          ...("notifyExtras" in patch ? { notifyExtras: true } : {}),
        },
      };
    }

    case "STEP_CHANGED":
      // Người dùng điều hướng ⇒ bước do FE giữ (`stepPinned`), và backend được
      // ghi `phase` ở chỗ gọi nên mở lại phiên vẫn về đúng bước này.
      return { ...state, form: { ...state.form, step: action.step }, stepPinned: true };

    case "COLUMNS_CHANGED":
      return {
        ...state,
        build: { ...state.build, columns: action.columns },
        formEdits: { ...state.formEdits, columns: true },
      };

    case "OUTPUT_CONFIG_CHANGED":
      return {
        ...state,
        build: { ...state.build, outputConfig: action.config },
        formEdits: { ...state.formEdits, outputConfig: true },
      };

    case "OUTPUT_CONFIG_SEEDED":
      // Mầm mặc định KHÔNG được đè lựa chọn đã có (của người dùng hay của phiên).
      if (state.build.outputConfig) return state;
      return { ...state, build: { ...state.build, outputConfig: action.config } };

    case "BUILD_DONE":
      return {
        ...state,
        // Đội vừa dựng lại ⇒ kết quả "dữ liệu thật" của cách tính CŨ hết hiệu lực.
        build: { ...state.build, built: action.built, nonce: state.build.nonce + 1, fullValidate: undefined },
        formEdits: { ...state.formEdits, built: false },
        // Đội đổi là bản nháp đổi ⇒ phán quyết chạy thử cũ không chứng minh được gì
        // nữa (cùng luật với `DRAFT_CHANGED` — hội thoại và biểu mẫu nói một chuyện).
        trialStale: state.trial !== null,
      };

    case "BUILD_CLEARED":
      return {
        ...state,
        build: { ...state.build, built: null, nonce: state.build.nonce + 1, fullValidate: undefined },
        formEdits: { ...state.formEdits, built: true },
        trialStale: state.trial !== null,
      };

    case "FULL_VALIDATE_CHANGED":
      // Trạng thái không đổi ⇒ trả về CHÍNH state cũ. `FullValidatePanel` báo lên
      // từ trong một `useEffect`, nên tạo object mới khi không có gì đổi là tự ký
      // một vòng render vô hạn (React chỉ bỏ qua khi state y nguyên tham chiếu).
      if (state.build.fullValidate === action.status) return state;
      return { ...state, build: { ...state.build, fullValidate: action.status } };

    case "FORM_SAVE_FAILED":
      return { ...state, formSaveError: action.message };

    case "FORM_SAVED":
      return state.formSaveError === null ? state : { ...state, formSaveError: null };

    default:
      return state;
  }
}
