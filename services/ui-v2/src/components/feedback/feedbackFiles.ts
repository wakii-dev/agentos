/**
 * Kiểm tệp đính kèm phía client (spec platform-feedback R-5): ≤ `max_files` tệp, tổng ≤ `max_total_bytes`,
 * loại thuộc `allowed_types` của `GET /feedback/settings` (MIME hoặc đuôi như ".log"). Server vẫn kiểm
 * lại (đuôi + content-type + magic bytes) — đây chỉ để chặn trước khi gửi và báo lý do rõ.
 */
import { fmtBytes } from "@/lib/format";
import { t } from "@/lib/i18n";
import type { FeedbackLimits } from "@/lib/feedbackTypes";
import { FEEDBACK_MSG } from "@/components/feedback/feedbackMessages";

export type FileProblem =
  | { kind: "too_many"; max: number }
  | { kind: "too_large"; max: number }
  | { kind: "type"; name: string };

function extension(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot).toLowerCase() : "";
}

/** Tệp có thuộc danh sách cho phép không: MIME gốc (bỏ `;codecs=…`) hoặc đuôi có trong danh sách. */
export function isAllowedFile(file: File, allowed: readonly string[]): boolean {
  const mime = (file.type || "").split(";")[0]!.trim().toLowerCase();
  if (mime && allowed.includes(mime)) return true;
  const ext = extension(file.name);
  return ext !== "" && allowed.includes(ext);
}

/** Vấn đề đầu tiên của cả bộ tệp (đã gộp tệp mới), hoặc `null` nếu gửi được. */
export function checkFiles(files: readonly File[], limits: FeedbackLimits): FileProblem | null {
  if (files.length > limits.max_files) return { kind: "too_many", max: limits.max_files };
  const bad = files.find((f) => !isAllowedFile(f, limits.allowed_types));
  if (bad) return { kind: "type", name: bad.name };
  const total = files.reduce((sum, f) => sum + f.size, 0);
  if (total > limits.max_total_bytes) return { kind: "too_large", max: limits.max_total_bytes };
  return null;
}

/** Câu cho người dùng của một `FileProblem`. */
export function fileProblemMessage(problem: FileProblem): string {
  if (problem.kind === "too_many") return t(FEEDBACK_MSG.tooManyFiles, { max: problem.max });
  if (problem.kind === "too_large") return t(FEEDBACK_MSG.tooLarge, { size: fmtBytes(problem.max) });
  return t(FEEDBACK_MSG.badType, { name: problem.name });
}

/** Giá trị `accept` của `<input type="file">` từ danh sách cho phép. */
export function fileAccept(allowed: readonly string[]): string {
  return allowed.join(",");
}

/** Tổng dung lượng các tệp. */
export function totalBytes(files: readonly File[]): number {
  return files.reduce((sum, f) => sum + f.size, 0);
}
