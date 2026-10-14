// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).

import { BASE, call, qs, token, type PageParams } from './_client';
import type { Approval, ApprovalDecisionPayload, ApprovalDecisionResult, AuditEvent, Contribution, Paginated, RerunAgentResponse, Run, SourceFile } from '@/types/api';
import type { AgentWorkResponse } from '@/types/agent-work';

export const runsApi = {

  startRun: (workflow_id: string, inputs: Record<string, unknown>) => call<{ run_id: string }>("/runs", { method: "POST", body: { workflow_id, inputs } }),
  // Phase-1 server pagination: {items,page,page_size,total}. Dashboard KPIs pass an
  // explicit sufficient page_size so the derived counts are NOT page-1-only.
  listRuns: (params: PageParams = {}) => call<Paginated<Run>>(`/runs${qs(params)}`),
  getRun: (id: string) => call<Run>(`/runs/${id}`),
  cancelRun: (id: string) => call<{ status: string; run_id: string }>(`/runs/${id}/cancel`, { method: "POST" }),

  listApprovals: (status?: string) => call<Approval[]>("/approvals" + (status ? `?status=${status}` : "")),
  decide: (id: string, status: 'approved' | 'rejected', commentOrPayload?: string | ApprovalDecisionPayload) => {
    // Accept either a string (legacy callers) or a structured object
    // {reason_category, reason_note, comment} for D8 PO taxonomy.
    // Quorum-aware: a PARTIAL approve returns {status:"pending", approvals, required}
    // instead of a fully-resolved Approval. Callers must branch on the shape
    // (see isPendingDecision in types/api.ts).
    if (typeof commentOrPayload === "string") {
      return call<ApprovalDecisionResult>(`/approvals/${id}/decide`, { method: "POST", body: { status, comment: commentOrPayload } });
    }
    const p = commentOrPayload || {};
    const fallbackComment = p.comment ?? (p.reason_category && p.reason_note ? `[${p.reason_category}] ${p.reason_note}` : null);
    return call<ApprovalDecisionResult>(`/approvals/${id}/decide`, {
      method: "POST",
      body: { status, comment: fallbackComment, reason_category: p.reason_category ?? null, reason_note: p.reason_note ?? null },
    });
  },

  downloadUrl: (artifact_id: number | string): string => `${BASE}/artifacts/${artifact_id}/download?t=${encodeURIComponent(token() || "")}`,
  // Fetch a presigned download URL as JSON using the LIVE Bearer token (avoids the
  // stale ?t= query-token captured at <a>-render time — the 401 root cause). On
  // 401/403/404 it throws an ApiError WITHOUT redirecting (noAuthRedirect) so the
  // caller can surface a clear inline message instead of bouncing to /login.
  artifactDownloadInfo: (artifact_id: number | string) =>
    call<{ url: string; filename: string }>(`/artifacts/${artifact_id}/download-url`, { noAuthRedirect: true }),
  getSourceFiles: (run_id: string) => call<SourceFile[]>(`/runs/${run_id}/source-files`),
  sourceFileUrl: (run_id: string, filename: string): string => `${BASE}/runs/${run_id}/source-files/${encodeURIComponent(filename)}?t=${encodeURIComponent(token() || "")}`,
  // download_url from a test-run result is API-relative (starts with /v1/...) and
  // already carries ?key=...; prepend BASE and append the auth token for an <a> click.
  testRunFileUrl: (downloadUrl: string): string => `${BASE}${downloadUrl}&t=${encodeURIComponent(token() || "")}`,

  // Phase-1 server pagination: {items,page,page_size,total}. `runId` maps to the
  // `run_id` query param (server-supported structural filter). NOTE: the prior flat
  // `audit()` helper that read GET /audit as a flat AuditEvent[] was removed — that
  // endpoint now returns the {items,page,page_size,total} envelope; all consumers go
  // through listAudit. Use `.items` if you need the bare array.
  listAudit: (opts?: PageParams & { runId?: string }) => {
    const { runId, ...page } = opts ?? {};
    return call<Paginated<AuditEvent>>(`/audit${qs({ ...page, run_id: runId })}`);
  },

  getAgentWork: (runId: string) => call<AgentWorkResponse>(`/runs/${runId}/agent-work`),

  rerunAgent: (runId: string, agentId: string, reason?: string) =>
    call<RerunAgentResponse>(`/runs/${runId}/agents/${agentId}/rerun`, {
      method: 'POST',
      body: { reason: reason ?? '' },
    }),

  getContributions: (runId: string) => call<Contribution[]>(`/runs/${runId}/contributions`),

  getAuditExport: (runId: string) => call<unknown>(`/runs/${runId}/audit`),
};
