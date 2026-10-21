/**
 * "Nhân viên số" — danh sách (parity màn danh mục nhân viên của v2).
 *
 * Lọc chạy ở SERVER (`q`/`visibility`/`status` là query của `GET /workers`) để
 * không lệch với phân trang keyset: lọc ở client trên một trang đã cắt sẽ cho ra
 * kết quả thiếu mà người dùng không biết. Phân trang theo `next_cursor` ("Xem
 * thêm") đúng hợp đồng cursor của backend — không có số trang.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Network, Search, UserPlus } from "lucide-react";
import { Button, EmptyState, ErrorNote, PageHeader, Spinner, TextInput } from "@/components/ui";
import { navLabel, TEACH_PATH } from "@/lib/nav";
import { useCapabilitySet } from "@/lib/useCapability";
import { WorkerCard } from "@/components/workforce/WorkerCard";
import { WorkerCreateDialog } from "@/components/workforce/WorkerCreateDialog";
import {
  VISIBILITY_LABELS, type Worker, workforceApi, workforceErrorMessage,
} from "@/lib/workforceApi";

const SELECT_CLASS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

const STATUS_OPTIONS = [
  { value: "", label: "Mọi trạng thái" },
  { value: "active", label: "Đang làm" },
  { value: "disabled", label: "Tạm dừng" },
  { value: "deprecated", label: "Sắp ngừng" },
  { value: "archived", label: "Đã lưu trữ" },
];

const PAGE_LIMIT = 50;

export function WorkforcePage() {
  const navigate = useNavigate();
  const caps = useCapabilitySet();
  const capability = { resolved: caps.resolved, allowed: caps.can("workers.read") };
  // Tạo = `POST /workers` (`workers.write`) — ẩn nút khi server đã nói KHÔNG có quyền (TD-0593).
  const canCreate = caps.can("workers.write");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [visibility, setVisibility] = useState("");
  const [status, setStatus] = useState("");
  // Mỗi trang keyset là một phần tử; cursor = con trỏ của trang kế.
  const [cursor, setCursor] = useState<string | undefined>(undefined);
  const [loaded, setLoaded] = useState<Worker[]>([]);
  const [createOpen, setCreateOpen] = useState(false);
  const [created, setCreated] = useState<Worker | null>(null);

  const reset = () => {
    setCursor(undefined);
    setLoaded([]);
  };

  const page = useQuery({
    queryKey: ["workers", { query, visibility, status, cursor }],
    queryFn: () =>
      workforceApi.listWorkers({
        q: query || undefined,
        visibility: visibility || undefined,
        status: status || undefined,
        cursor,
        limit: PAGE_LIMIT,
      }),
  });

  // `loaded` giữ các trang TRƯỚC; trang hiện tại luôn lấy tươi từ query.
  const items = [...loaded, ...(page.data?.items ?? [])];
  const canLoadMore = !!page.data?.has_more && !!page.data?.next_cursor;

  const submitSearch = () => {
    reset();
    setQuery(search.trim());
  };

  return (
    <div className="ao-rise">
      <PageHeader
        title="Nhân viên số"
        desc="Những nhân viên số đang làm việc trong phạm vi bạn được xem: ai phụ trách quy trình nào, chạy bao nhiêu ca và có việc gì cần xử lý."
        actions={
          <>
            <Button variant="ghost" onClick={() => navigate("/workforce/org-chart")}>
              <Network className="h-4 w-4" aria-hidden="true" /> Sơ đồ tổ chức
            </Button>
            {canCreate && (
              <Button onClick={() => { setCreated(null); setCreateOpen(true); }}>
                <UserPlus className="h-4 w-4" aria-hidden="true" /> Tạo nhân viên số
              </Button>
            )}
          </>
        }
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message="Bạn chưa được cấp quyền xem nhân viên số (workers.read). Liên hệ quản trị nền tảng — danh sách bên dưới sẽ bị từ chối." />
        </div>
      )}

      {created && (
        <div
          className="mb-5 flex flex-wrap items-center gap-3 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok"
          role="status"
        >
          <span>Đã tạo nhân viên số “{created.display_name}”.</span>
          <Button
            variant="ghost"
            className="px-3 py-1"
            onClick={() => navigate(`/workforce/${encodeURIComponent(created.worker_id)}`)}
          >
            Xem hồ sơ
          </Button>
        </div>
      )}

      <div className="mb-5 flex flex-wrap items-end gap-2">
        <div className="flex items-end gap-2">
          <div className="flex flex-col gap-1.5">
            <label htmlFor="worker-search" className="text-sm font-medium text-ink">Tìm nhân viên số</label>
            <TextInput
              id="worker-search"
              className="min-w-56"
              placeholder="Tên nhân viên số…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") submitSearch();
              }}
            />
          </div>
          <Button variant="ghost" onClick={submitSearch}>
            <Search className="h-4 w-4" aria-hidden="true" /> Tìm
          </Button>
        </div>

        <div className="flex flex-col gap-1.5">
          <label htmlFor="worker-visibility" className="text-sm font-medium text-ink">Phạm vi chia sẻ</label>
          <select
            id="worker-visibility"
            className={SELECT_CLASS}
            value={visibility}
            onChange={(e) => {
              reset();
              setVisibility(e.target.value);
            }}
          >
            <option value="">Mọi phạm vi</option>
            {Object.entries(VISIBILITY_LABELS).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1.5">
          <label htmlFor="worker-status" className="text-sm font-medium text-ink">Trạng thái</label>
          <select
            id="worker-status"
            className={SELECT_CLASS}
            value={status}
            onChange={(e) => {
              reset();
              setStatus(e.target.value);
            }}
          >
            {STATUS_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </select>
        </div>
      </div>

      {page.isLoading && items.length === 0 && <Spinner label="Đang tải danh sách nhân viên số…" />}
      {page.isError && (
        <ErrorNote message={workforceErrorMessage(page.error, "Không tải được danh sách nhân viên số.")} />
      )}

      {!page.isLoading && !page.isError && items.length === 0 && (
        <EmptyState
          title="Chưa có nhân viên số nào"
          hint={
            query || visibility || status
              ? "Không có kết quả khớp bộ lọc. Thử xoá bớt điều kiện tìm."
              : `Sang tab “${navLabel(TEACH_PATH)}” để dựng đội nhân viên số đầu tiên.`
          }
        />
      )}

      {items.length > 0 && (
        <>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {items.map((worker) => <WorkerCard key={worker.worker_id} worker={worker} />)}
          </div>
          <div className="mt-6 flex items-center justify-center gap-3">
            {canLoadMore && (
              <Button
                variant="ghost"
                disabled={page.isFetching}
                onClick={() => {
                  setLoaded(items);
                  setCursor(page.data?.next_cursor ?? undefined);
                }}
              >
                {page.isFetching ? "Đang tải…" : "Xem thêm"}
              </Button>
            )}
            <span className="text-xs text-muted">Đang hiện {items.length} nhân viên số</span>
          </div>
        </>
      )}

      {/* Hộp tạo chỉ MOUNT khi mở ⇒ đóng rồi mở lại là biểu mẫu trắng, không sót
          dữ liệu lần trước. Tạo xong phải trả về trang ĐẦU: nhân viên số mới có
          thể rơi vào trang keyset khác, giữ cursor cũ sẽ không thấy nó. */}
      {createOpen && (
        <WorkerCreateDialog
          onClose={() => setCreateOpen(false)}
          onCreated={(worker) => {
            setCreateOpen(false);
            setCreated(worker);
            reset();
          }}
        />
      )}
    </div>
  );
}
