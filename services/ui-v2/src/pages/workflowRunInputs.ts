import type { WorkflowInput } from "@/lib/types";

export function isFileInput(input: WorkflowInput): boolean {
  const type = (input.type ?? "").toLowerCase();
  return type === "file" || type === "file[]" || input.source === "upload";
}

export function isMultiFileInput(input: WorkflowInput): boolean {
  return (input.type ?? "").toLowerCase().endsWith("[]");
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
