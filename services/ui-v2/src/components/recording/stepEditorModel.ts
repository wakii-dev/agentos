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
import {
  SCREENSHOT_ACTION, SCREENSHOT_DEFAULT_SCOPE, SCREENSHOT_NAME_PATTERN, runtimeParamOf, runtimePlaceholder,
  type ScreenshotFields,
} from "@/lib/recordingApi";
import type { RecordingEffect, RecordingStepsView, StoredStep } from "@/lib/recordingStepsApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  loginEnd: { id: "teach.step-editor-model.login-end", defaultMessage: "Hết pha đăng nhập", description: "Mô tả dòng mốc kết thúc phần đăng nhập (chỉ hiển thị, không gửi server)" },
});

/** Dòng giả đánh dấu "hết pha đăng nhập" — KHÔNG bao giờ được ghi xuống backend. */
export const LOGIN_BOUNDARY_ACTION = "__login_phase_end";

/** Tham số ngày mà engine hiểu (khớp `RUNTIME_PARAM_RE` của RecordingReview). */
export const DATE_PARAMS = ["date_from", "date_to"] as const;
export type DateParam = (typeof DATE_PARAMS)[number];

/**
 * Hình dạng tối thiểu một dòng của bảng — chung cho hai host (Studio: `EditableStep`;
 * Dạy việc: `TeachStep`). `move`/`remove`/`setSelector` chạy trên nó.
 */
export interface StepRow {
  _id: string;
  seq: number;
  action?: string;
  selectors?: { strategy?: string; value?: string }[];
  value?: string | null;
  url?: string | null;
  description_auto?: string;
  sensitive?: boolean;
  effect?: RecordingEffect;
  submits?: boolean;
}

export interface EditableStep extends RecordingStep, ScreenshotFields {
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
    description_auto: t(MSG.loginEnd),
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
      return s.action === SCREENSHOT_ACTION ? { ...cleanScreenshot(rest), seq: i } : { ...rest, seq: i };
    });
}

// ── Bước "Chụp ảnh" (spec recording-screenshot-evidence R-1 · R-8) ────────────────

/** Lỗi của một bước chụp — chặn lưu, hiện ngay tại dòng. */
export type ScreenshotIssue = "name_pattern" | "name_duplicate" | "selector_missing";

let shotSerial = 0;

/** Bước chụp mới: tên `screenshot-<n>` chưa dùng, chụp cả trang (mặc định OQ-5). */
export function makeScreenshot(steps: EditableStep[]): EditableStep {
  const taken = new Set(steps.map((s) => s.name));
  let n = 1;
  while (taken.has(`screenshot-${n}`)) n += 1;
  shotSerial += 1;
  return {
    _id: `shot-${shotSerial}`,
    seq: 0,
    action: SCREENSHOT_ACTION,
    name: `screenshot-${n}`,
    scope: SCREENSHOT_DEFAULT_SCOPE,
    selectors: [],
    value: null,
    timeout_seconds: 30,
    dynamic: false,
    sensitive: false,
    description_auto: "",
  };
}

/** Chèn `step` ngay sau dòng `index` (`-1` ⇒ đầu danh sách). */
export function insertAfter<T>(steps: T[], index: number, step: T): T[] {
  const at = Math.max(0, Math.min(index + 1, steps.length));
  return [...steps.slice(0, at), step, ...steps.slice(at)];
}

export function setScreenshot(steps: EditableStep[], id: string, patch: ScreenshotFields): EditableStep[] {
  return steps.map((s) => (s._id === id ? { ...s, ...patch } : s));
}

/** Ô "vùng che": mỗi dòng một dấu nhận biết; giữ dòng trống khi đang gõ, lọc lúc lưu. */
export function maskText(step: EditableStep): string {
  return (step.mask ?? []).map((m) => m.value).join("\n");
}

export function setMaskText(steps: EditableStep[], id: string, text: string): EditableStep[] {
  return steps.map((s) => {
    if (s._id !== id) return s;
    const before = s.mask ?? [];
    return { ...s, mask: text.split("\n").map((value, i) => ({ strategy: before[i]?.strategy ?? "css", value })) };
  });
}

/** Lỗi theo `_id` của các bước chụp: tên sai mẫu, tên trùng, chụp một vùng mà thiếu dấu nhận biết. */
export function screenshotIssues(steps: EditableStep[]): Map<string, ScreenshotIssue[]> {
  const shots = steps.filter((s) => s.action === SCREENSHOT_ACTION);
  const count = new Map<string, number>();
  for (const s of shots) count.set(s.name ?? "", (count.get(s.name ?? "") ?? 0) + 1);
  const issues = new Map<string, ScreenshotIssue[]>();
  for (const s of shots) {
    const found: ScreenshotIssue[] = [];
    if (!SCREENSHOT_NAME_PATTERN.test(s.name ?? "")) found.push("name_pattern");
    else if ((count.get(s.name ?? "") ?? 0) > 1) found.push("name_duplicate");
    if (s.scope === "element" && !s.selectors.some((sel) => sel.value.trim() !== "")) found.push("selector_missing");
    if (found.length > 0) issues.set(s._id, found);
  }
  return issues;
}

/** Bỏ phần không thuộc `scope` đã chọn: chỉ `element` mang selector; vùng che trống không gửi. */
function cleanScreenshot<T extends RecordingStep & ScreenshotFields>(step: T): T {
  const mask = (step.mask ?? []).map((m) => ({ ...m, value: m.value.trim() })).filter((m) => m.value !== "");
  const { mask: _drop, ...rest } = step;
  void _drop;
  return {
    ...rest,
    selectors: step.scope === "element" ? step.selectors.filter((sel) => sel.value.trim() !== "") : [],
    ...(mask.length > 0 ? { mask } : {}),
  } as T;
}

export function move<T>(steps: T[], index: number, delta: -1 | 1): T[] {
  const target = index + delta;
  if (index < 0 || index >= steps.length || target < 0 || target >= steps.length) return steps;
  const next = [...steps];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

export function remove<T extends { _id: string }>(steps: T[], id: string): T[] {
  return steps.filter((s) => s._id !== id);
}

export function setSelector<T extends StepRow>(steps: T[], id: string, value: string): T[] {
  return steps.map((s) => {
    if (s._id !== id) return s;
    const selectors = s.selectors ?? [];
    return { ...s, selectors: [{ strategy: selectors[0]?.strategy ?? "css", value }, ...selectors.slice(1)] };
  });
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

// ── Host "teach": danh sách bước theo `/recordings/{id}/steps` (R-3 · R-4) ─────────
//
// Khác Studio ở MỘT luật: lưu giữ **seq GỐC** của mỗi bước (server đánh số lại và dời
// bind/check theo bước — `PUT /recordings/{id}/steps`). Mốc đăng nhập là một bước THẬT
// đã lưu (có seq), không phải dòng giả của FE.

/** Một bước của host dạy việc = bước đã lưu nguyên vẹn + khoá React. */
export type TeachStep = StoredStep & { _id: string };

/**
 * Nạp bước từ server. Bản ghi đã được phân loại `read` mà bước chưa mang `effect` ⇒ điền
 * `read` cho từng bước, để một lần lưu (vd xoá bước nhiễu) không âm thầm siết bản ghi
 * thành `write` (server suy loại từ bước; thiếu ⇒ coi như ghi — nợ S1-merge P3).
 */
export function fromStepsView(view: RecordingStepsView): TeachStep[] {
  return view.steps.map((s) => ({
    ...s,
    ...(view.effect === "read" && !s.effect && s.action !== LOGIN_BOUNDARY_ACTION ? { effect: "read" as const } : {}),
    _id: `seq-${s.seq}`,
  }));
}

/** Thân `PUT /recordings/{id}/steps`: bỏ khoá FE, GIỮ seq gốc, giữ thứ tự mới. */
export function toStepListPayload(steps: TeachStep[]): StoredStep[] {
  return steps.map((s) => {
    const { _id, ...rest } = s;
    void _id;
    return rest;
  });
}

export function setEffect(steps: TeachStep[], id: string, effect: RecordingEffect): TeachStep[] {
  return steps.map((s) => (s._id === id ? { ...s, effect } : s));
}

/** Đánh dấu / bỏ đánh dấu "bước gửi" tường minh (điểm xác nhận R-13). */
export function toggleSubmit(steps: TeachStep[], id: string): TeachStep[] {
  return steps.map((s) => (s._id === id ? { ...s, submits: !s.submits } : s));
}

/** Bỏ mọi bước có seq trong danh sách (vd các bước nhiễu được gợi ý). */
export function removeSeqs(steps: TeachStep[], seqs: number[]): TeachStep[] {
  const drop = new Set(seqs);
  return steps.filter((s) => !drop.has(s.seq));
}

/** Đã đổi so với bản đã lưu chưa (so payload — thứ tự, bước, nội dung). */
export function isDirty(steps: TeachStep[], view: RecordingStepsView): boolean {
  return JSON.stringify(toStepListPayload(steps)) !== JSON.stringify(toStepListPayload(fromStepsView(view)));
}
