/**
 * MỘT lookup dùng chung: id quy trình → TÊN quy trình (#1692). Màn nào có cột/ô "Quy trình" mà API
 * chỉ trả `workflow_id` (Giá trị & điểm nghẽn, Năng lực…) dùng hook này, KHÔNG tự gọi lại danh sách
 * hay in id thô. Nạp toàn bộ `GET /v2/workflows` (phân trang, có trần) vào một Map, cache chung theo
 * queryKey nên nhiều màn không gọi lặp. Lỗi tải ⇒ Map rỗng (màn hiện id nhỏ làm dự phòng, KHÔNG sập).
 */
import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { workflowDisplayName } from "@/lib/workflowName";

export const WORKFLOW_NAMES_KEY = ["workflow-names"] as const;
const PAGE_SIZE = 100;
/** Trần số trang (×100 quy trình) — chặn vòng lặp nếu `total` của máy chủ lệch. */
const MAX_PAGES = 20;

export async function loadWorkflowNames(): Promise<Map<string, string>> {
  const names = new Map<string, string>();
  for (let page = 1; page <= MAX_PAGES; page += 1) {
    const res = await api.listWorkflows({ page, page_size: PAGE_SIZE });
    for (const w of res.items) if (w.id) names.set(w.id, (w.name ?? "").trim());
    if (res.items.length === 0 || names.size >= res.total) break;
  }
  return names;
}

export function useWorkflowNames(): {
  /** Tên quy trình theo id; `undefined` khi chưa tra được (đang tải, lỗi, hoặc id không còn); `""` khi quy trình KHÔNG có tên. */
  nameOf: (id: string) => string | undefined;
  loading: boolean;
  /** Toàn bộ quy trình đã nạp (id + tên; tên có thể rỗng) — nguồn cho ô lọc theo quy trình. */
  items: ReadonlyArray<{ workflow_id: string; workflow_name: string }>;
} {
  const q = useQuery({
    queryKey: WORKFLOW_NAMES_KEY,
    queryFn: loadWorkflowNames,
    staleTime: 5 * 60_000,
    retry: false,
  });
  const names = q.data;
  const items = useMemo(
    () => [...(names ?? new Map<string, string>())].map(([workflow_id, workflow_name]) => ({ workflow_id, workflow_name })),
    [names],
  );
  return { nameOf: (id) => names?.get(id), loading: q.isLoading, items };
}

export interface WorkflowOption {
  id: string;
  label: string;
}

/**
 * Lựa chọn cho ô "Lọc theo quy trình": `value` là id, chữ hiện là TÊN (tên có sẵn trên chính bản ghi → tra
 * `nameOf` → tên dự phòng của `workflowDisplayName`, không bao giờ để trống). Hai id khác nhau mà cùng tên (cùng quy trình ở hai chuỗi
 * fptshop/long_chau) được thêm id nhỏ phía sau để phân biệt được. Sắp theo tên của ngôn ngữ đang dùng.
 */
export function workflowOptions(
  items: ReadonlyArray<{ workflow_id: string | null; workflow_name?: string | null }>,
  nameOf: (id: string) => string | undefined,
  locale: string,
): WorkflowOption[] {
  const names = new Map<string, string>();
  for (const it of items) {
    if (!it.workflow_id) continue;
    const known = it.workflow_name?.trim() || nameOf(it.workflow_id);
    if (known || !names.has(it.workflow_id)) names.set(it.workflow_id, workflowDisplayName(known, it.workflow_id).text);
  }
  const count = new Map<string, number>();
  for (const label of names.values()) count.set(label, (count.get(label) ?? 0) + 1);
  return [...names]
    .map(([id, label]) => ({ id, label: (count.get(label) ?? 0) > 1 ? `${label} · ${id}` : label }))
    .sort((a, b) => a.label.localeCompare(b.label, locale));
}
