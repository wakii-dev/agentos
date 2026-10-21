/**
 * Kiểm tra permission theo `capabilities` do SERVER tính (`GET /auth/me`).
 *
 * Vì sao không so khớp role ở FE: role nào thoả một permission được resolve từ
 * RBAC matrix (DB override → code default) tại request-time, nên một danh sách
 * role hardcode ở FE sẽ lệch ngay khi admin remap. `capabilities` là kết quả đã
 * tính của chính mô hình đó.
 *
 * Fail-OPEN có chủ ý: khi `/auth/me` lỗi hoặc trả `capabilities` rỗng (route
 * ghi rõ là fail-safe degrade về `[]`), ta vẫn HIỆN surface và để backend trả
 * 403 — ẩn tab vì một sự cố tạm của evaluator sẽ khiến admin tưởng mất quyền.
 * Quyết định truy cập THỰC SỰ vẫn ở backend (`require_permission`), không ở đây.
 */
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

export interface CapabilityState {
  /** Có thể hiện surface hay không (fail-open khi chưa biết). */
  allowed: boolean;
  /** Đã có câu trả lời chắc chắn từ server chưa (dùng cho thông báo). */
  resolved: boolean;
  loading: boolean;
}

export interface CapabilitySet {
  /** `can(permission)` — fail-open (true) khi `capabilities` chưa biết/rỗng. */
  can: (permission: string) => boolean;
  /** Đã có `capabilities` chắc chắn từ server chưa. */
  resolved: boolean;
  loading: boolean;
  /** `username` từ CÙNG `/auth/me` (so với `owner_sub`/`manager_sub`); `null` khi chưa biết. */
  username?: string | null;
}

/**
 * Toàn bộ `capabilities` do server tính, dưới dạng `can(permission)` — dùng khi một
 * nơi phải kiểm NHIỀU permission (vd lọc nav theo từng mục) mà không gọi hook trong
 * vòng lặp. Cùng query `["auth","me"]` nên không fetch trùng.
 */
export function useCapabilitySet(): CapabilitySet {
  const q = useQuery({
    queryKey: ["auth", "me"],
    queryFn: () => api.me(),
    staleTime: 5 * 60 * 1000,
    retry: false,
    enabled: api.isAuthed(),
  });
  const caps = q.data?.capabilities;
  const known = Array.isArray(caps) && caps.length > 0;
  return {
    can: (permission: string) => (known ? caps!.includes(permission) : true),
    resolved: known,
    loading: q.isLoading,
    username: q.data?.username || null,
  };
}

export function useCapability(permission: string): CapabilityState {
  const { can, resolved, loading } = useCapabilitySet();
  return { allowed: can(permission), resolved, loading };
}
