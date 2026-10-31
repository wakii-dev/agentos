/**
 * Bộ định dạng lỗi có cấu trúc DÙNG CHUNG của portal (`formatApiError`, TD-0414) — chữ
 * tiếng Việt cho một lỗi HTTP, ưu tiên chữ backend soạn (`detail`, `errors[]`).
 * Lỗi không phải `ApiError` (mạng, JS) ⇒ câu `fallback` của chỗ gọi, KHÔNG bao giờ
 * render thông điệp/chuỗi hoá của lỗi thô ra màn (inventory
 * `scripts/error_contract_inventory.py` đếm các chỗ đó là raw render risk).
 * `teachErrorMessage` là tên cũ của chính hàm này (giữ cho các chỗ gọi hiện có).
 */
import { ApiError, isPermissionDenied, noPermissionMessage } from "@/lib/http";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  fallback: { id: "teach.teach-errors.fallback", defaultMessage: "Không thực hiện được — vui lòng thử lại.", description: "Lỗi chung khi không có câu riêng" },
  forbidden: { id: "teach.teach-errors.forbidden", defaultMessage: "Bạn chưa được cấp quyền cho thao tác này — liên hệ quản trị nền tảng.", description: "Lỗi 403 không phải cổng quyền chung" },
  rateLimited: { id: "teach.teach-errors.rate-limited", defaultMessage: "Bạn vừa gửi quá nhiều yêu cầu — chờ một chút rồi thử lại.", description: "Lỗi 429 giới hạn tần suất" },
  notFound: { id: "teach.teach-errors.not-found", defaultMessage: "Không tìm thấy dữ liệu — có thể đã bị đổi hoặc bạn không có quyền xem.", description: "Lỗi 404" },
});

/** Một mục lỗi validate của FastAPI (`RequestValidationError.errors()`). */
interface ValidationIssue {
  loc?: unknown[];
  msg?: unknown;
}

/** `loc[-1]: msg` cho mỗi mục hợp lệ; bỏ mục rỗng/trùng. */
function validationLines(issues: ValidationIssue[]): string[] {
  return issues
    .map((issue) => {
      const msg = typeof issue?.msg === "string" ? issue.msg.trim() : "";
      if (!msg) return "";
      const loc = Array.isArray(issue.loc) && issue.loc.length > 0 ? issue.loc[issue.loc.length - 1] : "";
      return loc === "" || loc === null || loc === undefined ? msg : `${String(loc)}: ${msg}`;
    })
    .filter((line, index, all) => line !== "" && all.indexOf(line) === index);
}

/**
 * Một 429 có tên + câu tiếng Việt do backend soạn (vd `LESSON_TOKEN_BUDGET_EXCEEDED`: bài dạy
 * hết hạn mức token — nói rõ chuyện gì xảy ra và cách dạy tiếp) ⇒ chính câu đó; 429 khác
 * (giới hạn tần suất chung, chữ kỹ thuật tiếng Anh) ⇒ `null` = câu chung.
 */
function quotaMessage(error: ApiError): string | null {
  try {
    const body = JSON.parse(error.body) as { detail?: { message_vi?: unknown } };
    const text = body.detail?.message_vi;
    return typeof text === "string" && text.trim() ? text.trim() : null;
  } catch {
    return null;
  }
}

/**
 * Chữ tiếng Việt cho một lỗi HTTP. Ưu tiên `detail.detail` do backend soạn (một
 * nguồn chữ — FE không viết lại luật nghiệp vụ).
 */
export function formatApiError(error: unknown, fallback = t(MSG.fallback)): string {
  if (!(error instanceof ApiError)) return fallback;
  // Cổng quyền (problem `PERMISSION_DENIED` + `permission`) ⇒ MỘT câu chung (R-5/D-6);
  // 403 khác (CSRF, refusal nghiệp vụ, legacy) giữ câu riêng bên dưới.
  if (isPermissionDenied(error)) return noPermissionMessage();
  if (error.status === 403) return t(MSG.forbidden);
  if (error.status === 429) return quotaMessage(error) ?? t(MSG.rateLimited);
  try {
    const body = JSON.parse(error.body) as {
      detail?: { detail?: string } | string | ValidationIssue[];
      errors?: { detail?: string }[];
    };
    // RFC 9457 `errors[]` (`error_handlers.build_problem_dict`) mang LÝ DO CỤ THỂ (vd
    // "Có một bước AI mới dựng khung…"); chỉ hiện `detail` chung chung thì người dùng
    // không biết sửa gì (degrade-to-resolvable, rules §0). Nối chúng vào, bỏ trùng.
    const reasons = (Array.isArray(body.errors) ? body.errors : [])
      .map((issue) => (typeof issue?.detail === "string" ? issue.detail.trim() : ""))
      .filter((text, index, all) => text !== "" && all.indexOf(text) === index);
    const withReasons = (head: string): string =>
      reasons.length > 0 ? `${head} ${reasons.join(" ")}` : head;
    if (typeof body.detail === "string" && body.detail) return withReasons(body.detail);
    // FastAPI 422 (`error_handlers.request_validation_handler`) trả `detail` là MẢNG
    // `{loc, msg, type}` — liệt kê từng trường sai thay vì rơi về câu chung chung.
    if (Array.isArray(body.detail)) {
      const lines = validationLines(body.detail);
      if (lines.length > 0) return lines.join("; ");
    } else if (body.detail && typeof body.detail === "object" && body.detail.detail) {
      return withReasons(body.detail.detail);
    }
    if (reasons.length > 0) return reasons.join(" ");
  } catch {
    // không phải body canonical — dùng mặc định bên dưới
  }
  if (error.status === 404) return t(MSG.notFound);
  return fallback;
}

/** Tên cũ của `formatApiError` — cùng một hàm, không phải bộ định dạng thứ hai. */
export const teachErrorMessage = formatApiError;
