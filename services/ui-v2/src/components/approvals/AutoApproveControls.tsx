/**
 * "Tự duyệt" — spec `auto-approve-and-access-confirmation` R-A1..R-A6.
 *
 * - `AutoApproveToggle`: trên phiếu duyệt (cạnh `PlannedActionsPanel`), nút "Tự duyệt bước
 *   này từ lần sau" — chỉ hiện khi server nói bước bật được (`eligible`, R-A7).
 * - `AutoApproveRuleLine`: một dòng trạng thái (người bật, lúc bật, cảnh báo, nút tắt) —
 *   dùng ở cả phiếu duyệt lẫn khối "Tự duyệt" của trang quy trình.
 * Server là nơi kiểm quyền (R-A2); lỗi quyền hiện nguyên văn từ server.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui";
import { AUTO_MSG as M } from "@/components/approvals/autoApprove.messages";
import { api } from "@/lib/api";
import {
  approvalAutoApi, autoApproveKey, type AutoApproveRule, type AutoApproveStep,
} from "@/lib/approvalAutoApi";
import type { Approval } from "@/lib/approvalsApi";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";

function reasonText(reason: string | null): string {
  if (reason === "pat_missing") return t(M.reasonPat);
  if (reason === "no_permission") return t(M.reasonPermission);
  if (reason === "account_disabled") return t(M.reasonAccount);
  if (reason === "initiator") return t(M.reasonInitiator);
  return t(M.reasonOther);
}

export function useAutoApproveSet(workflowId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ stepId, enabled }: { stepId: string; enabled: boolean }) =>
      approvalAutoApi.set(workflowId, stepId, enabled),
    onSuccess: (next) => qc.setQueryData(autoApproveKey(workflowId), next),
  });
}

export function AutoApproveRuleLine({ workflowId, step, rule }: {
  workflowId: string; step: AutoApproveStep; rule: AutoApproveRule;
}) {
  const set = useAutoApproveSet(workflowId);
  return (
    <div className="flex flex-col gap-1 text-sm">
      <p className="text-ink">
        {t(M.enabledBy, { who: rule.enabled_by, when: fmtDateTime(rule.enabled_at) })}
      </p>
      {rule.status === "needs_attention" && (
        <p className="text-status-warn" role="status">
          {t(M.attention)} {reasonText(rule.attention_reason)}
        </p>
      )}
      <div>
        <Button variant="ghost" disabled={!rule.can_disable || set.isPending}
          onClick={() => set.mutate({ stepId: step.step_id, enabled: false })}>
          {t(M.disable)}
        </Button>
      </div>
      {set.isError && <p className="text-xs text-status-err" role="alert">{formatApiError(set.error, t(M.saveError))}</p>}
    </div>
  );
}

export function AutoApproveToggle({ approval }: { approval: Approval }) {
  const run = useQuery({
    queryKey: ["run", approval.run_id],
    queryFn: () => api.getRun(approval.run_id),
    enabled: !!approval.run_id,
    staleTime: 60_000,
    retry: false,
  });
  const workflowId = run.data?.workflow_id ?? "";
  const list = useQuery({
    queryKey: autoApproveKey(workflowId),
    queryFn: () => approvalAutoApi.list(workflowId),
    enabled: workflowId !== "",
    retry: false,
  });
  const set = useAutoApproveSet(workflowId);
  const step = list.data?.steps.find((s) => s.step_id === approval.step_id);
  if (!step) return null;
  if (step.rule) return <AutoApproveRuleLine workflowId={workflowId} step={step} rule={step.rule} />;
  if (!step.eligible) return null;
  return (
    <section className="flex flex-col gap-1 rounded-xl border border-line bg-card-2 px-4 py-3">
      <div>
        <Button variant="ghost" disabled={set.isPending}
          onClick={() => set.mutate({ stepId: step.step_id, enabled: true })}>
          {t(M.enable)}
        </Button>
      </div>
      <p className="text-xs text-muted">{t(M.enableHint)}</p>
      {set.isError && <p className="text-xs text-status-err" role="alert">{formatApiError(set.error, t(M.saveError))}</p>}
    </section>
  );
}
