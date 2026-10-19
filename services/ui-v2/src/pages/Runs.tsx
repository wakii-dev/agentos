import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Download, Search } from "lucide-react";
import { api } from "@/lib/api";
import { PageHeader, Spinner, EmptyState, ErrorNote, Badge, Button, TextInput } from "@/components/ui";
import { fmtDateTime, fmtDuration, csvCell, cn } from "@/lib/format";
import { isWaitingRunStatus, runStatusLabel } from "@/lib/labels";
import type { RunBrief } from "@/lib/types";

type TabKey = "mine" | "team" | "pending" | "errors";
type DateRange = "7d" | "30d" | "month";
const PAGE_SIZE = 20;

// "Đang chờ", không phải "Chờ duyệt": tab này giữ MỌI ca làm đang chờ — chờ duyệt
// VÀ chờ người đăng nhập (`awaiting_login`, v3-teach-byot O-5) — nên nhãn theo
// tập trong `lib/labels.ts::WAITING_RUN_STATUSES`, không theo một lý do chờ.
const TAB_LABEL: Record<TabKey, string> = {
  mine: "Của tôi", team: "Cả nhóm", pending: "Đang chờ", errors: "Lỗi",
};

/**
 * Ca làm — port logic v1 (tab mine/team/pending/errors · lọc quy trình ·
 * khoảng thời gian · tìm kiếm · export CSV · phân trang). Live-update bằng polling
 * (thay SSE để khỏi thêm dep; /v2/runs/stream vẫn có nếu sau muốn nâng).
 */
export function RunsPage() {
  const navigate = useNavigate();
  const me = api.currentUser()?.name ?? api.currentUser()?.username ?? "";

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
  const runs: RunBrief[] = useMemo(() => data?.items ?? [], [data]);
  const total = data?.total ?? 0;

  const workflows = useMemo(() => {
    const set = new Set<string>();
    runs.forEach((r) => r.workflow_id && set.add(r.workflow_id));
    return Array.from(set).sort();
  }, [runs]);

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
        const hay = [r.run_id, r.workflow_id, r.workflow_name, r.initiator].filter(Boolean).join(" ").toLowerCase();
        if (!hay.includes(query.toLowerCase())) return false;
      }
      return true;
    });
  }, [runs, tab, workflowFilter, range, query, me]);

  const filterActive = tab !== "team" || workflowFilter !== "__all__" || range !== "7d" || query.trim() !== "";

  const exportCsv = () => {
    const headers = ["run_id", "workflow", "status", "started_at", "finished_at", "creator", "initiator"];
    const rows = filtered.map((r) => [
      csvCell(r.run_id), csvCell(r.workflow_name ?? r.workflow_id ?? ""), csvCell(r.status ?? ""),
      csvCell(r.started_at ?? r.created_at ?? ""), csvCell(r.finished_at ?? ""),
      csvCell(r.workflow_created_by ?? ""), csvCell(r.initiator ?? ""),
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
      <PageHeader title="Ca làm" desc="Các ca làm gần đây. Mở một ca làm để xem kết quả và đối soát." />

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
            {TAB_LABEL[k]}
          </button>
        ))}
      </div>

      {/* Toolbar */}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <select
          aria-label="Lọc theo quy trình"
          className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink"
          value={workflowFilter} onChange={(e) => setWorkflowFilter(e.target.value)}
        >
          <option value="__all__">Tất cả quy trình</option>
          {workflows.map((w) => <option key={w} value={w}>{w}</option>)}
        </select>
        <select
          aria-label="Khoảng thời gian"
          className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink"
          value={range} onChange={(e) => setRange(e.target.value as DateRange)}
        >
          <option value="7d">7 ngày</option>
          <option value="30d">30 ngày</option>
          <option value="month">Tháng này</option>
        </select>
        <div className="relative min-w-[180px] flex-1 max-w-xs">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden="true" />
          <TextInput
            className="w-full pl-8" type="search" placeholder="Tìm quy trình / mã chạy…"
            aria-label="Tìm kiếm" value={query} onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <div className="flex-1" />
        <Button variant="ghost" onClick={exportCsv} disabled={!filtered.length}>
          <Download className="h-4 w-4" aria-hidden="true" /> Xuất CSV
        </Button>
      </div>

      {error && <ErrorNote message="Không tải được lịch sử." />}
      {isLoading && <Spinner />}
      {!isLoading && filtered.length === 0 && <EmptyState title="Không có ca làm nào khớp" />}

      {filtered.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-line">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line bg-card-2 text-left text-xs uppercase tracking-wide text-muted">
                <th className="px-3 py-2">Quy trình</th>
                <th className="px-3 py-2">Trạng thái</th>
                <th className="px-3 py-2">Bắt đầu</th>
                <th className="px-3 py-2">Thời lượng</th>
                <th className="px-3 py-2">Người tạo</th>
                <th className="px-3 py-2">Người chạy</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((r) => {
                const st = runStatusLabel(r.status);
                return (
                  <tr
                    key={r.run_id}
                    onClick={() => navigate(`/runs/${r.run_id}`)}
                    className="cursor-pointer border-b border-line-soft hover:bg-card-2"
                  >
                    <td className="px-3 py-2">
                      <div className="font-medium text-ink">{r.workflow_name ?? r.workflow_id ?? "—"}</div>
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

      {/* Pagination — chỉ hiện khi không lọc client-side (total span toàn bộ) */}
      {!filterActive && total > PAGE_SIZE && (
        <div className="mt-4 flex items-center justify-center gap-3 text-sm">
          <Button variant="ghost" disabled={page <= 1 || isPlaceholderData} onClick={() => setPage((p) => p - 1)}>Trước</Button>
          <span className="text-muted">Trang {page} / {Math.ceil(total / PAGE_SIZE)}</span>
          <Button variant="ghost" disabled={page >= Math.ceil(total / PAGE_SIZE) || isPlaceholderData} onClick={() => setPage((p) => p + 1)}>Sau</Button>
        </div>
      )}
      {filterActive && total > PAGE_SIZE && (
        <p className="mt-3 text-xs text-muted">Đang lọc trên trang hiện tại. Xóa bộ lọc để xem đủ các trang.</p>
      )}
    </div>
  );
}
