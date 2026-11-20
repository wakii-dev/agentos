/**
 * Query DÙNG CHUNG của `GET /feedback/settings` (nút nổi + form trả lời trên /feedback): cùng khoá ⇒ một
 * request. Không retry: 404 `FEEDBACK_DISABLED` / 403 / lỗi mạng ở lần tải ĐẦU ⇒ widget không hiện (spec R-14).
 */
import { useQuery } from "@tanstack/react-query";
import { feedbackApi } from "@/lib/feedbackApi";
import { ApiError } from "@/lib/http";

export const FEEDBACK_KEYS = {
  all: ["feedback"] as const,
  settings: ["feedback", "settings"] as const,
  mine: ["feedback", "mine"] as const,
  /** Tab "Của mảng" (1c); bộ lọc nằm trong khoá để đổi lọc ⇒ tải lại từ trang đầu. */
  domain: (filters: { status?: string; category?: string }) => ["feedback", "domain", filters] as const,
  /** Tab "Tất cả" của team AI (R-25) — hàng đợi triage, cùng bộ lọc. */
  triage: (filters: { status?: string; category?: string }) => ["feedback", "triage", filters] as const,
  detail: (feedbackId: string) => ["feedback", "detail", feedbackId] as const,
};

export function useFeedbackSettings() {
  return useQuery({
    queryKey: FEEDBACK_KEYS.settings,
    queryFn: () => feedbackApi.settings(),
    staleTime: 5 * 60 * 1000,
    retry: false,
  });
}

/**
 * Lỗi settings có phải câu trả lời DỨT KHOÁT "tính năng tắt / không được dùng" không: chỉ `ApiError` 404
 * (`FEEDBACK_DISABLED`, kill switch) hoặc 403. 5xx, lỗi mạng, 401 (phiên hết hạn — xử lý ở lớp auth) là
 * nhất thời: refetch hỏng kiểu đó KHÔNG được tắt widget đang chạy (review pass 2, issue 3).
 */
export function isFeedbackOff(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 403);
}

/**
 * Widget bật khi: đã có settings (từ một lần 200) VÀ lỗi gần nhất (nếu có) không phải 404/403 dứt khoát.
 * React Query giữ `data` cũ khi refetch lỗi và xoá `error` khi refetch thành công, nên quy tắc này chịu
 * được blip 5xx/mạng mà vẫn tắt ngay khi kill switch về 404.
 */
export function isFeedbackEnabled(settings: { data?: unknown; error: unknown }): boolean {
  return settings.data !== undefined && !isFeedbackOff(settings.error);
}
