/**
 * Nhập FAQ hàng loạt từ tệp Excel/CSV cho MỘT văn bản (spec kb-faq-excel-import R-1, R-9).
 *
 * Hợp đồng cố định (handoff `kb-faq-excel-import`): `POST /kb/faq/import` multipart
 * (`file`, `document_id`, `dry_run`) và `GET /kb/faq/import-template`. Lỗi dùng phong bì FAQ
 * (`detail.error` / `detail.message_vi`) — đọc bằng `faqErrorBody` / `faqErrorMessage` của
 * `kbFaqApi.ts`. Route KB không có prefix `/api` ở backend (rules.md §5.6); mọi component gọi
 * qua đây (rules.md §3.7).
 */
import { call } from "@/lib/http";
import type { ExportFile } from "@/lib/fileDownload";
import { faqErrorBody } from "@/lib/kbFaqApi";

export type KbFaqImportAction = "new" | "skip" | "error";

/** Mã lý do của một dòng (từ vựng đóng của backend). */
export type KbFaqImportReason =
  | "missing_question" | "missing_answer" | "too_long" | "too_many_paraphrases"
  | "section_not_found" | "grounding_blocked" | "duplicate_existing" | "duplicate_in_file";

export interface KbFaqImportRow {
  line: number;
  /** Câu hỏi đã cắt ≤ 120 ký tự. */
  question: string;
  action: KbFaqImportAction;
  reason: KbFaqImportReason | null;
  detail: string | null;
  /** Xem trước luôn `[]`; `near_duplicate` chỉ có trên kết quả ghi. */
  warnings: string[];
  section_path: string | null;
  faq_id: number | null;
}

export interface KbFaqImportSummary {
  total: number;
  new: number;
  skip: number;
  error: number;
  warning: number;
}

export interface KbFaqImportResult {
  document_id: number;
  filename: string;
  dry_run: boolean;
  summary: KbFaqImportSummary;
  rows: KbFaqImportRow[];
  applied: { created: number; faq_ids: number[] } | null;
}

/** Tên tệp mẫu server trả (`Content-Disposition` không ra tới `call()`). */
export const FAQ_IMPORT_TEMPLATE_FILENAME = "faq-import-template.xlsx";

/** Thân lỗi cấp tệp / dòng của import (422) — các trường ngoài `error`/`message_vi` là tuỳ mã. */
export interface KbFaqImportErrorBody {
  error?: string;
  message_vi?: string;
  detail?: string;
  line?: number;
  reason?: string;
}

/** Đọc thân lỗi import từ lỗi API; body không phải JSON ⇒ null. */
export function faqImportErrorOf(err: unknown): KbFaqImportErrorBody | null {
  return faqErrorBody<KbFaqImportErrorBody>(err);
}

export const kbFaqImportApi = {
  /**
   * `dryRun=true` = xem trước thuần đọc; `dryRun=false` ghi MỘT transaction, mọi FAQ vào
   * Chờ duyệt. Dòng bị từ chối khi ghi ⇒ 422 `FAQ_IMPORT_ROW_REFUSED`, huỷ cả tệp.
   */
  importFaq(
    { documentId, file, dryRun }: { documentId: number; file: File; dryRun: boolean },
  ): Promise<KbFaqImportResult> {
    const form = new FormData();
    form.append("file", file);
    form.append("document_id", String(documentId));
    form.append("dry_run", dryRun ? "true" : "false");
    return call<KbFaqImportResult>(`/kb/faq/import`, { method: "POST", body: form });
  },

  /** Tệp mẫu `.xlsx` (nhị phân: `call()` trả `Blob` khi không phải JSON). */
  async downloadImportTemplate(): Promise<ExportFile> {
    const blob = await call<Blob>(`/kb/faq/import-template`);
    return { blob, filename: FAQ_IMPORT_TEMPLATE_FILENAME };
  },
};
