/**
 * Ứng viên làm chủ quy trình — **một hook duy nhất** cho cả hai bề mặt kích hoạt
 * (trang Dạy việc qua `useTeachSession` và bước 4 của biểu mẫu dự phòng).
 *
 * Vì sao có file này: kích hoạt bắt buộc có nhân viên số phụ trách (ADR-0058, O-7
 * — `POST /v2/setup/teach/{id}/activate` đi qua đúng cửa Dạy việc và 422 nếu
 * thiếu `worker_id`). Bộ chọn là component dùng chung của Dạy việc
 * (`components/teach/TeachActivatePanel::TeachOwnerPicker`).
 *
 * Danh sách KHÔNG được cắt im lặng (TD-0533): `GET /workers` là trang keyset tối đa
 * `OWNER_PAGE_LIMIT` dòng. Khi server báo `has_more`, hook trả `truncated: true` để bộ
 * chọn nói rõ "chưa hiện hết" và mở ô tìm — chữ tìm đi lên server qua `q`
 * (`routes_workers.py::list_workers`), không lọc tại chỗ trên một trang đã thiếu.
 */
import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { teachErrorMessage } from "@/lib/teachApi";
import { workforceApi, type Worker } from "@/lib/workforceApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  loadError: { id: "teach.owner-candidates.load-error", defaultMessage: "Không tải được danh sách nhân viên số.", description: "Lỗi tải danh sách nhân viên số phụ trách" },
});

/** Trần `limit` của `GET /workers` (backend `le=200`). */
export const OWNER_PAGE_LIMIT = 200;

/** Chờ người dùng ngừng gõ rồi mới hỏi server (không gọi API mỗi phím). */
const SEARCH_DEBOUNCE_MS = 300;

export interface OwnerCandidates {
  candidates: Worker[];
  /** Nhóm của người đang đăng nhập — CHỈ dùng để xếp gợi ý, không để phân quyền. */
  viewerGroups: string[] | undefined;
  loading: boolean;
  error: string | null;
  /** Server còn nhân viên số ngoài trang đã tải (`has_more`) ⇒ danh sách CHƯA đủ. */
  truncated: boolean;
  /** Chữ tìm theo tên — trạng thái tạm của bộ chọn, không phải dữ liệu bền của phiên. */
  query: string;
  setQuery: (query: string) => void;
}

export function useOwnerCandidates(): OwnerCandidates {
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(query.trim()), SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [query]);

  const workers = useQuery({
    queryKey: ["workers", "owner-candidates", search],
    queryFn: () => workforceApi.listWorkers({
      status: "active",
      limit: OWNER_PAGE_LIMIT,
      ...(search === "" ? {} : { q: search }),
    }),
    staleTime: 60_000,
    // Gõ thêm chữ không làm danh sách nháy trống trong lúc chờ trang mới.
    placeholderData: keepPreviousData,
  });
  const me = useQuery({
    queryKey: ["auth", "me"],
    queryFn: () => api.me(),
    staleTime: 5 * 60_000,
  });
  return {
    candidates: workers.data?.items ?? [],
    viewerGroups: me.data?.groups,
    loading: workers.isLoading,
    error: workers.isError
      ? teachErrorMessage(workers.error, t(MSG.loadError))
      : null,
    truncated: workers.data?.has_more === true,
    query,
    setQuery,
  };
}
