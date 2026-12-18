import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api } from "@/lib/api";
import { Download } from "lucide-react";
import { Button, Card, PageHeader, Spinner, ErrorNote, Badge } from "@/components/ui";
import { fmtDateTime, fmtBytes } from "@/lib/format";
import { readableRunMessage, runProgressNote, runStatusLabel } from "@/lib/labels";
import { TrustReconciliation } from "@/components/trust/TrustReconciliation";
import { TrustQuestions } from "@/components/trust/TrustQuestions";
import { AuditTimeline } from "@/components/audit/AuditTimeline";
import { RunLiveView } from "@/components/runs/RunLiveView";
import { RunSummaryCard } from "@/components/runs/RunSummaryCard";
import { RunResultTables } from "@/components/runs/RunResultTables";
import { useRunLive } from "@/components/runs/useRunLive";
import { useArtifactDownload } from "@/components/runs/useArtifactDownload";
import { ArtifactPreviewButton } from "@/components/runs/preview/ArtifactPreviewButton";
import { RunRerunActions } from "@/components/runs/RunRerunActions";
import { defineMessages, t } from "@/lib/i18n";
import { workflowDisplayName } from "@/lib/workflowName";
import { deciderLabel } from "@/lib/approvalDecider";

const MSG = defineMessages({
  loadError: { id: "work.run-result.load-error", defaultMessage: "Không tải được kết quả chạy.", description: "Lỗi tải kết quả ca làm" },
  rejectedStatus: { id: "work.run-result.rejected-status", defaultMessage: "Bị từ chối duyệt", description: "Huy hiệu trạng thái khi ca làm bị từ chối duyệt" },
  titleFallback: { id: "work.run-result.title-fallback", defaultMessage: "Kết quả chạy", description: "Tiêu đề khi ca làm không có tên quy trình" },
  started: { id: "work.run-result.started", defaultMessage: "Bắt đầu {at}", description: "Mô tả: thời điểm bắt đầu; {at} = ngày giờ đã định dạng" },
  rejected: { id: "work.run-result.rejected", defaultMessage: "Ca làm dừng lại vì bị từ chối duyệt{by}{step}{reason} Các bước sau đó không chạy.", description: "Ca làm bị từ chối duyệt; {by}/{step}/{reason} là các mảnh rejected-by/rejected-step/rejected-reason hoặc rỗng; {reason} là \".\" khi không có lý do" },
  rejectedBy: { id: "work.run-result.rejected-by", defaultMessage: " bởi {who}", description: "Mảnh 'bởi ai' của câu bị từ chối (giữ dấu cách đầu); {who} = người duyệt" },
  rejectedStep: { id: "work.run-result.rejected-step", defaultMessage: " ở bước «{step}»", description: "Mảnh 'ở bước' của câu bị từ chối (giữ dấu cách đầu); {step} = mã bước" },
  rejectedReason: { id: "work.run-result.rejected-reason", defaultMessage: ": {reason}", description: "Mảnh lý do từ chối; {reason} = lý do người duyệt nhập" },
  failed: { id: "work.run-result.failed", defaultMessage: "Ca làm này bị lỗi{detail} Chưa có kết quả tin cậy.", description: "Ca làm lỗi; {detail} = ': <thông báo lỗi>' hoặc '.'" },
  reports: { id: "work.run-result.reports", defaultMessage: "Báo cáo", description: "Tiêu đề thẻ báo cáo (artifact)" },
  download: { id: "work.run-result.download", defaultMessage: "Tải về", description: "Nút tải một file kết quả của ca làm" },
  downloadLabel: { id: "work.run-result.download-label", defaultMessage: "Tải {name}", description: "Nhãn đọc màn hình của nút tải; {name} = tên file" },
  downloadError: { id: "work.run-result.download-error", defaultMessage: "Không lấy được link tải file — thử lại.", description: "Lỗi khi xin link tải file kết quả" },
  sources: { id: "work.run-result.sources", defaultMessage: "Dữ liệu nguồn", description: "Tiêu đề thẻ dữ liệu nguồn" },
  log: { id: "work.run-result.log", defaultMessage: "Nhật ký", description: "Tiêu đề thẻ nhật ký ca làm" },
  back: { id: "work.run-result.back", defaultMessage: "← Về lịch sử", description: "Liên kết về danh sách ca làm" },
});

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
  const download = useArtifactDownload();

  if (isLoading) return <Spinner />;
  if (error || !data) return <ErrorNote message={t(MSG.loadError)} />;

  const st = runStatusLabel(data.status);
  const failed = data.status === "failed";
  const statusText = data.outcome === "rejected" ? t(MSG.rejectedStatus) : st.text;
  const message = readableRunMessage(data.error);
  // Tên quy trình qua helper chung; ca làm không có cả tên lẫn mã quy trình thì giữ tiêu đề chung.
  const named = workflowDisplayName(data.workflow_name, data.workflow_id);
  const title = named.text === "—" ? { text: t(MSG.titleFallback), isUserContent: false } : named;
  const rejectedBy = deciderLabel(data.outcome_detail?.decided_by);

  return (
    <div>
      <PageHeader
        title={title.text}
        titleIsUserContent={title.isUserContent}
        descInline
        desc={t(MSG.started, { at: fmtDateTime(data.started_at) })}
        actions={(
          <>
            <Badge className={st.cls}>{statusText}</Badge>
            {/* spec run-rerun D-5: server quyết `can_rerun`; FE không tự suy theo trạng thái. */}
            {data.can_rerun && data.workflow_id && <RunRerunActions key={id} runId={id} workflowId={data.workflow_id} />}
          </>
        )}
      />

      {data.outcome === "rejected" && (
        <div className="mb-4 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="status">
          {t(MSG.rejected, {
            by: rejectedBy ? t(MSG.rejectedBy, { who: rejectedBy }) : "",
            step: data.outcome_detail?.step_id ? t(MSG.rejectedStep, { step: data.outcome_detail.step_id }) : "",
            reason: data.outcome_detail?.reason ? t(MSG.rejectedReason, { reason: data.outcome_detail.reason }) : ".",
          })}
        </div>
      )}

      {failed && (
        <div className="mb-4 rounded-xl bg-status-err-bg px-4 py-3 text-sm text-status-err" role="alert">
          {t(MSG.failed, { detail: message ? `: ${message}` : "." })}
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
      {/* Thẻ "Kết quả": bảng của các bước quy trình khai `result_steps` (T-15) — tự ẩn khi không có. */}
      <RunResultTables runId={id} ready={terminal || live.result !== null} />

      {/* Trust surface — chỉ hiện phần có dữ liệu (component tự ẩn nếu không áp dụng). */}
      <div className="mb-4 flex flex-col gap-4">
        <TrustReconciliation runId={id} />
        <TrustQuestions runId={id} />
      </div>

      {data.artifacts.length > 0 && (
        <Card className="mb-4">
          <h2 className="mb-3 font-semibold text-ink">{t(MSG.reports)}</h2>
          <ul className="flex flex-col gap-2">
            {data.artifacts.map((a) => (
              <li key={a.id} className="flex items-center justify-between gap-3 text-sm">
                <span className="text-ink" data-i18n="user-content">{a.name}</span>
                <div className="flex flex-wrap items-center justify-end gap-2">
                  <ArtifactPreviewButton artifact={{ artifact_id: a.id, name: a.name }} contentType={a.content_type} />
                  <Button variant="ghost" disabled={download.pending}
                    aria-label={t(MSG.downloadLabel, { name: a.name })}
                    onClick={() => download.start({ artifact_id: a.id })}>
                    <Download className="h-4 w-4" aria-hidden="true" /> {t(MSG.download)}
                  </Button>
                </div>
              </li>
            ))}
          </ul>
          {download.error && <ErrorNote message={t(MSG.downloadError)} />}
        </Card>
      )}

      {data.source_files.length > 0 && (
        <Card className="mb-4">
          <h2 className="mb-3 font-semibold text-ink">{t(MSG.sources)}</h2>
          <ul className="flex flex-col gap-1.5 text-sm">
            {data.source_files.map((f, i) => (
              <li key={i} className="flex items-center justify-between">
                <span className="text-ink" data-i18n="user-content">{f.name || "—"}</span>
                <span className="text-xs text-muted">{fmtBytes(f.size_bytes)}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card className="mb-4">
        <h2 className="mb-3 font-semibold text-ink">{t(MSG.log)}</h2>
        <AuditTimeline runId={id} />
      </Card>

      <div className="mt-4">
        <Link to="/runs" className="text-sm text-accent hover:underline">{t(MSG.back)}</Link>
      </div>
    </div>
  );
}
