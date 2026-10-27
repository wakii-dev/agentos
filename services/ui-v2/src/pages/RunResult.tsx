import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api } from "@/lib/api";
import { Card, PageHeader, Spinner, ErrorNote, Badge } from "@/components/ui";
import { fmtDateTime, fmtBytes } from "@/lib/format";
import { readableRunMessage, runProgressNote, runStatusLabel } from "@/lib/labels";
import { TrustReconciliation } from "@/components/trust/TrustReconciliation";
import { TrustQuestions } from "@/components/trust/TrustQuestions";
import { AuditTimeline } from "@/components/audit/AuditTimeline";
import { RunLiveView } from "@/components/runs/RunLiveView";
import { RunSummaryCard } from "@/components/runs/RunSummaryCard";
import { useRunLive } from "@/components/runs/useRunLive";

/** Trạng thái đã kết thúc (`RunStatus`): `awaiting_*` là ĐANG ĐỖ chờ người, không phải xong. */
const TERMINAL = new Set(["succeeded", "partially_failed", "failed", "degraded", "cancelled"]);
/** Trạng thái mà `error` của ca làm là câu nói cho NGƯỜI DÙNG cần làm gì (backend viết:
 * chờ đăng ký PAT/đăng nhập, hay lý do dừng) — hiện nguyên văn, không chỉ trong nhật ký. */
const EXPLAINED = new Set(["awaiting_login", "degraded"]);

export function RunResultPage() {
  const { id = "" } = useParams();

  const { data, isLoading, error } = useQuery({
    queryKey: ["run", id],
    queryFn: () => api.getRun(id),
    // Poll khi đang chạy để cập nhật trạng thái.
    refetchInterval: (q) => {
      const st = (q.state.data?.status ?? "") as string;
      return ["running", "queued", "pending", "awaiting_login", "awaiting_approval"].includes(st) ? 4000 : false;
    },
  });
  const terminal = TERMINAL.has((data?.status ?? "") as string);
  // Stream sống (R-16) chỉ khi lượt chưa kết thúc; lượt đã xong đọc tóm tắt trực tiếp.
  const { live, connection } = useRunLive(id, !!data && !terminal);

  if (isLoading) return <Spinner />;
  if (error || !data) return <ErrorNote message="Không tải được kết quả chạy." />;

  const st = runStatusLabel(data.status);
  const failed = data.status === "failed";
  const statusText = data.outcome === "rejected" ? "Bị từ chối duyệt" : st.text;
  const message = readableRunMessage(data.error);

  return (
    <div>
      <PageHeader
        title={data.workflow_name || "Kết quả chạy"}
        desc={`Bắt đầu ${fmtDateTime(data.started_at)}`}
        actions={<Badge className={st.cls}>{statusText}</Badge>}
      />

      {data.outcome === "rejected" && (
        <div className="mb-4 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="status">
          Ca làm dừng lại vì bị từ chối duyệt
          {data.outcome_detail?.decided_by ? ` bởi ${data.outcome_detail.decided_by}` : ""}
          {data.outcome_detail?.step_id ? ` ở bước «${data.outcome_detail.step_id}»` : ""}
          {data.outcome_detail?.reason ? `: ${data.outcome_detail.reason}` : "."} Các bước sau đó không chạy.
        </div>
      )}

      {failed && (
        <div className="mb-4 rounded-xl bg-status-err-bg px-4 py-3 text-sm text-status-err" role="alert">
          Ca làm này bị lỗi{message ? `: ${message}` : "."} Chưa có kết quả tin cậy.
        </div>
      )}

      {EXPLAINED.has(data.status ?? "") && message && (
        <div className="mb-4 whitespace-pre-line rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn"
          role="status">
          {message}
        </div>
      )}

      <RunLiveView live={live} connection={connection} workflowId={data.workflow_id} />
      <RunSummaryCard runId={id} ready={terminal || live.result !== null}
        emptyNote={runProgressNote(statusText, data.steps)} />

      {/* Trust surface — chỉ hiện phần có dữ liệu (component tự ẩn nếu không áp dụng). */}
      <div className="mb-4 flex flex-col gap-4">
        <TrustReconciliation runId={id} />
        <TrustQuestions runId={id} />
      </div>

      {data.artifacts.length > 0 && (
        <Card className="mb-4">
          <h2 className="mb-3 font-semibold text-ink">Báo cáo</h2>
          <ul className="flex flex-col gap-2">
            {data.artifacts.map((a) => (
              <li key={a.id} className="flex items-center justify-between text-sm">
                <span className="text-ink">{a.name}</span>
                <span className="text-xs text-muted">{a.content_type || ""}</span>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-muted">Tải file từ chi tiết báo cáo (link ký sẵn qua API).</p>
        </Card>
      )}

      {data.source_files.length > 0 && (
        <Card className="mb-4">
          <h2 className="mb-3 font-semibold text-ink">Dữ liệu nguồn</h2>
          <ul className="flex flex-col gap-1.5 text-sm">
            {data.source_files.map((f, i) => (
              <li key={i} className="flex items-center justify-between">
                <span className="text-ink">{f.name || "—"}</span>
                <span className="text-xs text-muted">{fmtBytes(f.size_bytes)}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card className="mb-4">
        <h2 className="mb-3 font-semibold text-ink">Nhật ký</h2>
        <AuditTimeline runId={id} />
      </Card>

      <div className="mt-4">
        <Link to="/runs" className="text-sm text-accent hover:underline">← Về lịch sử</Link>
      </div>
    </div>
  );
}
