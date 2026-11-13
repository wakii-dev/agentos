/**
 * Typed API + nhãn tiếng Việt cho màn "An toàn nội dung" (spec llm-guardrails T-9).
 *
 * Cùng quy ước với `lib/kbApi.ts`: route guard đăng ký THẲNG trên API app, KHÔNG có
 * prefix `/api` (ingress strip — rules.md §5.6), nên FE gọi `<BASE=/api>` + `/guard/...`.
 * Mọi page/component gọi qua đây (rules.md §3.7: cấm raw fetch ngoài lib).
 */
import { ApiError, call, isPermissionDenied, noPermissionMessage, qs } from "@/lib/http";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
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

const MSG = defineMessages({
  retry: { id: "admin.guard.error.retry", defaultMessage: "Không thực hiện được — vui lòng thử lại.", description: "Lỗi chung khi thao tác An toàn nội dung thất bại" },
  forbidden: { id: "admin.guard.error.forbidden", defaultMessage: "Bạn chưa được cấp quyền quản trị an toàn nội dung (guard.admin).", description: "403 thiếu quyền guard.admin (giữ mã quyền trong ngoặc)" },
  conflict: { id: "admin.guard.error.conflict", defaultMessage: "Chính sách đã được người khác cập nhật — tải lại rồi sửa lại.", description: "409 xung đột phiên bản chính sách" },
  catPolitics: { id: "admin.guard.category.politics", defaultMessage: "Chính trị / chủ quyền", description: "Nhóm nội dung: chính trị" },
  catReligion: { id: "admin.guard.category.religion", defaultMessage: "Tôn giáo", description: "Nhóm nội dung: tôn giáo" },
  catSexual: { id: "admin.guard.category.sexual", defaultMessage: "Tình dục / 18+", description: "Nhóm nội dung: tình dục" },
  catViolence: { id: "admin.guard.category.violence", defaultMessage: "Bạo lực / vũ khí", description: "Nhóm nội dung: bạo lực" },
  catIllegal: { id: "admin.guard.category.illegal", defaultMessage: "Phạm pháp", description: "Nhóm nội dung: phạm pháp" },
  catHate: { id: "admin.guard.category.hate", defaultMessage: "Thù ghét / miệt thị", description: "Nhóm nội dung: thù ghét" },
  catSelfHarm: { id: "admin.guard.category.self-harm", defaultMessage: "Tự hại", description: "Nhóm nội dung: tự hại" },
  catJailbreak: { id: "admin.guard.category.jailbreak", defaultMessage: "Vượt rào (jailbreak)", description: "Nhóm nội dung: vượt rào" },
  catNone: { id: "admin.guard.category.none", defaultMessage: "Không thuộc nhóm nào", description: "Không thuộc nhóm nội dung nào" },
  actBlock: { id: "admin.guard.action.block", defaultMessage: "Chặn", description: "Hành động guard: chặn" },
  actAllow: { id: "admin.guard.action.allow", defaultMessage: "Cho phép", description: "Hành động guard: cho phép" },
  actEscalate: { id: "admin.guard.action.escalate", defaultMessage: "Chuyển hỗ trợ", description: "Hành động guard: chuyển đầu mối hỗ trợ" },
  dirInput: { id: "admin.guard.direction.input", defaultMessage: "Đầu vào", description: "Hướng kiểm: câu người dùng" },
  dirOutput: { id: "admin.guard.direction.output", defaultMessage: "Đầu ra", description: "Hướng kiểm: câu trả lời" },
});

/** Thông điệp chung cho lỗi không phải field (403 thiếu quyền, 409 xung đột…). */
export function guardErrorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return t(MSG.retry);
  if (isPermissionDenied(error)) return noPermissionMessage();
  if (error.status === 403) return t(MSG.forbidden);
  if (error.status === 409) {
    try {
      const body = JSON.parse(error.body) as { detail?: { detail?: string } };
      if (body.detail?.detail) return body.detail.detail;
    } catch {
      // dùng thông điệp mặc định bên dưới
    }
    return t(MSG.conflict);
  }
  return t(MSG.retry);
}

/** Nhãn nhóm nội dung (nguồn DUY NHẤT — stats + nhật ký + editor cùng đọc). Dịch lúc render. */
export const CATEGORY_LABELS: Record<string, MessageDescriptor> = {
  politics: MSG.catPolitics,
  religion: MSG.catReligion,
  sexual: MSG.catSexual,
  violence: MSG.catViolence,
  illegal: MSG.catIllegal,
  hate: MSG.catHate,
  self_harm: MSG.catSelfHarm,
  jailbreak: MSG.catJailbreak,
  none: MSG.catNone,
};

export const ACTION_LABELS: Record<GuardAction, MessageDescriptor> = {
  block: MSG.actBlock,
  allow: MSG.actAllow,
  escalate: MSG.actEscalate,
};

export const DIRECTION_LABELS: Record<GuardDirection, MessageDescriptor> = {
  input: MSG.dirInput,
  output: MSG.dirOutput,
};

export function categoryLabel(key: string): string {
  const msg = CATEGORY_LABELS[key];
  return msg ? t(msg) : key;
}

/** Nhãn hành động; giá trị lạ từ backend ⇒ hiện nguyên giá trị. */
export function actionLabel(key: string): string {
  const msg = (ACTION_LABELS as Record<string, MessageDescriptor | undefined>)[key];
  return msg ? t(msg) : key;
}

/** Nhãn hướng kiểm; giá trị lạ ⇒ hiện nguyên giá trị. */
export function directionLabel(key: string): string {
  const msg = (DIRECTION_LABELS as Record<string, MessageDescriptor | undefined>)[key];
  return msg ? t(msg) : key;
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
