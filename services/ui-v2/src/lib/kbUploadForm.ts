/**
 * Kiểm lỗi + dịch lỗi của biểu mẫu "Thêm văn bản" (spec kb-upload-form-errors R-2, R-3).
 * Tách khỏi `kbDocLabels.ts` cho ngân sách kích thước; `kbDocLabels.ts` re-export để một
 * đường nhập duy nhất cho màn.
 *
 * - `uploadFieldErrors`: kiểm CẢ form một lượt (FE báo sớm, server kiểm lại).
 * - `uploadProblem`: lỗi của `POST /kb/documents` | `/link` ⇒ `{fields, message}`; `fields`
 *   gắn vào đúng ô, `message` hiện ở `ErrorNote` (rỗng nếu mọi thứ đã gắn vào ô).
 */
import { ApiError, isPermissionDenied, noPermissionMessage } from "@/lib/http";
import { faqErrorBody, faqErrorMessage } from "@/lib/kbFaqApi";
import { linkUnreadableOf } from "@/lib/kbLifecycleApi";
import type { KbAudienceEntry } from "@/lib/kbTypes";
import { DLM } from "@/lib/kbDocLabels.messages";
import { validateDocDates } from "@/components/kb/DocLifecycleShared";
import { audienceMode } from "@/components/kb/AudienceEditor";
import { t } from "@/lib/i18n";

/** Thứ tự = thứ tự trên màn = thứ tự focus ô lỗi đầu tiên. */
export const UPLOAD_FIELD_ORDER = [
  "file", "url", "docCode", "effectiveFrom", "effectiveTo", "category", "scopes", "audience",
] as const;
export type UploadField = (typeof UPLOAD_FIELD_ORDER)[number];
export type UploadFieldErrors = Partial<Record<UploadField, string>>;

export interface UploadFormState {
  source: "file" | "link";
  hasSource: boolean;
  docCode: string;
  effectiveFrom: string;
  effectiveTo: string;
  categoryId: string;
  scopeCount: number;
  audience: KbAudienceEntry[];
}

/** Lỗi theo ô của cả biểu mẫu (R-2); `{}` khi hợp lệ. */
export function uploadFieldErrors(f: UploadFormState): UploadFieldErrors {
  const e: UploadFieldErrors = {};
  if (!f.hasSource) e[f.source === "file" ? "file" : "url"] = t(f.source === "file" ? DLM.needFile : DLM.needLink);
  if (!f.docCode.trim()) e.docCode = t(DLM.needCode);
  if (!f.effectiveFrom) e.effectiveFrom = t(DLM.needEffective);
  const dates = validateDocDates(f.effectiveFrom, f.effectiveTo);
  if (dates) e.effectiveTo = dates;
  if (!f.categoryId) e.category = t(DLM.needCategory);
  if (f.scopeCount === 0) e.scopes = t(DLM.needScope);
  const mode = audienceMode(f.audience);
  if (mode === "none") e.audience = t(DLM.needAudience);
  else if (mode === "limited" && f.audience.some((r) => !(r.value ?? "").trim())) {
    e.audience = t(DLM.blankAudience);
  }
  return e;
}

/** Khoá `fields` server đang trả (`_kb_upload.py`, `routes_kb_admin.py`, `routes_kb_doc_link.py`) → ô. */
export const SERVER_FIELD_KEYS: Record<string, UploadField> = {
  file: "file", url: "url", category_id: "category", effective_to: "effectiveTo",
};

export interface UploadProblem {
  fields: UploadFieldErrors;
  /** Câu cho `ErrorNote`; rỗng khi mọi lỗi đã gắn vào ô. */
  message: string;
}

interface ServerBody {
  message_vi?: string;
  detail?: unknown;
  fields?: Record<string, unknown>;
}

const text = (v: unknown): string => (typeof v === "string" ? v.trim() : "");

/**
 * Lỗi của lần gửi thành {fields, message} (R-3). Thứ tự: không phải `ApiError` ⇒ mạng/hết giờ;
 * thiếu quyền; liên kết QMS không đọc được; `fields` đã biết ⇒ gắn ô; `message_vi`/`detail` hiện
 * NGUYÊN VĂN ở mọi status (cả 5xx); không có chữ ⇒ câu theo status. `fallback` chỉ là lưới cuối.
 */
export function uploadProblem(err: unknown, fallback: string = t(DLM.uploadFailed)): UploadProblem {
  if (!(err instanceof ApiError)) return { fields: {}, message: t(DLM.network) };
  if (isPermissionDenied(err)) return { fields: {}, message: noPermissionMessage() };
  const unreadable = linkUnreadableOf(err);
  if (unreadable) {
    return { fields: {}, message: [unreadable.message_vi, unreadable.reason_text].filter(Boolean).join(" — ") };
  }

  const body = faqErrorBody<ServerBody>(err);
  const fields: UploadFieldErrors = {};
  const rest: string[] = [];
  for (const [k, v] of Object.entries(body?.fields ?? {})) {
    const msg = text(v);
    if (!msg) continue;
    const key = SERVER_FIELD_KEYS[k];
    if (key) fields[key] = msg;
    else rest.push(`${k}: ${msg}`);
  }

  const own = text(body?.message_vi) || text(body?.detail);
  if (own) return { fields, message: own };
  if (rest.length > 0) return { fields, message: rest.join("; ") };
  if (Object.keys(fields).length > 0) return { fields, message: "" };

  if (err.status === 413) return { fields, message: t(DLM.tooLarge) };
  let last = fallback;
  if (err.status >= 500) last = t(DLM.serverDown);
  else if (err.status === 403) last = t(DLM.forbidden);
  else if (err.status === 409) last = t(DLM.conflict);
  else if (err.status === 422) last = t(DLM.invalid, { detail: err.body || t(DLM.checkFields) });
  return { fields, message: faqErrorMessage(err, last) };
}
