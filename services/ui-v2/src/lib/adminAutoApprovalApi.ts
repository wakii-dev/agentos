/**
 * Typed client cho thẻ "Tự duyệt" (`/admin/auto-approval`) và "Nhật ký tự duyệt"
 * (`/admin/auto-approval-log`) — spec approval-policy-admin R-9, R-10.
 * Biên: `services/api/routes_admin_auto_approval.py` + `services/runtime/approval_step_catalog.py`
 * / `approval_step_policy.py` / `approval_step_log.py`. Quyền `auto_approval.admin` (quản trị
 * nền tảng, xuyên chuỗi). Field giữ snake_case như server (cùng mẫu `adminPackTablesApi.ts`).
 *
 * Lưu = đặt CÙNG một chế độ cho mọi chuỗi đã tick, một giao dịch: lỗi ở một chuỗi thì không ghi
 * chuỗi nào (422 + `reason`, và `tenants` = lý do theo chuỗi khi có).
 */
import { call, qs } from "@/lib/http";

export type AutoApprovalMode = "require" | "auto" | "inherit_parent";
export type AutoApprovalFallback = "require" | "auto";
export type AutoApprovalStatus = "active" | "needs_attention" | "needs_review";
/** Tài khoản lệnh ghi dùng (`approval_preview.actor_kind`). */
export type AutoApprovalActorKind = "owner" | "approver" | "runner" | "service" | "item" | "unknown";

export interface AutoApprovalWrite {
  step_id: string;
  title: string;
  server_key: string;
  server_name: string;
  skill_id: string | null;
  level: string | null;
}

export interface AutoApprovalPolicy {
  id: number;
  mode: AutoApprovalMode;
  fallback: AutoApprovalFallback | null;
  /** Người khởi lượt chạy được tự quyết phiếu của bước này (#2364, ngoại lệ tách vai theo chính sách). */
  initiator_may_decide: boolean;
  status: AutoApprovalStatus;
  status_reason: string | null;
  set_by: string;
  set_at: string | null;
  /** Bước đã đổi (hoặc không còn) kể từ lúc lưu ⇒ hiệu lực là "cần người duyệt". */
  stale: boolean;
}

export interface AutoApprovalTenant {
  tenant_id: string;
  workflow_id: string;
  version: string | null;
  writes_as: { server_key: string; actor_kind: AutoApprovalActorKind | string }[];
  /** Có lệnh ghi `approver_pat` sau bước này ⇒ chế độ tự duyệt dùng PAT của admin. */
  uses_admin_pat: boolean;
  policy: AutoApprovalPolicy | null;
}

export interface AutoApprovalStep {
  step_id: string;
  title: string;
  meaning: string;
  eligible: boolean;
  refusal: string | null;
  writes: AutoApprovalWrite[];
  tenants: AutoApprovalTenant[];
}

export interface AutoApprovalFlow { flow_key: string; name: string; steps: AutoApprovalStep[] }
export interface AutoApprovalWorker { worker_key: string; name: string; flows: AutoApprovalFlow[] }
export interface AutoApprovalCatalog { workers: AutoApprovalWorker[] }

export interface AutoApprovalSetBody {
  tenants: string[];
  mode: AutoApprovalMode;
  fallback: AutoApprovalFallback | null;
  confirm_own_pat: boolean;
  initiator_may_decide?: boolean;
}

export const AUTO_APPROVAL_STEPS_KEY = ["admin", "auto-approval", "steps"] as const;

export type AutoApprovalLogKind = "changes" | "decisions";

export interface AutoApprovalChange {
  at: string;
  tenant_id: string;
  flow_key: string;
  step_id: string;
  by: string;
  event: "set" | "needs_review" | "needs_attention" | "retired";
  mode: AutoApprovalMode | null;
  fallback: AutoApprovalFallback | null;
  previous_mode: AutoApprovalMode | null;
  reason: string | null;
}

export interface AutoApprovalDecision {
  at: string;
  tenant_id: string;
  flow_key: string;
  workflow_id: string;
  run_id: string;
  step_id: string;
  approval_id: string;
  on_behalf_of: string | null;
  source: "auto" | "inherit_parent" | "fallback_auto" | "legacy_rule";
}

export interface AutoApprovalLogFilters {
  flow_key?: string;
  tenant_id?: string;
  /** Ngày ISO `YYYY-MM-DD` (UTC). */
  date_from?: string;
  date_to?: string;
}

export interface AutoApprovalLogPage<T> { items: T[]; next_cursor: string | null; has_more: boolean }

export const adminAutoApprovalApi = {
  steps(): Promise<AutoApprovalCatalog> {
    return call("/admin/auto-approval/steps");
  },
  setStep(flowKey: string, stepId: string, body: AutoApprovalSetBody): Promise<AutoApprovalStep> {
    return call(`/admin/auto-approval/steps/${encodeURIComponent(flowKey)}/${encodeURIComponent(stepId)}`, {
      method: "PUT",
      body,
    });
  },
  /** Nhật ký (cursor, không offset). `cursor` = `next_cursor` của trang trước. */
  log<K extends AutoApprovalLogKind>(kind: K, filters: AutoApprovalLogFilters = {}, cursor?: string | null,
  ): Promise<AutoApprovalLogPage<K extends "changes" ? AutoApprovalChange : AutoApprovalDecision>> {
    return call(`/admin/auto-approval/log${qs({ kind, ...filters, cursor: cursor ?? undefined })}`);
  },
};
