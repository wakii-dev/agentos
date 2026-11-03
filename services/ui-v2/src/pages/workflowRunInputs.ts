import type { WorkflowInput, WorkflowRunForm } from "@/lib/types";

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
