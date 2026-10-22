/**
 * Typed API + nhãn tiếng Việt cho màn "An toàn nội dung" (spec llm-guardrails T-9).
 *
 * Cùng quy ước với `lib/kbApi.ts`: route guard đăng ký THẲNG trên API app, KHÔNG có
 * prefix `/api` (ingress strip — rules.md §5.6), nên FE gọi `<BASE=/api>` + `/guard/...`.
 * Mọi page/component gọi qua đây (rules.md §3.7: cấm raw fetch ngoài lib).
 */
import { ApiError, call, isPermissionDenied, NO_PERMISSION_MESSAGE, qs } from "@/lib/http";
import type {
  GuardAction, GuardDirection, GuardEventFilters, GuardEventsResponse, GuardPolicy,
  GuardPolicyPatch, GuardStats,
} from "@/lib/guardTypes";

/** Lỗi validate theo TỪNG trường: `{ "categories.politics.action": "…" }`. */
export interface GuardFieldErrors {
  [field: string]: string;
}

/**
 * Bóc `422 VALIDATION_ERROR` thành map field → thông điệp. Backend là CỔNG DUY NHẤT
 * validate (route `_validate_policy`); FE chỉ hiện lại. `null` nếu không phải lỗi field.
 */
export function parseGuardFieldErrors(error: unknown): GuardFieldErrors | null {
  if (!(error instanceof ApiError) || error.status !== 422) return null;
  try {
    const body = JSON.parse(error.body) as { detail?: { fields?: GuardFieldErrors } };
    const fields = body.detail?.fields;
    if (fields && Object.keys(fields).length > 0) return fields;
  } catch {
    return null;
  }
  return null;
}

/** Thông điệp chung cho lỗi không phải field (403 thiếu quyền, 409 xung đột…). */
export function guardErrorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return "Không thực hiện được — vui lòng thử lại.";
  if (isPermissionDenied(error)) return NO_PERMISSION_MESSAGE;
  if (error.status === 403) return "Bạn chưa được cấp quyền quản trị an toàn nội dung (guard.admin).";
  if (error.status === 409) {
    try {
      const body = JSON.parse(error.body) as { detail?: { detail?: string } };
      if (body.detail?.detail) return body.detail.detail;
    } catch {
      // dùng thông điệp mặc định bên dưới
    }
    return "Chính sách đã được người khác cập nhật — tải lại rồi sửa lại.";
  }
  return "Không thực hiện được — vui lòng thử lại.";
}

/** Nhãn nhóm nội dung (nguồn DUY NHẤT — stats + nhật ký + editor cùng đọc). */
export const CATEGORY_LABELS: Record<string, string> = {
  politics: "Chính trị / chủ quyền",
  religion: "Tôn giáo",
  sexual: "Tình dục / 18+",
  violence: "Bạo lực / vũ khí",
  illegal: "Phạm pháp",
  hate: "Thù ghét / miệt thị",
  self_harm: "Tự hại",
  jailbreak: "Vượt rào (jailbreak)",
  none: "Không thuộc nhóm nào",
};

export const ACTION_LABELS: Record<GuardAction, string> = {
  block: "Chặn",
  allow: "Cho phép",
  escalate: "Chuyển hỗ trợ",
};

export const DIRECTION_LABELS: Record<GuardDirection, string> = {
  input: "Đầu vào",
  output: "Đầu ra",
};

export function categoryLabel(key: string): string {
  return CATEGORY_LABELS[key] ?? key;
}

export const guardApi = {
  getPolicy(surface = "*"): Promise<GuardPolicy> {
    return call(`/guard/policy${qs({ surface })}`);
  },

  patchPolicy(body: GuardPolicyPatch): Promise<GuardPolicy> {
    return call(`/guard/policy`, { method: "PATCH", body });
  },

  listEvents(filters: GuardEventFilters = {}): Promise<GuardEventsResponse> {
    return call(`/guard/events${qs({ ...filters })}`);
  },

  getStats(days = 7): Promise<GuardStats> {
    return call(`/guard/stats${qs({ days })}`);
  },
};
