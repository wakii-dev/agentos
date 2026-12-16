import { PageFrame } from "@/components/PageFrame";
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { SearchBox } from "@/components/SearchBox";
import { api } from "@/lib/api";
import { PageHeader, Spinner, EmptyState, ErrorNote, Badge, Button } from "@/components/ui";
import { fmtDateTime, fmtDuration, csvCell, cn, intlLocale } from "@/lib/format";
import { WAITING_RUN_STATUSES, runStatusLabel } from "@/lib/labels";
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
});

type TabKey = "mine" | "team" | "pending" | "errors";
type DateRange = "7d" | "30d" | "month";
const PAGE_SIZE = 20;
const Q_DEBOUNCE_MS = 250;

/** Mốc bắt đầu (ISO, UTC "Z") của khoảng ngày: 7/30 ngày gần nhất, hoặc 00:00 ngày 1 tháng này theo giờ máy. */
function sinceOf(range: DateRange): string {
  const now = new Date();
  if (range === "month") return new Date(now.getFullYear(), now.getMonth(), 1).toISOString();
  return new Date(now.getTime() - (range === "7d" ? 7 : 30) * 86_400_000).toISOString();
}

// "Đang chờ", không phải "Chờ duyệt": tab này giữ MỌI ca làm đang chờ — chờ duyệt
// VÀ chờ người đăng nhập (`awaiting_login`, v3-teach-byot O-5) — nên nhãn theo
// tập trong `lib/labels.ts::WAITING_RUN_STATUSES`, không theo một lý do chờ.
const TAB_LABEL: Record<TabKey, MessageDescriptor> = {
  mine: MSG.tabMine, team: MSG.tabTeam, pending: MSG.tabPending, errors: MSG.tabErrors,
};

/**
 * Ca làm — tab mine/team/pending/errors · lọc quy trình · khoảng thời gian · tìm kiếm · export CSV ·
 * phân trang. MÁY CHỦ lọc (since/status/workflow_id/q/mine) nên `total` và trang là sau lọc.
 * Live-update bằng polling (thay SSE để khỏi thêm dep; /v2/runs/stream vẫn có nếu sau muốn nâng).
 */
export function RunsPage() {
  const navigate = useNavigate();
  const [tab, setTab] = useState<TabKey>("mine");
  const [workflowFilter, setWorkflowFilter] = useState("__all__");
  const [range, setRange] = useState<DateRange>("7d");
  const [query, setQuery] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);

  // Ô tìm: gõ vào ô ngay, nhưng chỉ gửi `q` lên máy chủ sau 250ms (một lần gọi cho cả mã gõ dài) và về trang 1.
  useEffect(() => {
    const trimmed = query.trim();
    if (trimmed === q) return undefined;
    const timer = setTimeout(() => { setQ(trimmed); setPage(1); }, Q_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [query, q]);

  // Mốc `since` ổn định theo khoảng đã chọn (không đổi mỗi lần polling ⇒ queryKey không đổi).
  const since = useMemo(() => sinceOf(range), [range]);
  const filters = useMemo(() => ({
    since,
    ...(tab === "mine" ? { mine: true } : {}),
    ...(tab === "pending" ? { status: [...WAITING_RUN_STATUSES] } : {}),
    ...(tab === "errors" ? { status: ["failed"] } : {}),
    ...(workflowFilter !== "__all__" ? { workflow_id: workflowFilter } : {}),
    ...(q ? { q } : {}),
  }), [since, tab, workflowFilter, q]);

  const { data, isLoading, isPlaceholderData, error, refetch } = useQuery({
    queryKey: ["runs", { ...filters, page, page_size: PAGE_SIZE }],
    queryFn: () => api.listRuns({ ...filters, page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
    refetchInterval: 8000, // live-update (polling)
  });
  const loadFailed = error != null && data === undefined;
  const runs: RunBrief[] = useMemo(() => data?.items ?? [], [data]);
  const total = data?.total ?? 0;

  // Ô lọc lấy từ DANH MỤC quy trình (không chỉ từ trang đang xem); ca làm trên trang bổ sung lựa chọn hiện tại.
  const { nameOf, items: catalog } = useWorkflowNames();
  const workflows = workflowOptions([...catalog, ...runs], nameOf, intlLocale());

  const exportCsv = () => {
    const headers = [MSG.csvRunId, MSG.csvWorkflow, MSG.csvStatus, MSG.csvStarted, MSG.csvFinished, MSG.csvCreator, MSG.csvInitiator, MSG.csvWorkflowId]
      .map((m) => csvCell(t(m)));
    const rows = runs.map((r) => [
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
    <PageFrame head={(
      <>
      <PageHeader title={t(MSG.title)} desc={t(MSG.desc)} />

      {/* Tabs */}
      <div className="mb-4 flex gap-1 border-b border-line-soft">
        {(["mine", "team", "pending", "errors"] as TabKey[]).map((k) => (
          <button
            key={k}
            onClick={() => { setTab(k); setPage(1); }}
            className={cn(
              "border-b-2 px-3 py-2 text-sm font-medium transition",
              tab === k ? "border-accent text-accent" : "border-transparent text-muted hover:text-ink",
            )}
          >
            {t(TAB_LABEL[k])}
          </button>
        ))}
      </div>

      {/* Toolbar: bộ lọc xuống dòng trong nhóm riêng; nút CSV luôn ở mép phải, không rơi lệch trái khi hẹp. */}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
          <select
            aria-label={t(MSG.filterWorkflow)}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink"
            value={workflowFilter} onChange={(e) => { setWorkflowFilter(e.target.value); setPage(1); }}
          >
            <option value="__all__">{t(MSG.allWorkflows)}</option>
            {workflows.map((w) => <option key={w.id} value={w.id} title={w.id}>{w.label}</option>)}
          </select>
          <select
            aria-label={t(MSG.range)}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink"
            value={range} onChange={(e) => { setRange(e.target.value as DateRange); setPage(1); }}
          >
            <option value="7d">{t(MSG.range7)}</option>
            <option value="30d">{t(MSG.range30)}</option>
            <option value="month">{t(MSG.rangeMonth)}</option>
          </select>
          <SearchBox
            hideLabel className="min-w-[180px] max-w-xs flex-1" label={t(MSG.search)}
            placeholder={t(MSG.searchPlaceholder)} value={query} onChange={setQuery}
          />
        </div>
        <Button variant="ghost" className="ml-auto shrink-0" onClick={exportCsv} disabled={!runs.length}>
          <Download className="h-4 w-4" aria-hidden="true" /> {t(MSG.exportCsv)}
        </Button>
      </div>
      </>
    )}>
      {error && <ErrorNote message={t(MSG.loadError)} onRetry={() => { void refetch(); }} />}
      {isLoading && <Spinner />}
      {/* Chỉ kết luận "không có ca nào khớp" khi ĐÃ có phản hồi thành công (kể cả items=[]);
          GET lỗi mà chưa có dữ liệu thì chỉ hiện lỗi tải (#1653). */}
      {!isLoading && !loadFailed && runs.length === 0 && <EmptyState title={t(MSG.empty)} />}

      {runs.length > 0 && (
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
              {runs.map((r) => {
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

      {/* Phân trang: `total` là tổng SAU lọc (máy chủ lọc), nên chỉ hiện khi có hơn một trang. */}
      {total > PAGE_SIZE && (
        <div className="mt-4 flex items-center justify-center gap-3 text-sm">
          <Button variant="ghost" disabled={page <= 1 || isPlaceholderData} onClick={() => setPage((p) => p - 1)}>{t(MSG.prev)}</Button>
          <span className="text-muted">{t(MSG.page, { page, pages: Math.ceil(total / PAGE_SIZE) })}</span>
          <Button variant="ghost" disabled={page >= Math.ceil(total / PAGE_SIZE) || isPlaceholderData} onClick={() => setPage((p) => p + 1)}>{t(MSG.next)}</Button>
        </div>
      )}
    </PageFrame>
  );
}
