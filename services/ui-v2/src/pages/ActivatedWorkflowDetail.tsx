import { useQuery } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { ScheduleEditor } from "@/components/workflows/ScheduleEditor";
import { WorkflowAutoApprovePanel } from "@/components/workflows/WorkflowAutoApprovePanel";
import { WorkflowNotifyRecipientsEditor } from "@/components/workflows/WorkflowNotifyRecipientsEditor";
import { WorkflowParamSetsEditor } from "@/components/workflows/WorkflowParamSetsEditor";
import { WorkflowInputSummary, WorkflowSteps } from "@/components/workflows/WorkflowStructure";
import { StoredTemplateManager } from "@/components/workflows/StoredTemplateManager";
import { WorkflowConnectionsPanel } from "@/components/connections/WorkflowConnectionsPanel";
import { Button, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { useCapability } from "@/lib/useCapability";
import { isSampleInput, isStoredInput } from "@/lib/workflowTemplatesApi";
import { defineMessages, t } from "@/lib/i18n";
import { workflowDisplayName } from "@/lib/workflowName";

const MSG = defineMessages({
  loading: { id: "work.workflows.settings.loading", defaultMessage: "Đang tải thông tin quy trình…", description: "Spinner khi tải cài đặt quy trình" },
  loadError: { id: "work.workflows.settings.load-error", defaultMessage: "Không tải được thông tin quy trình.", description: "Lỗi tải cài đặt quy trình" },
  desc: { id: "work.workflows.settings.desc", defaultMessage: "Xem cấu hình, dữ liệu đầu vào và điều chỉnh lịch chạy của quy trình.", description: "Mô tả trang cài đặt quy trình đã kích hoạt" },
  back: { id: "work.workflows.settings.back", defaultMessage: "← Về danh sách", description: "Nút về danh sách quy trình" },
  run: { id: "work.workflows.settings.run", defaultMessage: "Chạy quy trình", description: "Nút mở trang chạy quy trình" },
});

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

  if (isLoading) return <Spinner label={t(MSG.loading)} />;
  if (error || !data) return <ErrorNote message={t(MSG.loadError)} />;

  const name = workflowDisplayName(data.name, workflowId);
  return (
    <div className="ao-rise">
      <PageHeader
        title={name.text}
        titleIsUserContent={name.isUserContent}
        desc={t(MSG.desc)}
        actions={
          <div className="flex gap-2">
            <Button variant="ghost" onClick={() => navigate("/workflows/drafts")}>{t(MSG.back)}</Button>
            {/* Trang CHẠY của quy trình là `/workflows/:id` (WorkflowDetail → nút
                "Chạy quy trình" của nó mở `/workflows/:id/run`). KHÔNG phải
                `/workflows/:id/detail` — đó chính là trang này, nút sẽ tự trỏ về
                mình và người dùng không đi đâu được (test `…nav.test.tsx` ghim). */}
            <Button onClick={() => navigate(`/workflows/${encodeURIComponent(workflowId)}`)}>{t(MSG.run)}</Button>
          </div>
        }
      />
      <ScheduleEditor workflowId={workflowId} schedule={data.schedule} />
      {/* mcp-enabler T-7: tab "Kết nối" của từng lượt dùng kỹ năng (chủ sở hữu / quản trị). */}
      <WorkflowConnectionsPanel workflowId={workflowId} />
      {/* spec auto-approve R-A1/R-A3: bước đang tự duyệt + người bật (ai xem quy trình cũng thấy). */}
      <WorkflowAutoApprovePanel workflowId={workflowId} />
      {canEdit && (
        <>
          <WorkflowParamSetsEditor workflowId={workflowId}
            stepIds={data.steps.map((step) => step.id).filter((id): id is string => !!id)} />
          <WorkflowNotifyRecipientsEditor workflowId={workflowId} />
        </>
      )}
      {/* R-11: ô tệp `stored` ⇒ lưu mẫu một lần ngay dưới ô đó (chủ quy trình).
          run-input-sample-file R-2: ô `sample` ⇒ lưu file mẫu cho người chạy tải về (không phải dữ liệu). */}
      <WorkflowInputSummary inputs={data.inputs} renderExtra={(input) => {
        if (isStoredInput(input)) return <StoredTemplateManager workflowId={workflowId} input={input} canEdit={canEdit} />;
        if (isSampleInput(input)) {
          return <StoredTemplateManager workflowId={workflowId} input={input} canEdit={canEdit} role="sample" />;
        }
        return null;
      }} />
      <WorkflowSteps steps={data.steps} />
    </div>
  );
}
