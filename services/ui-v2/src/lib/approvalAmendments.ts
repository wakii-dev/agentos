/**
 * AMS sửa trên phiếu trước khi duyệt (spec access-request-chat-self-service R-10, OQ-8).
 *
 * ĐÂY LÀ CHỖ DUY NHẤT của FE giữ hợp đồng với phía server (T-5: `routes_approvals.py`,
 * `_approval_options.py`). Tách khỏi `approvalsApi.ts` vì file đó đã sát budget 500 LOC
 * (rules §6.2); `approvalsApi.ts` chỉ thêm trường `amendments` vào thân `decide`.
 *
 * Hợp đồng FE đang giả định (đối chiếu với T-5 — sửa ở ĐÂY nếu server khác):
 *  A1. Phiếu mang `editable_inputs: ApprovalEditableField[]` (trên dòng phiếu của
 *      `GET /approvals`; chấp nhận cả `payload.editable_inputs`). Mỗi ô cùng hình với ô
 *      của thẻ form chat (`chat_cards._build_field`): `{name, type, label, required, value,
 *      note?, values?, max_length?}` + `has_options: true` khi đầu vào khai
 *      `x-agentos-options-from` (lựa chọn nạp từ server) + `suggested?: string[]` (ứng viên
 *      quy trình đề xuất, vd group trong vai trò project — R-11) + `labels?: {giá trị: tên}`
 *      (tên của giá trị điền sẵn và của `suggested[]`; chỉ có khi nguồn xác nhận, vắng ⇒ hiện
 *      mã — spec approval-picker-dropdown R-7).
 *  A2. `GET /approvals/{approval_id}/options/{input_name}?q=&limit=` → `{items:[{value,
 *      label, suggested?}], has_more?, reason?}` — giá trị quy trình đề xuất
 *      (`suggested: true`, gồm cả `suggested_from` tính lại theo ô đang sửa) đứng đầu — server đọc tool bằng PAT của NGƯỜI DUYỆT, tìm theo `q`.
 *  A3. `POST /approvals/{id}/decide` thêm `amendments: {tên ô: giá trị chuỗi}` — chỉ gửi
 *      khi Đồng ý và có ô đổi; không đổi ⇒ thân y như cũ (byte-identical). Ô điền sẵn
 *      (`prefilled`, spec approval-card-prefill) để nguyên cũng vào `amendments`, tên ở
 *      `prefilled: string[]`; không có ô điền sẵn ⇒ không gửi khoá đó.
 *  A4. Giá trị sai ⇒ `422` kèm `fields: {tên ô: câu tiếng Việt}` (ở gốc thân lỗi hoặc
 *      trong `detail`), hiện ngay dưới ô.
 *  A5. Sau khi sửa, lượt chạy kiểm lại điều kiện của phiếu; không đạt ⇒ KHÔNG bước ghi
 *      nào chạy và phiếu được MỞ LẠI (phiếu mới) mang lý do ở `payload.amendment_problem`
 *      (`runtime/approval_amendments.PROBLEM_KEY`) — hộp duyệt phải hiện câu đó.
 */
import { ApiError, call, qs } from "@/lib/http";
import { defineMessages, t } from "@/lib/i18n";
import type { Approval } from "@/lib/approvalsApi";

export type ApprovalAmendments = Record<string, string>;

export interface ApprovalEditableField {
  name: string;
  type: string;
  label: string;
  required: boolean;
  /** Giá trị hiện tại của lượt chạy (điền sẵn). */
  value: string | number | boolean | null;
  note?: string | null;
  /** Lựa chọn cố định (ô `enum`). */
  values?: string[];
  max_length?: number | null;
  /** `true` ⇒ lựa chọn nạp từ server (A2), có tìm. */
  has_options?: boolean;
  /** Ứng viên quy trình đề xuất; giá trị ngoài danh sách ⇒ gắn cờ, KHÔNG chặn (R-11). */
  suggested?: string[];
  /** `true` ⇒ ô nhiều giá trị (ams-w1-auto-access-monitor R-26): mỗi giá trị một dòng. */
  multiple?: boolean;
  /** Tên của mã: `{giá trị: tên}` cho giá trị điền sẵn và `suggested[]` (A1; spec
   *  approval-picker-dropdown R-7). Chỉ có khi nguồn đã xác nhận tên — vắng ⇒ hiện mã. */
  labels?: Record<string, string>;
  /** `true` ⇒ ô điền sẵn đề xuất duy nhất của lượt chạy (spec approval-card-prefill R-1):
   *  `value` là đề xuất đó; Đồng ý vẫn gửi nó (R-4) và báo tên ô ở `prefilled` (R-8). */
  prefilled?: boolean;
  /** Nhóm của ô trên phiếu khai `repeat` (spec ams-sr-05-1-go-live R-17, AD-44), vd «Shop 83001»:
   *  các ô liền nhau cùng nhóm vẽ thành một khối có tiêu đề. Vắng ⇒ ô đứng riêng như cũ. */
  group?: string | null;
}

/** Tên của một giá trị theo `labels`, `null` khi không có tên khác mã (không bao giờ đoán). */
export function labelOf(labels: Record<string, string> | undefined, value: string): string | null {
  const name = labels?.[value];
  return typeof name === "string" && name.trim() !== "" && name !== value ? name : null;
}

/** `Tên (mã)` khi có tên, `mã` khi không — một chỗ định dạng cho ô, chip và các dòng phụ. */
export function displayValue(labels: Record<string, string> | undefined, value: string): string {
  const name = labelOf(labels, value);
  return name ? `${name} (${value})` : value;
}

/** Các giá trị của ô nhiều giá trị: mỗi dòng một giá trị, bỏ rỗng + trùng (giống server). */
export function multiItems(value: string): string[] {
  const out: string[] = [];
  for (const raw of value.split("\n")) {
    const v = raw.trim();
    if (v && !out.includes(v)) out.push(v);
  }
  return out;
}

export interface ApprovalOption {
  value: string;
  label: string;
  /** `true` ⇒ quy trình đề xuất giá trị này (hiện đầu danh sách, R-11); `false` ⇒ có đề
   *  xuất nhưng giá trị này nằm ngoài; vắng ⇒ ô không có đề xuất. */
  suggested?: boolean;
}

export interface ApprovalOptionsPage {
  items: ApprovalOption[];
  has_more?: boolean;
  /** Lý do server không nạp được danh sách (vd người duyệt chưa có PAT) — `null` khi nạp được. */
  reason?: string | null;
}

/** Số lựa chọn mỗi lần tìm — đủ để chọn, không biến ô chọn thành bảng. */
export const APPROVAL_OPTIONS_LIMIT = 20;

const MSG = defineMessages({
  offSuggested: { id: "work.approvals.amend.off-suggested", defaultMessage: "Ngoài danh sách đề xuất", description: "Huy hiệu: giá trị ô sửa nằm ngoài danh sách quy trình đề xuất" },
  useTyped: { id: "work.approvals.amend.use-typed", defaultMessage: "Dùng giá trị đã gõ", description: "Dòng trong ô chọn để dùng nguyên chữ đã gõ" },
  unpicked: {
    id: "work.approvals.amend.unpicked-term",
    defaultMessage: "Anh chị đã gõ «{term}» nhưng chưa chọn — bấm «{useTyped}» hoặc xoá ô tìm.",
    description: "Lỗi khi ô chọn còn chữ đã gõ chưa chọn; {term} = chữ đã gõ, {useTyped} = nhãn dòng 'Dùng giá trị đã gõ'",
  },
});

/** Descriptor — dịch bằng `t()` lúc render. */
export const OFF_SUGGESTED_LABEL = MSG.offSuggested;

/** Dòng của ô chọn dùng nguyên chữ đã gõ (danh sách chỉ là đề xuất — R-11, T-22). Descriptor. */
export const USE_TYPED_LABEL = MSG.useTyped;

/** Lỗi khi bấm Đồng ý mà ô chọn còn chữ đã gõ chưa chọn — không âm thầm bỏ chữ đó. */
export function unpickedTermError(term: string): string {
  return t(MSG.unpicked, { term: term.trim(), useTyped: t(USE_TYPED_LABEL) });
}

function isField(value: unknown): value is ApprovalEditableField {
  if (!value || typeof value !== "object") return false;
  const f = value as Record<string, unknown>;
  return typeof f.name === "string" && f.name.trim() !== "" && typeof f.label === "string";
}

/** `labels` đọc phòng thủ: chỉ nhận cặp chuỗi → chuỗi; sai hình ⇒ `undefined`. */
function labelsOf(raw: unknown): Record<string, string> | undefined {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return undefined;
  const pairs = Object.entries(raw as Record<string, unknown>)
    .filter((e): e is [string, string] => typeof e[1] === "string");
  return pairs.length > 0 ? Object.fromEntries(pairs) : undefined;
}

/** Tên của mã theo từng ô của MỘT phiếu: `GET /approvals/{id}/labels` → `labels`. */
export type ApprovalCardLabels = Record<string, Record<string, string>>;

/** `labels` của phiếu, đọc phòng thủ: chỉ nhận `{ô: {giá trị: tên}}` toàn chuỗi; sai hình ⇒ bỏ. */
export function cardLabelsOf(raw: unknown): ApprovalCardLabels {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
  const out: ApprovalCardLabels = {};
  for (const [name, names] of Object.entries(raw as Record<string, unknown>)) {
    const own = labelsOf(names);
    if (own) out[name] = own;
  }
  return out;
}

/** Các ô sửa được kèm tên của mã (server tra theo phiếu đang mở); chưa có / lỗi ⇒ giữ nguyên. */
export function withCardLabels(
  fields: ApprovalEditableField[], cardLabels: ApprovalCardLabels | undefined,
): ApprovalEditableField[] {
  if (!cardLabels || Object.keys(cardLabels).length === 0) return fields;
  return fields.map((f) => (cardLabels[f.name] ? { ...f, labels: { ...f.labels, ...cardLabels[f.name] } } : f));
}

/** Ô sửa được của phiếu (A1), đọc phòng thủ: phần tử sai hình bị bỏ, không làm vỡ hộp duyệt. */
export function editableInputsOf(approval: Approval | null | undefined): ApprovalEditableField[] {
  const own = (approval as { editable_inputs?: unknown } | null | undefined)?.editable_inputs;
  const raw = own ?? approval?.payload?.editable_inputs;
  if (!Array.isArray(raw)) return [];
  return raw.filter(isField).map((f) => ({
    ...f,
    type: typeof f.type === "string" ? f.type : "text",
    required: f.required === true,
    values: Array.isArray(f.values) ? f.values.filter((v): v is string => typeof v === "string") : undefined,
    suggested: Array.isArray(f.suggested) ? f.suggested.filter((v): v is string => typeof v === "string") : undefined,
    labels: labelsOf(f.labels),
    prefilled: f.prefilled === true,
  }));
}

/** Khoá lý do của phiếu mở lại (A5) — mirror `approval_amendments.PROBLEM_KEY`. */
export const AMENDMENT_PROBLEM_KEY = "amendment_problem";

/** Lý do phiếu được mở lại sau khi sửa (A5), `null` khi không có. */
export function amendmentProblemOf(approval: Approval | null | undefined): string | null {
  const raw = approval?.payload?.[AMENDMENT_PROBLEM_KEY];
  return typeof raw === "string" && raw.trim() !== "" ? raw.trim() : null;
}

/** Giá trị đang có của ô dưới dạng chuỗi (hợp đồng `amendments` là chuỗi). */
export function currentValue(field: ApprovalEditableField): string {
  return field.value === null || field.value === undefined ? "" : String(field.value);
}

/** Chỉ các ô ĐÃ đổi so với giá trị của lượt chạy (A3). */
export function changedAmendments(
  fields: ApprovalEditableField[], edits: ApprovalAmendments,
): ApprovalAmendments {
  const out: ApprovalAmendments = {};
  for (const field of fields) {
    const next = edits[field.name];
    if (next !== undefined && next.trim() !== currentValue(field).trim()) out[field.name] = next.trim();
  }
  return out;
}

/** Ô điền sẵn người duyệt để nguyên (approval-card-prefill R-4/R-8): `{tên ô: giá trị điền sẵn}`
 *  — Đồng ý gửi kèm các ô này (phiếu duyệt đúng cái đang hiện) và báo tên ở `prefilled`. */
export function keptPrefilled(
  fields: ApprovalEditableField[], edits: ApprovalAmendments,
): ApprovalAmendments {
  const out: ApprovalAmendments = {};
  for (const field of fields) {
    const shown = currentValue(field).trim();
    const next = edits[field.name];
    if (field.prefilled && shown !== "" && (next === undefined || next.trim() === shown)) out[field.name] = shown;
  }
  return out;
}

/** Cờ R-11: quy trình có ứng viên và giá trị không nằm trong số đó. */
export function isOffSuggested(field: ApprovalEditableField, value: string): boolean {
  const list = field.suggested ?? [];
  return list.length > 0 && value.trim() !== "" && !list.includes(value.trim());
}

/** `422` theo ô (A4) → `{tên ô: câu}`; lỗi khác ⇒ `{}` (hiện ở câu lỗi chung). */
export function amendmentFieldErrors(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError) || error.status !== 422) return {};
  try {
    const body = JSON.parse(error.body) as { fields?: unknown; detail?: { fields?: unknown } };
    const fields = body.fields ?? (body.detail && typeof body.detail === "object" ? body.detail.fields : null);
    if (!fields || typeof fields !== "object") return {};
    return Object.fromEntries(
      Object.entries(fields as Record<string, unknown>).filter(([, v]) => typeof v === "string"),
    ) as Record<string, string>;
  } catch {
    return {};
  }
}

export const approvalAmendmentsApi = {
  /** Tên của mã trên MỘT phiếu (spec approval-picker-dropdown R-7, #3081): `{tên ô: {giá trị: tên}}`.
   *  Tra khi người duyệt mở phiếu, không theo cả danh sách; lỗi / chậm ⇒ thiếu khoá, hiện mã. */
  async labels(approvalId: string): Promise<ApprovalCardLabels> {
    const body = await call<{ labels?: unknown }>(`/approvals/${encodeURIComponent(approvalId)}/labels`);
    return cardLabelsOf(body?.labels);
  },
  /** A2 — lựa chọn của một ô sửa được, tìm theo `q`. `values` = các ô đang sửa trên phiếu
   *  (chưa lưu): danh sách phụ thuộc ô khác (vai trò CỦA project đang chọn, #1831) đọc theo đó. */
  options(approvalId: string, inputName: string, q: string,
    values?: Record<string, string>): Promise<ApprovalOptionsPage> {
    const path = `/approvals/${encodeURIComponent(approvalId)}/options/${encodeURIComponent(inputName)}`;
    const sent = values && Object.keys(values).length > 0 ? JSON.stringify(values) : null;
    return call(`${path}${qs({ q: q || null, limit: APPROVAL_OPTIONS_LIMIT, values: sent })}`);
  },
};
