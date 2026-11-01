/**
 * MỘT lookup dùng chung: id quy trình → TÊN quy trình (#1692). Màn nào có cột/ô "Quy trình" mà API
 * chỉ trả `workflow_id` (Giá trị & điểm nghẽn, Năng lực…) dùng hook này, KHÔNG tự gọi lại danh sách
 * hay in id thô. Nạp toàn bộ `GET /v2/workflows` (phân trang, có trần) vào một Map, cache chung theo
 * queryKey nên nhiều màn không gọi lặp. Lỗi tải ⇒ Map rỗng (màn hiện id nhỏ làm dự phòng, KHÔNG sập).
 */
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

export const WORKFLOW_NAMES_KEY = ["workflow-names"] as const;
const PAGE_SIZE = 100;
/** Trần số trang (×100 quy trình) — chặn vòng lặp nếu `total` của máy chủ lệch. */
const MAX_PAGES = 20;

export async function loadWorkflowNames(): Promise<Map<string, string>> {
  const names = new Map<string, string>();
  for (let page = 1; page <= MAX_PAGES; page += 1) {
    const res = await api.listWorkflows({ page, page_size: PAGE_SIZE });
    for (const w of res.items) if (w.id && w.name) names.set(w.id, w.name);
    if (res.items.length === 0 || names.size >= res.total) break;
  }
  return names;
}

export function useWorkflowNames(): {
  /** Tên quy trình theo id; `undefined` khi chưa tra được (đang tải, lỗi, hoặc id không còn). */
  nameOf: (id: string) => string | undefined;
  loading: boolean;
} {
  const q = useQuery({
    queryKey: WORKFLOW_NAMES_KEY,
    queryFn: loadWorkflowNames,
    staleTime: 5 * 60_000,
    retry: false,
  });
  const names = q.data;
  return { nameOf: (id) => names?.get(id), loading: q.isLoading };
}
