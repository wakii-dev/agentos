// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).

import { call } from './_client';

export const aiApi = {

  // AI
  aiSuggestConfig: (body: { step_type: string; sample_metadata: Record<string, unknown>; sample_rows?: unknown[]; user_hint?: string }) =>
    call<{ config_patch: Record<string, unknown>; explanation: string; fallback: boolean; redaction_applied: boolean }>(
      '/ai/suggest-config', { method: 'POST', body }
    ),
  aiChat: (body: { message: string; [key: string]: unknown }) => call<unknown>('/ai/chat', { method: 'POST', body }),

  // AI Builder Copilot
  aiDraftWorkflow: (body: { description: string; template_id?: string; metadata?: Record<string, unknown> }) =>
    call<{
      graph_dsl: { nodes: unknown[]; edges: unknown[]; template_id: string };
      runtime_dsl: { steps: unknown[] };
      validation: { valid: boolean; errors: string[]; details: Array<{ path: string; message: string; kind: string }> };
      explanation: string;
      audit_id: string | null;
      // F-10 / T-3.4: true when the draft came from the deterministic mock
      // assembler (no LLM key). The panel surfaces an honest banner.
      mock?: boolean;
    }>('/ai/draft-workflow', { method: 'POST', body }),

  aiExplainValidation: (body: { nodes: unknown[]; edges: unknown[]; metadata?: Record<string, unknown> }) =>
    call<{ raw_errors: Array<Record<string, unknown>>; explanation: string; suggested_fixes: string[]; fallback: boolean }>(
      '/ai/explain-validation', { method: 'POST', body }
    ),

  // AI Builder Copilot v3
  aiDraftWorkflowV3: (body: { session_id?: string; message: string; workflow_id?: string; template_id?: string }) =>
    call<{
      session_id: string;
      reply: string;
      revised_dsl: Record<string, unknown> | null;
      graph_dsl: { nodes: unknown[]; edges: unknown[] } | null;
      citations: Array<{ chunk_id: string; text: string; score: number; source: string }>;
      validation: { valid: boolean; errors: string[] } | null;
      cycle_count: number;
      // F-10 / T-3.4: backend ran the deterministic mock assembler (no LLM key) —
      // the panel shows an honest "auto-reply (AI not configured)" banner.
      mock?: boolean;
    }>('/ai/draft-workflow-v3', { method: 'POST', body }),

  aiExplainStep: (body: { step: Record<string, unknown>; workflow_context?: Record<string, unknown> }) =>
    call<{ explanation: string; citations: Array<{ chunk_id: string; text: string; score: number; source: string }> }>(
      '/ai/explain-step', { method: 'POST', body }
    ),

  aiValidateDSLPreSave: (body: { dsl: Record<string, unknown> }) =>
    call<{ valid: boolean; issues: Array<{ severity: string; message: string; fix: string; path: string }> }>(
      '/ai/validate-dsl-pre-save', { method: 'POST', body }
    ),

  aiTestRunSynthetic: (body: { dsl: Record<string, unknown> }) =>
    call<{ synthetic_input: Record<string, unknown>; steps_executed: number; outputs_per_step: Record<string, unknown>; success: boolean; duration_ms: number }>(
      '/ai/test-run-synthetic', { method: 'POST', body }
    ),

  aiSuggestSchedule: (body: { workflow: Record<string, unknown> }) =>
    call<{ cron: string; retry: Record<string, unknown>; rationale: string; citations: Array<{ chunk_id: string; text: string; score: number; source: string }> }>(
      '/ai/suggest-schedule', { method: 'POST', body }
    ),
};
