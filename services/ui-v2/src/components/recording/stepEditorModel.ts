/**
 * Mô hình thuần (không React) cho màn "Sửa các bước" của một bản ghi.
 *
 * Giữ đúng ba luật của bản v2 vì backend phụ thuộc vào chúng:
 *   1. `seq` được **đánh số lại 0..n-1** khi lưu — xóa/đổi thứ tự mà giữ seq cũ thì
 *      engine replay sai thứ tự (silent-wrong).
 *   2. Mốc kết thúc đăng nhập là **một dòng giả** `__login_phase_end` chỉ tồn tại ở
 *      FE; khi lưu nó bị lọc ra và chuyển thành số `session_phase_end` = vị trí mốc.
 *   3. Khi gán một bước ngày sang tham số runtime, **giữ lại giá trị gốc** (`_literal`)
 *      để đổi về "ngày cố định" không làm mất ngày đã ghi.
 *
 * Tách khỏi component để test được bằng hàm thuần (đỏ khi gỡ luật).
 */
import type { RecordingStep } from "@/lib/types";
import { runtimeParamOf, runtimePlaceholder } from "@/lib/recordingApi";

/** Dòng giả đánh dấu "hết pha đăng nhập" — KHÔNG bao giờ được ghi xuống backend. */
export const LOGIN_BOUNDARY_ACTION = "__login_phase_end";

/** Tham số ngày mà engine hiểu (khớp `RUNTIME_PARAM_RE` của RecordingReview). */
export const DATE_PARAMS = ["date_from", "date_to"] as const;
export type DateParam = (typeof DATE_PARAMS)[number];

export interface EditableStep extends RecordingStep {
  /** Khóa ổn định cho React + thao tác sửa (không ghi xuống backend). */
  _id: string;
  /** Giá trị ngày gốc đã ghi, để quay về "cố định" sau khi gán tham số. */
  _literal?: string;
}

export function fromRecording(steps: RecordingStep[]): EditableStep[] {
  return steps.map((s, i) => ({
    ...s,
    _id: `step-${i}-${s.seq}`,
    _literal: runtimeParamOf(s.value) ? undefined : (s.value ?? undefined),
  }));
}

export function boundaryIndex(steps: EditableStep[]): number {
  return steps.findIndex((s) => s.action === LOGIN_BOUNDARY_ACTION);
}

export function makeBoundary(): EditableStep {
  return {
    _id: `boundary-${Date.now()}`,
    seq: -1,
    action: LOGIN_BOUNDARY_ACTION,
    selectors: [],
    value: null,
    timeout_seconds: 0,
    dynamic: false,
    sensitive: false,
    description_auto: "Hết pha đăng nhập",
  };
}

/** Payload gửi backend: bỏ field chỉ-FE, lọc dòng mốc, đánh số lại `seq`. */
export function toPayloadSteps(steps: EditableStep[]): RecordingStep[] {
  return steps
    .filter((s) => s.action !== LOGIN_BOUNDARY_ACTION)
    .map((s, i) => {
      const { _id, _literal, ...rest } = s;
      void _id;
      void _literal;
      return { ...rest, seq: i };
    });
}

export function move(steps: EditableStep[], index: number, delta: -1 | 1): EditableStep[] {
  const target = index + delta;
  if (index < 0 || index >= steps.length || target < 0 || target >= steps.length) return steps;
  const next = [...steps];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

export function remove(steps: EditableStep[], id: string): EditableStep[] {
  return steps.filter((s) => s._id !== id);
}

export function setSelector(steps: EditableStep[], id: string, value: string): EditableStep[] {
  return steps.map((s) =>
    s._id === id
      ? { ...s, selectors: [{ strategy: s.selectors[0]?.strategy ?? "css", value }, ...s.selectors.slice(1)] }
      : s,
  );
}

export function setValue(steps: EditableStep[], id: string, value: string): EditableStep[] {
  return steps.map((s) => (s._id === id ? { ...s, value, _literal: runtimeParamOf(value) ? s._literal : value } : s));
}

/**
 * Gán / bỏ gán một bước vào tham số ngày runtime.
 * `param = ""` ⇒ trả về giá trị cố định đã ghi (`_literal`), `dynamic = false`.
 */
export function bindDate(steps: EditableStep[], id: string, param: DateParam | ""): EditableStep[] {
  return steps.map((s) => {
    if (s._id !== id) return s;
    const literal = s._literal ?? (runtimeParamOf(s.value) ? undefined : (s.value ?? undefined));
    if (param) return { ...s, _literal: literal, value: runtimePlaceholder(param), dynamic: true };
    return { ...s, _literal: literal, value: literal ?? "", dynamic: false };
  });
}

/** Tham số ngày đang gán cho bước (`""` = ngày cố định). */
export function dateParamOf(step: EditableStep): DateParam | "" {
  const param = runtimeParamOf(step.value);
  return param === "date_from" || param === "date_to" ? param : "";
}
