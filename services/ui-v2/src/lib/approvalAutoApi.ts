/**
 * Tự duyệt theo bước của quy trình — `GET/PUT /workflows/{wf}/auto-approve[/{step}]`
 * (spec `auto-approve-and-access-confirmation` R-A1..R-A7; BE
 * `services/api/routes_approval_auto.py`).
 *
 * Server quyết định bước nào bật được (`eligible`, R-A7) và ai tắt được (`can_disable`:
 * người bật hoặc quản trị, R-A2). Mọi request qua `lib/http.ts::call`.
 */
import { call } from "@/lib/http";

export type AutoRuleStatus = "active" | "needs_attention" | "off";

export interface AutoApproveRule {
  enabled_by: string;
  enabled_at: string | null;
  status: AutoRuleStatus;
  /** `pat_missing` | `no_permission` | `initiator` | `not_eligible` khi cần chú ý. */
  attention_reason: string | null;
  can_disable: boolean;
}

export interface AutoApproveStep {
  step_id: string;
  title: string;
  eligible: boolean;
  refusal: string | null;
  rule: AutoApproveRule | null;
}

export interface AutoApproveList {
  workflow_id: string;
  steps: AutoApproveStep[];
}

export const autoApproveKey = (workflowId: string) => ["auto-approve", workflowId] as const;

export const approvalAutoApi = {
  list(workflowId: string): Promise<AutoApproveList> {
    return call(`/workflows/${encodeURIComponent(workflowId)}/auto-approve`);
  },

  set(workflowId: string, stepId: string, enabled: boolean): Promise<AutoApproveList> {
    return call(
      `/workflows/${encodeURIComponent(workflowId)}/auto-approve/${encodeURIComponent(stepId)}`,
      { method: "PUT", body: { enabled } },
    );
  },
};
