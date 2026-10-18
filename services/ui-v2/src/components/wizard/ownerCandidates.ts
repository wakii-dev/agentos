/**
 * Ứng viên làm chủ quy trình cho **biểu mẫu dự phòng** (wizard bước 4).
 *
 * Vì sao có file này: kích hoạt bắt buộc có nhân viên số phụ trách (ADR-0058, O-7
 * — `POST /v2/setup/teach/{id}/activate` đi qua đúng cửa Dạy việc và 422 nếu
 * thiếu `worker_id`), nên biểu mẫu dự phòng cũng phải chọn chủ được. `WizardFlow`
 * là chỗ sở hữu query của wizard (giống `draft`/`workflow`), nên nó nạp danh sách
 * ở đây rồi truyền xuống bước 4 — bộ chọn vẫn là component dùng chung của Dạy
 * việc (`components/teach/TeachActivatePanel::TeachOwnerPicker`).
 *
 * `queryKey` + `queryFn` + câu lỗi **giống y** bản riêng trong
 * `components/teach/useTeachSession.ts::useOwnerCandidates`, nên TanStack Query
 * dùng CHUNG một cache: mở biểu mẫu từ trang Dạy việc không gọi lại `/workers`.
 * Hợp nhất hai bản thành một hook cần sửa `useTeachSession.ts` (ngoài danh sách
 * file của lát T-12b) ⇒ ghi nợ trong handoff, không mở đường thứ hai ở đây.
 */
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { teachErrorMessage } from "@/lib/teachApi";
import { workforceApi, type Worker } from "@/lib/workforceApi";

export interface OwnerCandidates {
  candidates: Worker[];
  /** Nhóm của người đang đăng nhập — CHỈ dùng để xếp gợi ý, không để phân quyền. */
  viewerGroups: string[] | undefined;
  loading: boolean;
  error: string | null;
}

export function useOwnerCandidates(): OwnerCandidates {
  const workers = useQuery({
    queryKey: ["workers", "owner-candidates"],
    queryFn: () => workforceApi.listWorkers({ status: "active", limit: 200 }),
    staleTime: 60_000,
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
      ? teachErrorMessage(workers.error, "Không tải được danh sách nhân viên số.")
      : null,
  };
}
