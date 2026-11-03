import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ScheduleSummary } from "@/components/workflows/ScheduleSummary";
import { WorkflowInputSummary } from "@/components/workflows/WorkflowStructure";
import { WorkflowReadinessNote } from "@/components/connections/ConnectionReadiness";
import { Card } from "@/components/ui";
import { Badge, Button, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { workflowStatusLabel } from "@/lib/labels";
import { defineMessages, t } from "@/lib/i18n";
import { enumTitle } from "@/lib/enumLabel";
import { workflowDisplayName } from "@/lib/workflowName";

const MSG = defineMessages({
  loadError: { id: "work.workflows.detail.load-error", defaultMessage: "Không tải được quy trình.", description: "Lỗi tải quy trình" },
  descFallback: { id: "work.workflows.detail.desc-fallback", defaultMessage: "Xem thông tin và dữ liệu cần chuẩn bị trước khi chạy.", description: "Mô tả trang khi quy trình không có mô tả" },
  run: { id: "work.workflows.detail.run", defaultMessage: "Chạy quy trình", description: "Nút mở form chạy quy trình" },
  auto: { id: "work.workflows.detail.auto", defaultMessage: "Tự động", description: "Huy hiệu quy trình chạy theo lịch tự động" },
  updated: { id: "work.workflows.detail.updated", defaultMessage: "Cập nhật: {at}", description: "Thời điểm cập nhật; {at} = ngày giờ đã định dạng" },
  howTitle: { id: "work.workflows.detail.how-title", defaultMessage: "Cách quy trình hoạt động", description: "Tiêu đề thẻ mô tả công việc của quy trình" },
  noPresentation: { id: "work.workflows.detail.no-presentation", defaultMessage: "Quy trình này chưa có phần mô tả công việc.", description: "Khi quy trình chưa có mô tả công việc" },
  back: { id: "work.workflows.detail.back", defaultMessage: "← Về danh sách", description: "Liên kết về danh sách quy trình" },
});

export function WorkflowDetailPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { data, isLoading, error } = useQuery({
    queryKey: ["workflow", id],
    queryFn: () => api.getWorkflow(id),
  });

  if (isLoading) return <Spinner />;
  if (error || !data) return <ErrorNote message={t(MSG.loadError)} />;

  const name = workflowDisplayName(data.name, id);
  return (
    <div className="ao-rise">
      <PageHeader
        title={name.text}
        titleIsUserContent={name.isUserContent}
        desc={data.description || t(MSG.descFallback)}
        descIsUserContent={Boolean(data.description)}
        actions={<Button onClick={() => navigate(`/workflows/${encodeURIComponent(id)}/run`)}>{t(MSG.run)}</Button>}
      />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Badge className="bg-line-soft text-muted" title={enumTitle(data.status)}>{workflowStatusLabel(data.status)}</Badge>
        {data.scheduled && <Badge className="bg-status-info-bg text-status-info">{t(MSG.auto)}</Badge>}
        {data.updated_at && <span className="text-xs text-muted">{t(MSG.updated, { at: fmtDateTime(data.updated_at) })}</span>}
      </div>
      <WorkflowReadinessNote workflowId={id} />
      <ScheduleSummary workflowId={id} schedule={data.schedule} />
      <WorkflowInputSummary inputs={data.inputs} />
      <Card>
        <h2 className="mb-3 font-semibold text-ink">{t(MSG.howTitle)}</h2>
        {data.presentation ? (
          <>
            <p className="mb-3 text-sm text-ink" data-i18n="user-content">{data.presentation.overview}</p>
            <ol className="list-decimal space-y-1 pl-5 text-sm text-ink" data-i18n="user-content">
              {data.presentation.steps.map((step, index) => <li key={index}>{step}</li>)}
            </ol>
          </>
        ) : <p className="text-sm text-muted">{t(MSG.noPresentation)}</p>}
      </Card>
      <div className="mt-4"><Link to="/workflows" className="text-sm text-accent hover:underline">{t(MSG.back)}</Link></div>
    </div>
  );
}
