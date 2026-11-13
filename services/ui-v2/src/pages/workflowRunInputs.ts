import type { WorkflowInput, WorkflowRunForm } from "@/lib/types";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  deriveFromSlot: { id: "work.workflows.run.derive-from-slot", defaultMessage: "Để trống để tự lấy từ {source}.", description: "Gợi ý dưới ô tự suy được từ một ô khác; {source} = nhãn ô nguồn (vd Mã ticket Jira)" },
  deriveLookup: { id: "work.workflows.run.derive-lookup", defaultMessage: "Để trống để tự tra theo {source} trên hệ thống nguồn.", description: "Gợi ý dưới ô tự tra từ hệ thống nguồn theo giá trị một ô khác; {source} = nhãn ô đó" },
  deriveGeneric: { id: "work.workflows.run.derive-generic", defaultMessage: "Để trống để hệ thống tự điền khi chạy.", description: "Gợi ý dưới ô hệ thống tự điền khi chạy (không nêu được ô nguồn)" },
});

export function isFileInput(input: WorkflowInput): boolean {
  const type = (input.type ?? "").toLowerCase();
  return type === "file" || type === "file[]" || input.source === "upload";
}

export function isMultiFileInput(input: WorkflowInput): boolean {
  return (input.type ?? "").toLowerCase().endsWith("[]");
}

/**
 * Số cột của form chạy (spec hr-bhxh-worker-consolidation R-9): định nghĩa khai
 * `form.columns: 2` mới thành lưới 2 cột; vắng/khác ⇒ 1 cột (form như cũ).
 */
export function formColumns(detail: { form?: WorkflowRunForm | null }): 1 | 2 {
  return detail.form?.columns === 2 ? 2 : 1;
}

/** Kiểu ô cần cả dòng: nội dung dài (đối tượng/JSON, đoạn văn). */
const WIDE_TYPES = new Set(["object", "json", "textarea"]);

/** Ô "rộng" chiếm cả hai cột: ô đối tượng/JSON/đoạn văn và ô nhiều tệp. */
export function isWideInput(input: WorkflowInput): boolean {
  if (isFileInput(input)) return isMultiFileInput(input);
  return WIDE_TYPES.has((input.type ?? "").toLowerCase());
}

/**
 * Lớp của lưới form chạy: 2 cột chỉ từ màn `md` trở lên (màn hẹp vẫn 1 cột). Chuỗi lớp
 * viết nguyên văn để Tailwind quét được.
 */
export function runFormGridClass(columns: 1 | 2): string {
  return columns === 2 ? "mt-5 grid gap-4 md:grid-cols-2" : "mt-5 grid gap-4";
}

/** Lớp của một ô trong lưới 2 cột: ô rộng chiếm cả dòng; lưới 1 cột ⇒ không lớp nào. */
export function runFieldSpanClass(columns: 1 | 2, input: WorkflowInput): string | undefined {
  return columns === 2 && isWideInput(input) ? "md:col-span-2" : undefined;
}

export function acceptedFileTypes(input: WorkflowInput): string | undefined {
  const raw = input.accept;
  if (typeof raw !== "string" && !Array.isArray(raw)) return undefined;
  return (Array.isArray(raw) ? raw : raw.split(","))
    .filter((value): value is string => typeof value === "string")
    .map((value) => value.trim().replace(/^\*(?=\.)/, ""))
    .filter(Boolean).join(",");
}

export function missingRequired(
  definitions: WorkflowInput[], values: Record<string, string>, uploads: Record<string, string | string[]>,
): boolean {
  return definitions.some((input) => {
    if (!input.required) return false;
    if (isFileInput(input)) {
      const files = uploads[input.name];
      return !files || (Array.isArray(files) && files.length === 0);
    }
    return !(values[input.name] ?? "").trim();
  });
}

export function runInputPayload(
  values: Record<string, string>, uploads: Record<string, string | string[]>,
): Record<string, string | string[]> {
  return { ...values, ...uploads };
}

/** Khoá khai báo của định nghĩa (`definition.inputs[]`) mà form chạy đọc — spec run-form-inputs-image-preview. */
const DERIVE_KEY = "x-agentos-derive";
const SLOT_PLACEHOLDER = /\{slot\.([A-Za-z_][A-Za-z0-9_]*)\}/;

/** R-1: ô chỉ để chuyển giao giữa các quy trình — không bao giờ hiện, không bao giờ gửi. */
export function isHandoffOnly(input: WorkflowInput): boolean {
  return input.handoff_only === true;
}

type DeriveSpec = { from_slot?: { slot?: unknown }; from_tool?: unknown; from_url?: unknown };

function deriveSpecOf(input: WorkflowInput): DeriveSpec | null {
  const raw = input[DERIVE_KEY];
  return raw && typeof raw === "object" && !Array.isArray(raw) ? (raw as DeriveSpec) : null;
}

/** Ô nguồn mà quy tắc suy dựa vào: `from_slot.slot`, không có thì `{slot.x}` đầu tiên trong `from_tool.args`. */
function deriveSourceSlot(spec: DeriveSpec): { name: string; lookup: boolean } | null {
  if (typeof spec.from_slot?.slot === "string" && spec.from_slot.slot) return { name: spec.from_slot.slot, lookup: false };
  const steps = Array.isArray(spec.from_tool) ? spec.from_tool : [];
  for (const step of steps) {
    const args = step && typeof step === "object" ? (step as { args?: unknown }).args : null;
    if (!args || typeof args !== "object") continue;
    for (const value of Object.values(args as Record<string, unknown>)) {
      const match = typeof value === "string" ? SLOT_PLACEHOLDER.exec(value) : null;
      if (match) return { name: match[1], lookup: true };
    }
  }
  return null;
}

/**
 * R-3: ô server tự suy được khi để TRỐNG — quy tắc `from_slot` hoặc `from_tool` (nguồn không phải
 * chính giá trị của ô). Quy tắc chỉ `from_url` cần chính đường dẫn người dùng dán ⇒ không tính.
 */
export function isDerivable(input: WorkflowInput): boolean {
  const spec = deriveSpecOf(input);
  return !!spec && (spec.from_slot !== undefined || (Array.isArray(spec.from_tool) && spec.from_tool.length > 0));
}

/** Gợi ý "để trống để tự lấy từ …" của ô tự suy được; ô khác ⇒ `undefined`. */
export function deriveHint(input: WorkflowInput, all: WorkflowInput[]): string | undefined {
  if (!isDerivable(input)) return undefined;
  const source = deriveSourceSlot(deriveSpecOf(input) as DeriveSpec);
  const ref = source ? all.find((other) => other.name === source.name) : undefined;
  if (!source || !ref) return t(MSG.deriveGeneric);
  const label = typeof ref.label === "string" && ref.label ? ref.label : ref.name;
  return t(source.lookup ? MSG.deriveLookup : MSG.deriveFromSlot, { source: label });
}

/**
 * MỘT chỗ quyết định form chạy hiện ô nào, ở đâu (R-1, R-2, R-3):
 * - `handoff_only` ⇒ bỏ hẳn (không hiện, không gửi);
 * - ô tự suy được ⇒ không bắt buộc ở form (server suy khi chạy, không suy được ⇒ 422 tại ô);
 * - `advanced` mà KHÔNG bắt buộc ⇒ mục "Tuỳ chọn nâng cao" (ô bắt buộc không bao giờ bị giấu).
 * Thứ tự khai báo được giữ trong từng phần.
 */
export function runFormSections(inputs: WorkflowInput[]): { main: WorkflowInput[]; advanced: WorkflowInput[] } {
  const main: WorkflowInput[] = [];
  const advanced: WorkflowInput[] = [];
  for (const declared of inputs) {
    if (isHandoffOnly(declared)) continue;
    const input = declared.required && isDerivable(declared) ? { ...declared, required: false } : declared;
    (declared.advanced === true && !declared.required ? advanced : main).push(input);
  }
  return { main, advanced };
}
