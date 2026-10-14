// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).

import { call, qs, type PageParams } from './_client';
import type { DryRunResult, Paginated, ValidationResult, Workflow, WorkflowDraft, WorkflowSchedule, WorkflowVersion } from '@/types/api';

export const workflowsApi = {

  // Phase-1 server pagination: returns the {items,page,page_size,total} envelope.
  // Callers that need the full list (e.g. a draft picker filtering client-side)
  // pass a sufficient page_size and read `.items`.
  workflows: (params: PageParams = {}) =>
    call<Paginated<Workflow>>(`/workflows${qs(params)}`),
  workflow: (id: string) => call<Workflow>(`/workflows/${id}`),

  upload: async (file: File, binding?: { sessionId: string; inputName?: string; contentKind: 'table' | 'document' }): Promise<{ id: string; filename: string; path: string; key?: string | null; [key: string]: unknown }> => {
    const fd = new FormData();
    fd.append("file", file);
    if (binding) {
      fd.append("session_id", binding.sessionId);
      fd.append("content_kind", binding.contentKind);
      if (binding.inputName) fd.append("input_name", binding.inputName);
    }
    return call("/uploads", { method: "POST", body: fd });
  },
  previewUploads: (body: Record<string, unknown>) => call<unknown>("/uploads/preview", { method: "POST", body }),

  cloneWorkflow: (workflowId: string, newName: string) => call<{ id: string; name: string }>(`/workflows/${encodeURIComponent(workflowId)}/clone`, { method: "POST", body: { name: newName } }),
  createWorkflow: (body: { name: string; description?: string; domain?: string; owner_role?: string; definition?: Record<string, unknown> }) => call<{ id: string; name: string; status: string }>('/workflows', { method: 'POST', body }),
  updateWorkflow: (id: string, body: { name?: string; description?: string; definition?: Record<string, unknown> }) => call<Workflow>('/workflows/' + id, { method: 'PUT', body }),
  deleteWorkflow: (id: string) => call<unknown>('/workflows/' + id, { method: 'DELETE' }),
  publishWorkflow: (id: string) => call<Workflow>('/workflows/' + id + '/publish', { method: 'POST' }),
  getWorkflowVersions: (id: string) => call<WorkflowVersion[]>('/workflows/' + id + '/versions'),

  // Builder drafts
  listDrafts: (templateId: string) => call<WorkflowDraft[]>(`/templates/${templateId}/drafts`),
  getDraft: (templateId: string, draftId: string) => call<WorkflowDraft>(`/templates/${templateId}/drafts/${draftId}`),
  createDraft: (templateId: string, body: { nodes: unknown[]; edges: unknown[] }) => call<WorkflowDraft>(`/templates/${templateId}/drafts`, { method: 'POST', body }),
  updateDraft: (templateId: string, draftId: string, body: { nodes: unknown[]; edges: unknown[] }) => call<WorkflowDraft>(`/templates/${templateId}/drafts/${draftId}`, { method: 'PUT', body }),
  publishDraft: (templateId: string, draftId: string) => call<unknown>(`/templates/${templateId}/drafts/${draftId}/publish`, { method: 'POST' }),
  validateWorkflow: (templateId: string, body: { nodes: unknown[]; edges: unknown[] }) => call<ValidationResult>(`/templates/${templateId}/validate`, { method: 'POST', body }),
  dryRunWorkflow: (templateId: string, body: { nodes: unknown[]; edges: unknown[]; [key: string]: unknown }) => call<DryRunResult>(`/templates/${templateId}/dry-run`, { method: 'POST', body }),

  // Schedules
  getSchedule: (workflowId: string) => call<{ schedule: WorkflowSchedule | null }>(`/workflows/${workflowId}/schedule`),
  createSchedule: (workflowId: string, body: Partial<WorkflowSchedule>) => call<WorkflowSchedule>(`/workflows/${workflowId}/schedule`, { method: 'POST', body }),
  updateSchedule: (workflowId: string, body: Partial<WorkflowSchedule>) => call<WorkflowSchedule>(`/workflows/${workflowId}/schedule`, { method: 'PUT', body }),
  deleteSchedule: (workflowId: string) => call<unknown>(`/workflows/${workflowId}/schedule`, { method: 'DELETE' }),
  // relative-date-inputs (RD-5): preview what a schedule's relative-date inputs
  // resolve to at the NEXT firing (server-authoritative — resolved against the
  // cron's next-fire instant in the given timezone, not `now`).
  previewScheduleDates: (
    workflowId: string,
    body: { default_inputs: Record<string, unknown>; cron_expression?: string; timezone?: string },
  ) =>
    call<{ resolved: Record<string, string>; next_fire: string; timezone: string }>(
      `/workflows/${workflowId}/schedule/preview-dates`, { method: 'POST', body },
    ),
};
