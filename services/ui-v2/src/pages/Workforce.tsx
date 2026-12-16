/**
 * "Nhân viên số" — danh sách (parity màn danh mục nhân viên của v2).
 *
 * Lọc chạy ở SERVER (`q`/`visibility`/`status` là query của `GET /workers`) để
 * không lệch với phân trang keyset: lọc ở client trên một trang đã cắt sẽ cho ra
 * kết quả thiếu mà người dùng không biết. Phân trang theo `next_cursor` ("Xem
 * thêm") đúng hợp đồng cursor của backend — không có số trang.
 */
import { PageFrame } from "@/components/PageFrame";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Network, Search, UserPlus } from "lucide-react";
import { Button, EmptyState, ErrorNote, PageHeader, Spinner, TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";
import { navLabel, TEACH_PATH } from "@/lib/nav";
import { useCapabilitySet } from "@/lib/useCapability";
import { WorkerCard } from "@/components/workforce/WorkerCard";
import { WorkerCreateDialog } from "@/components/workforce/WorkerCreateDialog";
import {
  VISIBILITY_LABELS, type Worker, workforceApi, workforceErrorMessage,
} from "@/lib/workforceApi";
import { WORKFORCE_API_MSG as API_MSG } from "@/lib/workforceApi.messages";

const MSG = defineMessages({
  allStatuses: { id: "work.workforce.list.all-statuses", defaultMessage: "Mọi trạng thái", description: "Lựa chọn lọc: mọi trạng thái" },
  title: { id: "work.workforce.list.title", defaultMessage: "Nhân viên số", description: "Tiêu đề trang danh sách nhân viên số" },
  desc: { id: "work.workforce.list.desc", defaultMessage: "Những nhân viên số đang làm việc trong phạm vi bạn được xem: ai phụ trách quy trình nào, chạy bao nhiêu ca và có việc gì cần xử lý.", description: "Mô tả trang danh sách nhân viên số" },
  orgChart: { id: "work.workforce.list.org-chart", defaultMessage: "Sơ đồ tổ chức", description: "Nút sang sơ đồ tổ chức" },
  create: { id: "work.workforce.list.create", defaultMessage: "Tạo nhân viên số", description: "Nút mở hộp tạo nhân viên số" },
  noPermission: { id: "work.workforce.list.no-permission", defaultMessage: "Bạn chưa được cấp quyền xem nhân viên số ({perm}). Liên hệ quản trị nền tảng — danh sách bên dưới sẽ bị từ chối.", description: "Cảnh báo thiếu quyền; {perm} = mã quyền workers.read" },
  created: { id: "work.workforce.list.created", defaultMessage: "Đã tạo nhân viên số “{name}”.", description: "Thông báo đã tạo nhân viên số; {name} = tên" },
  viewProfile: { id: "work.workforce.list.view-profile", defaultMessage: "Xem hồ sơ", description: "Nút xem hồ sơ nhân viên số vừa tạo" },
  searchLabel: { id: "work.workforce.list.search-label", defaultMessage: "Tìm nhân viên số", description: "Nhãn ô tìm kiếm" },
  searchPlaceholder: { id: "work.workforce.list.search-placeholder", defaultMessage: "Tên nhân viên số…", description: "Placeholder ô tìm kiếm" },
  search: { id: "work.workforce.list.search", defaultMessage: "Tìm", description: "Nút tìm" },
  visibility: { id: "work.workforce.list.visibility", defaultMessage: "Phạm vi chia sẻ", description: "Nhãn bộ lọc phạm vi chia sẻ" },
  allScopes: { id: "work.workforce.list.all-scopes", defaultMessage: "Mọi phạm vi", description: "Lựa chọn lọc: mọi phạm vi" },
  status: { id: "work.workforce.list.status", defaultMessage: "Trạng thái", description: "Nhãn bộ lọc trạng thái" },
  loading: { id: "work.workforce.list.loading", defaultMessage: "Đang tải danh sách nhân viên số…", description: "Spinner khi tải danh sách" },
  loadError: { id: "work.workforce.list.load-error", defaultMessage: "Không tải được danh sách nhân viên số.", description: "Lỗi tải danh sách" },
  emptyTitle: { id: "work.workforce.list.empty-title", defaultMessage: "Chưa có nhân viên số nào", description: "Tiêu đề trạng thái rỗng" },
  emptyFiltered: { id: "work.workforce.list.empty-filtered", defaultMessage: "Không có kết quả khớp bộ lọc. Thử xoá bớt điều kiện tìm.", description: "Gợi ý khi lọc không ra kết quả" },
  emptyHint: { id: "work.workforce.list.empty-hint", defaultMessage: "Sang tab “{tab}” để dựng nhân viên số đầu tiên.", description: "Gợi ý khi chưa có nhân viên số; {tab} = tên tab Dạy việc" },
  loadingMore: { id: "work.workforce.list.loading-more", defaultMessage: "Đang tải…", description: "Nút xem thêm khi đang tải" },
  loadMore: { id: "work.workforce.list.load-more", defaultMessage: "Xem thêm", description: "Nút tải trang kế" },
  showing: { id: "work.workforce.list.showing", defaultMessage: "Đang hiện {n, plural, other {# nhân viên số}}", description: "Số nhân viên số đang hiện" },
});

const SELECT_CLASS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

const STATUS_OPTIONS = [
  { value: "", label: MSG.allStatuses },
  { value: "active", label: API_MSG.statusActive },
  { value: "disabled", label: API_MSG.statusDisabled },
  { value: "deprecated", label: API_MSG.statusDeprecated },
  { value: "archived", label: API_MSG.statusArchived },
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
    <PageFrame className="ao-rise" head={(
      <>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
        actions={
          <>
            <Button variant="ghost" onClick={() => navigate("/workforce/org-chart")}>
              <Network className="h-4 w-4" aria-hidden="true" /> {t(MSG.orgChart)}
            </Button>
            {canCreate && (
              <Button onClick={() => { setCreated(null); setCreateOpen(true); }}>
                <UserPlus className="h-4 w-4" aria-hidden="true" /> {t(MSG.create)}
              </Button>
            )}
          </>
        }
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message={t(MSG.noPermission, { perm: "workers.read" })} />
        </div>
      )}

      {created && (
        <div
          className="mb-5 flex flex-wrap items-center gap-3 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok"
          role="status"
        >
          <span>{t(MSG.created, { name: created.display_name })}</span>
          <Button
            variant="ghost"
            className="px-3 py-1"
            onClick={() => navigate(`/workforce/${encodeURIComponent(created.worker_id)}`)}
          >
            {t(MSG.viewProfile)}
          </Button>
        </div>
      )}

      <div className="mb-5 flex flex-wrap items-end gap-2">
        <div className="flex items-end gap-2">
          <div className="flex flex-col gap-1.5">
            <label htmlFor="worker-search" className="text-sm font-medium text-ink">{t(MSG.searchLabel)}</label>
            <TextInput
              id="worker-search"
              className="min-w-56"
              placeholder={t(MSG.searchPlaceholder)}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") submitSearch();
              }}
            />
          </div>
          <Button variant="ghost" onClick={submitSearch}>
            <Search className="h-4 w-4" aria-hidden="true" /> {t(MSG.search)}
          </Button>
        </div>

        <div className="flex flex-col gap-1.5">
          <label htmlFor="worker-visibility" className="text-sm font-medium text-ink">{t(MSG.visibility)}</label>
          <select
            id="worker-visibility"
            className={SELECT_CLASS}
            value={visibility}
            onChange={(e) => {
              reset();
              setVisibility(e.target.value);
            }}
          >
            <option value="">{t(MSG.allScopes)}</option>
            {Object.entries(VISIBILITY_LABELS).map(([value, label]) => (
              <option key={value} value={value}>{t(label)}</option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1.5">
          <label htmlFor="worker-status" className="text-sm font-medium text-ink">{t(MSG.status)}</label>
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
              <option key={o.value} value={o.value}>{t(o.label)}</option>
            ))}
          </select>
        </div>
      </div>
      </>
    )}>
      {page.isLoading && items.length === 0 && <Spinner label={t(MSG.loading)} />}
      {page.isError && (
        <ErrorNote message={workforceErrorMessage(page.error, t(MSG.loadError))} />
      )}

      {!page.isLoading && !page.isError && items.length === 0 && (
        <EmptyState
          title={t(MSG.emptyTitle)}
          hint={
            query || visibility || status
              ? t(MSG.emptyFiltered)
              : t(MSG.emptyHint, { tab: navLabel(TEACH_PATH) })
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
                {page.isFetching ? t(MSG.loadingMore) : t(MSG.loadMore)}
              </Button>
            )}
            <span className="text-xs text-muted">{t(MSG.showing, { n: items.length })}</span>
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
    </PageFrame>
  );
}
