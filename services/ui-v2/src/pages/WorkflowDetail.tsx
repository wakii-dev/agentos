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

export function WorkflowDetailPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { data, isLoading, error } = useQuery({
    queryKey: ["workflow", id],
    queryFn: () => api.getWorkflow(id),
  });

  if (isLoading) return <Spinner />;
  if (error || !data) return <ErrorNote message="Không tải được quy trình." />;

  return (
    <div className="ao-rise">
      <PageHeader
        title={data.name}
        desc={data.description || "Xem thông tin và dữ liệu cần chuẩn bị trước khi chạy."}
        actions={<Button onClick={() => navigate(`/workflows/${encodeURIComponent(id)}/run`)}>Chạy quy trình</Button>}
      />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Badge className="bg-line-soft text-muted">{workflowStatusLabel(data.status)}</Badge>
        {data.scheduled && <Badge className="bg-status-info-bg text-status-info">Tự động</Badge>}
        {data.updated_at && <span className="text-xs text-muted">Cập nhật: {fmtDateTime(data.updated_at)}</span>}
      </div>
      <WorkflowReadinessNote workflowId={id} />
      <ScheduleSummary workflowId={id} schedule={data.schedule} />
      <WorkflowInputSummary inputs={data.inputs} />
      <Card>
        <h2 className="mb-3 font-semibold text-ink">Cách quy trình hoạt động</h2>
        {data.presentation ? (
          <>
            <p className="mb-3 text-sm text-ink">{data.presentation.overview}</p>
            <ol className="list-decimal space-y-1 pl-5 text-sm text-ink">
              {data.presentation.steps.map((step, index) => <li key={index}>{step}</li>)}
            </ol>
          </>
        ) : <p className="text-sm text-muted">Quy trình này chưa có phần mô tả công việc.</p>}
      </Card>
      <div className="mt-4"><Link to="/workflows" className="text-sm text-accent hover:underline">← Về danh sách</Link></div>
    </div>
  );
}
