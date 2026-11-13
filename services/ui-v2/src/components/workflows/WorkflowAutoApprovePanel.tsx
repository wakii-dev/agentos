/**
 * Khối "Tự duyệt" ở trang chi tiết quy trình (spec `auto-approve-and-access-confirmation`
 * R-A1, R-A3): mọi người xem quy trình đều thấy bước nào đang tự duyệt, ai bật, lúc nào,
 * cảnh báo khi cần bật lại / đổi PAT; nút "Tắt tự duyệt" bật cho người bật hoặc quản trị.
 * Quy trình không có bước duyệt nào ⇒ không hiện gì.
 */
import { useQuery } from "@tanstack/react-query";
import { Card, ErrorNote } from "@/components/ui";
import { AutoApproveRuleLine } from "@/components/approvals/AutoApproveControls";
import { AUTO_MSG as M } from "@/components/approvals/autoApprove.messages";
import { approvalAutoApi, autoApproveKey } from "@/lib/approvalAutoApi";
import { t } from "@/lib/i18n";

export function WorkflowAutoApprovePanel({ workflowId }: { workflowId: string }) {
  const q = useQuery({
    queryKey: autoApproveKey(workflowId),
    queryFn: () => approvalAutoApi.list(workflowId),
    enabled: workflowId !== "",
  });
  if (q.isLoading) return null;
  if (q.isError) return <ErrorNote message={t(M.loadError)} />;
  const steps = q.data?.steps ?? [];
  if (steps.length === 0) return null;
  const live = steps.filter((s) => s.rule);
  return (
    <Card className="mb-4">
      <h2 className="mb-3 font-semibold text-ink">{t(M.title)}</h2>
      {live.length === 0 && <p className="text-sm text-muted">{t(M.empty)}</p>}
      <ul className="flex flex-col gap-3">
        {live.map((step) => (
          <li key={step.step_id} className="flex flex-col gap-1">
            <span className="text-sm font-medium text-ink" data-i18n="user-content">{step.title}</span>
            {step.rule && <AutoApproveRuleLine workflowId={workflowId} step={step} rule={step.rule} />}
          </li>
        ))}
      </ul>
    </Card>
  );
}
