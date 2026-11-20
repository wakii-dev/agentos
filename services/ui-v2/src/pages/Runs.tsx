import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { SearchBox } from "@/components/SearchBox";
import { api } from "@/lib/api";
import { PageHeader, Spinner, EmptyState, ErrorNote, Badge, Button } from "@/components/ui";
import { fmtDateTime, fmtDuration, csvCell, cn, intlLocale } from "@/lib/format";
import { isWaitingRunStatus, runStatusLabel } from "@/lib/labels";
import { useWorkflowNames, workflowOptions } from "@/lib/useWorkflowNames";
import type { RunBrief } from "@/lib/types";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { workflowDisplayName } from "@/lib/workflowName";

const MSG = defineMessages({
  tabMine: { id: "work.runs.list.tab-mine", defaultMessage: "Của tôi", description: "Tab ca làm của tôi" },
  tabTeam: { id: "work.runs.list.tab-team", defaultMessage: "Cả nhóm", description: "Tab ca làm của cả nhóm" },
  tabPending: { id: "work.runs.list.tab-pending", defaultMessage: "Đang chờ", description: "Tab ca làm đang chờ (duyệt hoặc đăng nhập)" },
  tabErrors: { id: "work.runs.list.tab-errors", defaultMessage: "Lỗi", description: "Tab ca làm bị lỗi" },
  title: { id: "work.runs.list.title", defaultMessage: "Ca làm", description: "Tiêu đề trang danh sách ca làm" },
  desc: { id: "work.runs.list.desc", defaultMessage: "Các ca làm gần đây. Mở một ca làm để xem kết quả và đối soát.", description: "Mô tả trang danh sách ca làm" },
  filterWorkflow: { id: "work.runs.list.filter-workflow", defaultMessage: "Lọc theo quy trình", description: "aria-label ô lọc theo quy trình" },
  allWorkflows: { id: "work.runs.list.all-workflows", defaultMessage: "Tất cả quy trình", description: "Lựa chọn: tất cả quy trình" },
  range: { id: "work.runs.list.range", defaultMessage: "Khoảng thời gian", description: "aria-label ô chọn khoảng thời gian" },
  range7: { id: "work.runs.list.range-7d", defaultMessage: "7 ngày", description: "Khoảng thời gian 7 ngày" },
  range30: { id: "work.runs.list.range-30d", defaultMessage: "30 ngày", description: "Khoảng thời gian 30 ngày" },
  rangeMonth: { id: "work.runs.list.range-month", defaultMessage: "Tháng này", description: "Khoảng thời gian: tháng này" },
  searchPlaceholder: { id: "work.runs.list.search-placeholder", defaultMessage: "Tìm quy trình / mã chạy…", description: "Placeholder ô tìm kiếm ca làm" },
  search: { id: "work.runs.list.search", defaultMessage: "Tìm kiếm", description: "aria-label ô tìm kiếm" },
  csvRunId: { id: "work.runs.list.csv-run-id", defaultMessage: "run_id", description: "Tiêu đề cột CSV: mã ca làm (giữ tên khoá máy để tệp đối soát được)" },
  csvWorkflow: { id: "work.runs.list.csv-workflow", defaultMessage: "workflow", description: "Tiêu đề cột CSV: tên hiển thị của quy trình (quy trình chưa đặt tên có tên dự phòng kèm mã rút gọn)" },
  csvStatus: { id: "work.runs.list.csv-status", defaultMessage: "status", description: "Tiêu đề cột CSV: trạng thái ca làm" },
  csvStarted: { id: "work.runs.list.csv-started", defaultMessage: "started_at", description: "Tiêu đề cột CSV: thời điểm bắt đầu" },
  csvFinished: { id: "work.runs.list.csv-finished", defaultMessage: "finished_at", description: "Tiêu đề cột CSV: thời điểm kết thúc" },
  csvCreator: { id: "work.runs.list.csv-creator", defaultMessage: "creator", description: "Tiêu đề cột CSV: người tạo quy trình" },
  csvInitiator: { id: "work.runs.list.csv-initiator", defaultMessage: "initiator", description: "Tiêu đề cột CSV: người chạy ca làm" },
  csvWorkflowId: { id: "work.runs.list.csv-workflow-id", defaultMessage: "workflow_id", description: "Tiêu đề cột CSV: mã quy trình ĐẦY ĐỦ (không rút gọn), để đối soát với hệ thống khác" },
  exportCsv: { id: "work.runs.list.export-csv", defaultMessage: "Xuất CSV", description: "Nút xuất danh sách ca làm ra CSV" },
  loadError: { id: "work.runs.list.load-error", defaultMessage: "Không tải được lịch sử.", description: "Lỗi tải danh sách ca làm" },
  empty: { id: "work.runs.list.empty", defaultMessage: "Không có ca làm nào khớp", description: "Khi không có ca làm khớp bộ lọc" },
  colWorkflow: { id: "work.runs.list.col-workflow", defaultMessage: "Quy trình", description: "Cột quy trình" },
  colStatus: { id: "work.runs.list.col-status", defaultMessage: "Trạng thái", description: "Cột trạng thái" },
  colStarted: { id: "work.runs.list.col-started", defaultMessage: "Bắt đầu", description: "Cột thời điểm bắt đầu" },
  colDuration: { id: "work.runs.list.col-duration", defaultMessage: "Thời lượng", description: "Cột thời lượng" },
  colCreator: { id: "work.runs.list.col-creator", defaultMessage: "Người tạo", description: "Cột người tạo quy trình" },
  colInitiator: { id: "work.runs.list.col-initiator", defaultMessage: "Người chạy", description: "Cột người khởi chạy ca làm" },
  prev: { id: "work.runs.list.prev", defaultMessage: "Trước", description: "Nút trang trước" },
  page: { id: "work.runs.list.page", defaultMessage: "Trang {page} / {pages}", description: "Số trang hiện tại / tổng số trang" },
  next: { id: "work.runs.list.next", defaultMessage: "Sau", description: "Nút trang sau" },
  filteredNote: { id: "work.runs.list.filtered-note", defaultMessage: "Bộ lọc chỉ áp dụng cho trang đang xem. Dùng Trước / Sau để xem các trang còn lại.", description: "Ghi chú khi lọc phía client trên một trang" },
});

type TabKey = "mine" | "team" | "pending" | "errors";
type DateRange = "7d" | "30d" | "month";
const PAGE_SIZE = 20;

// "Đang chờ", không phải "Chờ duyệt": tab này giữ MỌI ca làm đang chờ — chờ duyệt
// VÀ chờ người đăng nhập (`awaiting_login`, v3-teach-byot O-5) — nên nhãn theo
// tập trong `lib/labels.ts::WAITING_RUN_STATUSES`, không theo một lý do chờ.
const TAB_LABEL: Record<TabKey, MessageDescriptor> = {
  mine: MSG.tabMine, team: MSG.tabTeam, pending: MSG.tabPending, errors: MSG.tabErrors,
};

/**
 * Ca làm — port logic v1 (tab mine/team/pending/errors · lọc quy trình ·
 * khoảng thời gian · tìm kiếm · export CSV · phân trang). Live-update bằng polling
 * (thay SSE để khỏi thêm dep; /v2/runs/stream vẫn có nếu sau muốn nâng).
 */
export function RunsPage() {
  const navigate = useNavigate();
  // Danh tính lấy từ CHÍNH query ["auth","me"] (cùng key với useCapabilitySet → không fetch trùng)
  // để trang render lại khi /auth/me về. `initiator` của run do server ghi = `username`
  // (routes_runs.py), nên so khớp theo username — KHÔNG theo tên hiển thị.
  const meQ = useQuery({
    queryKey: ["auth", "me"], queryFn: () => api.me(), staleTime: 5 * 60 * 1000,
    retry: false, enabled: api.isAuthed(),
  });
  const meUser = meQ.data ?? api.currentUser();
  const me = meUser?.username ?? "";
  const meLoading = meQ.isLoading;

  const [tab, setTab] = useState<TabKey>("mine");
  const [workflowFilter, setWorkflowFilter] = useState("__all__");
  const [range, setRange] = useState<DateRange>("7d");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);

  const { data, isLoading, isPlaceholderData, error } = useQuery({
    queryKey: ["runs", { page, page_size: PAGE_SIZE }],
    queryFn: () => api.listRuns({ page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
    refetchInterval: 8000, // live-update (polling)
  });
  const loadFailed = error != null && data === undefined;
  const runs: RunBrief[] = useMemo(() => data?.items ?? [], [data]);
  const total = data?.total ?? 0;

  const { nameOf } = useWorkflowNames();
  const workflows = workflowOptions(runs, nameOf, intlLocale());

  const filtered = useMemo(() => {
    const now = Date.now();
    const cutoff = range === "7d" ? now - 7 * 86_400_000
      : range === "30d" ? now - 30 * 86_400_000
      : new Date(new Date().getFullYear(), new Date().getMonth(), 1).getTime();
    return runs.filter((r) => {
      const ts = new Date(r.started_at ?? r.created_at ?? 0).getTime();
      if (ts && ts < cutoff) return false;
      if (tab === "mine" && me && r.initiator !== me) return false;
      if (tab === "pending" && !isWaitingRunStatus(r.status)) return false;
      if (tab === "errors" && r.status !== "failed") return false;
      if (workflowFilter !== "__all__" && r.workflow_id !== workflowFilter) return false;
      if (query) {
        const hay = [r.run_id, r.workflow_id, r.workflow_name, workflowDisplayName(r.workflow_name, r.workflow_id).text, r.initiator].filter(Boolean).join(" ").toLowerCase();
        if (!hay.includes(query.toLowerCase())) return false;
      }
      return true;
    });
  }, [runs, tab, workflowFilter, range, query, me]);

  const filterActive = tab !== "team" || workflowFilter !== "__all__" || range !== "7d" || query.trim() !== "";

  const exportCsv = () => {
    const headers = [MSG.csvRunId, MSG.csvWorkflow, MSG.csvStatus, MSG.csvStarted, MSG.csvFinished, MSG.csvCreator, MSG.csvInitiator, MSG.csvWorkflowId]
      .map((m) => csvCell(t(m)));
    const rows = filtered.map((r) => [
      csvCell(r.run_id), csvCell(workflowDisplayName(r.workflow_name, r.workflow_id).text), csvCell(r.status ?? ""),
      csvCell(r.started_at ?? r.created_at ?? ""), csvCell(r.finished_at ?? ""),
      csvCell(r.workflow_created_by ?? ""), csvCell(r.initiator ?? ""),
      csvCell(r.workflow_id ?? ""), // mã ĐẦY ĐỦ (cột tên có thể là tên dự phòng với mã rút gọn)
    ].join(","));
    const blob = new Blob(["\ufeff" + [headers.join(","), ...rows].join("\n")], { type: "text/csv;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `runs-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
  };

  return (
    <div>
      <PageHeader title={t(MSG.title)} desc={t(MSG.desc)} />

      {/* Tabs */}
      <div className="mb-4 flex gap-1 border-b border-line-soft">
        {(["mine", "team", "pending", "errors"] as TabKey[]).map((k) => (
          <button
            key={k}
            onClick={() => setTab(k)}
            className={cn(
              "border-b-2 px-3 py-2 text-sm font-medium transition",
              tab === k ? "border-accent text-accent" : "border-transparent text-muted hover:text-ink",
            )}
          >
            {t(TAB_LABEL[k])}
          </button>
        ))}
      </div>

      {/* Toolbar */}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <select
          aria-label={t(MSG.filterWorkflow)}
          className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink"
          value={workflowFilter} onChange={(e) => setWorkflowFilter(e.target.value)}
        >
          <option value="__all__">{t(MSG.allWorkflows)}</option>
          {workflows.map((w) => <option key={w.id} value={w.id} title={w.id}>{w.label}</option>)}
        </select>
        <select
          aria-label={t(MSG.range)}
          className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink"
          value={range} onChange={(e) => setRange(e.target.value as DateRange)}
        >
          <option value="7d">{t(MSG.range7)}</option>
          <option value="30d">{t(MSG.range30)}</option>
          <option value="month">{t(MSG.rangeMonth)}</option>
        </select>
        <SearchBox
          hideLabel className="min-w-[180px] max-w-xs flex-1" label={t(MSG.search)}
          placeholder={t(MSG.searchPlaceholder)} value={query} onChange={setQuery}
        />
        <div className="flex-1" />
        <Button variant="ghost" onClick={exportCsv} disabled={!filtered.length}>
          <Download className="h-4 w-4" aria-hidden="true" /> {t(MSG.exportCsv)}
        </Button>
      </div>

      {error && <ErrorNote message={t(MSG.loadError)} />}
      {(isLoading || (tab === "mine" && meLoading)) && <Spinner />}
      {/* Chỉ kết luận "không có ca nào khớp" khi ĐÃ có phản hồi thành công (kể cả items=[]);
          GET lỗi mà chưa có dữ liệu thì chỉ hiện lỗi tải (#1653). */}
      {!isLoading && !(tab === "mine" && meLoading) && !loadFailed && filtered.length === 0 && <EmptyState title={t(MSG.empty)} />}

      {filtered.length > 0 && (
        <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-card-2 text-left text-xs uppercase tracking-wide text-muted">
                <th className="px-3 py-2">{t(MSG.colWorkflow)}</th>
                <th className="px-3 py-2">{t(MSG.colStatus)}</th>
                <th className="px-3 py-2">{t(MSG.colStarted)}</th>
                <th className="px-3 py-2">{t(MSG.colDuration)}</th>
                <th className="px-3 py-2">{t(MSG.colCreator)}</th>
                <th className="px-3 py-2">{t(MSG.colInitiator)}</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((r) => {
                const st = runStatusLabel(r.status);
                const name = workflowDisplayName(r.workflow_name, r.workflow_id);
                return (
                  <tr
                    key={r.run_id}
                    onClick={() => navigate(`/runs/${r.run_id}`)}
                    className="cursor-pointer border-b border-line-soft hover:bg-card-2"
                  >
                    <td className="px-3 py-2">
                      <div className="font-medium text-ink" data-i18n={name.isUserContent ? "user-content" : undefined}>{name.text}</div>
                      <div className="font-mono text-[11px] text-muted">{r.run_id}</div>
                    </td>
                    <td className="px-3 py-2"><Badge className={st.cls}>{st.text}</Badge></td>
                    <td className="px-3 py-2 text-muted">{fmtDateTime(r.started_at ?? r.created_at)}</td>
                    <td className="px-3 py-2 font-mono text-muted">{fmtDuration(r.duration_ms)}</td>
                    <td className="px-3 py-2 text-ink">{r.workflow_created_by ?? "—"}</td>
                    <td className="px-3 py-2 text-ink">{r.initiator ?? "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Pagination — luôn hiện khi có nhiều trang: bộ lọc chạy phía client trên TỪNG trang nên
          không được giấu điều hướng, nếu không ca khớp ở trang sau không với tới được (#1654). */}
      {total > PAGE_SIZE && (
        <div className="mt-4 flex items-center justify-center gap-3 text-sm">
          <Button variant="ghost" disabled={page <= 1 || isPlaceholderData} onClick={() => setPage((p) => p - 1)}>{t(MSG.prev)}</Button>
          <span className="text-muted">{t(MSG.page, { page, pages: Math.ceil(total / PAGE_SIZE) })}</span>
          <Button variant="ghost" disabled={page >= Math.ceil(total / PAGE_SIZE) || isPlaceholderData} onClick={() => setPage((p) => p + 1)}>{t(MSG.next)}</Button>
        </div>
      )}
      {filterActive && total > PAGE_SIZE && (
        <p className="mt-3 text-xs text-muted">{t(MSG.filteredNote)}</p>
      )}
    </div>
  );
}
