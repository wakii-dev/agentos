import { useQuery } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { ScheduleEditor } from "@/components/workflows/ScheduleEditor";
import { WorkflowNotifyRecipientsEditor } from "@/components/workflows/WorkflowNotifyRecipientsEditor";
import { WorkflowParamSetsEditor } from "@/components/workflows/WorkflowParamSetsEditor";
import { WorkflowInputSummary, WorkflowSteps } from "@/components/workflows/WorkflowStructure";
import { WorkflowConnectionsPanel } from "@/components/connections/WorkflowConnectionsPanel";
import { Button, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { useCapability } from "@/lib/useCapability";

export function ActivatedWorkflowDetailPage() {
  const { workflowId = "" } = useParams();
  const navigate = useNavigate();
  // R-7 / R-15 sau kích hoạt (review UI-3): sửa danh sách lặp + người nhận cần `workflow.edit`.
  const canEdit = useCapability("workflow.edit").allowed;
  const { data, isLoading, error } = useQuery({
    queryKey: ["workflow", workflowId],
    queryFn: () => api.getWorkflow(workflowId),
    enabled: workflowId !== "",
  });

  if (isLoading) return <Spinner label="Đang tải thông tin quy trình…" />;
  if (error || !data) return <ErrorNote message="Không tải được thông tin quy trình." />;

  return (
    <div className="ao-rise">
      <PageHeader
        title={data.name}
        desc="Xem cấu hình, dữ liệu đầu vào và điều chỉnh lịch chạy của quy trình."
        actions={
          <div className="flex gap-2">
            <Button variant="ghost" onClick={() => navigate("/workflows/drafts")}>← Về danh sách</Button>
            {/* Trang CHẠY của quy trình là `/workflows/:id` (WorkflowDetail → nút
                "Chạy quy trình" của nó mở `/workflows/:id/run`). KHÔNG phải
                `/workflows/:id/detail` — đó chính là trang này, nút sẽ tự trỏ về
                mình và người dùng không đi đâu được (test `…nav.test.tsx` ghim). */}
            <Button onClick={() => navigate(`/workflows/${encodeURIComponent(workflowId)}`)}>Chạy quy trình</Button>
          </div>
        }
      />
      <ScheduleEditor workflowId={workflowId} schedule={data.schedule} />
      {/* mcp-enabler T-7: tab "Kết nối" của từng lượt dùng kỹ năng (chủ sở hữu / quản trị). */}
      <WorkflowConnectionsPanel workflowId={workflowId} />
      {canEdit && (
        <>
          <WorkflowParamSetsEditor workflowId={workflowId}
            stepIds={data.steps.map((step) => step.id).filter((id): id is string => !!id)} />
          <WorkflowNotifyRecipientsEditor workflowId={workflowId} />
        </>
      )}
      <WorkflowInputSummary inputs={data.inputs} />
      <WorkflowSteps steps={data.steps} />
    </div>
  );
}
