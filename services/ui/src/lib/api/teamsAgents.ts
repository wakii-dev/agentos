// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).

import { call, qs } from './_client';
import type { AgentSpec } from '@/types/agent-spec';

// ── Live-capability registry (model A capability picker) ─────────────────────
// Mirrors GET /v1/teams/fetch/live-capabilities (docs/_handoff/fetch-source-be.md).
// snake_case throughout — the field names are sent straight back under
// setFetchSource config (access_method + params). NO camelCase remap (the BE drops
// unknown keys), so the FE keeps the exact param `name`s the registry declares.

/** One declared parameter of a live capability. `item_fields` is present ONLY when
 *  `type === 'array'` — render a repeatable sub-form, one row per item. */
export interface LiveCapabilityParam {
  name: string;
  /** 'string' | 'number' | 'date' | 'boolean' | 'array' */
  type: string;
  label: string;
  required: boolean;
  placeholder: string;
  /** Sub-fields for an array param (each a scalar field). */
  item_fields?: LiveCapabilityParam[];
}

/** A registered live source the user can pick + configure (the dropdown row). */
export interface LiveCapability {
  /** == access_method — the dropdown value sent under config.access_method. */
  id: string;
  access_method: string;
  label: string;
  description: string;
  params: LiveCapabilityParam[];
  /** true ⇒ the FE must surface the "bind a login session" affordance. */
  needs_session: boolean;
  /** e.g. "fetch.cqt" when needs_session; null otherwise. */
  session_role: string | null;
}

/** One report renderer exposed by the runtime capability registry. */
export interface ReportFormatCapability {
  id: string;
  label_vi: string;
  label_en: string;
  channels: string[];
  extensions: string[];
  /** True when report delivery preserves the source object instead of rendering it. */
  passthrough?: boolean;
  /** True when the filename suffix is owned by the source artifact. */
  extension_locked?: boolean;
}

// ── Agent reuse (spec teams-new-agent-reuse) ─────────────────────────────────
// Mirrors GET /v1/teams/reuse/agents — previously-built agents (from activated
// workflows) the user can reuse at the Đề xuất step, filtered by archetype.

/** One reuse candidate the "Dùng agent có sẵn" dropdown renders. `agent_spec` is the
 *  full executable spec fed into updateAgentSpec to REPLACE the target slot. */
export interface ReusableAgent {
  /** Stable candidate id: `<workflow_id>::<agent_id>`. */
  reuse_id: string;
  display_name: string;
  archetype: string;
  mission: string;
  source_workflow: { id: string; name: string };
  op_count: number;
  /** true ⇒ the source agent carries a taught recording (no re-record needed). */
  has_recording: boolean;
  recording_id: string | null;
  agent_spec: AgentSpec;
}

export const teamsAgentsApi = {
  // Agent-fidelity spec edit (Builder "Agent Spec" tab). PATCH validates via
  // validate_agent_spec → 422 {error:"INVALID_SPEC", errors:[...]} on invalid.
  getAgentSpec: async (sessionId: string, agentId: string): Promise<AgentSpec> => {
    const res = await call<{ ok: boolean; data: { spec: AgentSpec; version?: number } }>(`/v1/teams/${sessionId}/agents/${encodeURIComponent(agentId)}/spec`, { method: 'GET' });
    return res.data.spec;
  },
  updateAgentSpec: async (sessionId: string, agentId: string, spec: AgentSpec): Promise<{ spec: AgentSpec; version: number }> => {
    const res = await call<{ ok: boolean; data: { spec: AgentSpec; version: number } }>(`/v1/teams/${sessionId}/agents/${encodeURIComponent(agentId)}/spec`, { method: 'PATCH', body: { spec } });
    return res.data;
  },
  // List previously-built agents (activated workflows) reusable at the Đề xuất step,
  // filtered by archetype. Reuse APPLIES by feeding a candidate's agent_spec into
  // updateAgentSpec above (whole-spec replace of the target slot). scope is env-config'd
  // server-side; an empty list also means the feature is disabled/kill-switched.
  listReusableAgents: async (archetype: string, q?: string): Promise<{ enabled: boolean; scope: string; agents: ReusableAgent[] }> => {
    const res = await call<{ ok: boolean; data: { enabled: boolean; scope: string; agents: ReusableAgent[] } }>(
      `/v1/teams/reuse/agents${qs({ archetype, q })}`, { method: 'GET' });
    return res.data ?? { enabled: true, scope: 'tenant', agents: [] };
  },

  // Directly switch a fetch op's data source (recording/live/upload/api) — the
  // non-LLM dropdown path. The backend rewrites the op's params into the canonical
  // shape + persists via the same validated whole-spec edit.
  setFetchSource: async (sessionId: string, agentId: string, opId: string, source: string, config?: Record<string, unknown>): Promise<{ spec: AgentSpec; version: number }> => {
    // `config` (api request/auth NON-secret config) is folded into the same PATCH for
    // source=api (the secret VALUE goes via setFetchSecret → vault, never here).
    const res = await call<{ ok: boolean; data: { spec: AgentSpec; version: number } }>(
      `/v1/teams/${sessionId}/agents/${encodeURIComponent(agentId)}/operations/${encodeURIComponent(opId)}/fetch-source`,
      { method: 'PATCH', body: config ? { source, config } : { source } });
    return res.data;
  },

  // The LIVE-source registry (model A capability picker). GET is global (no session_id;
  // the 2-segment path cannot collide with GET /v1/teams/{session_id}). Returns the
  // capability list the LiveSourceConfig dropdown renders; each capability's `params`
  // drive the dynamic param form, and `id` (== access_method) is sent back under
  // setFetchSource(source='live', { access_method, params }).
  listLiveCapabilities: async (): Promise<{ capabilities: LiveCapability[] }> => {
    const res = await call<{ ok: boolean; data: { capabilities: LiveCapability[] } }>(
      '/v1/teams/fetch/live-capabilities', { method: 'GET' });
    return res.data ?? { capabilities: [] };
  },

  /** Runtime-owned report formats. This is the single source for output dropdowns and
   * unsupported-format validation; the UI must never mirror the registry in a constant. */
  listReportFormats: async (): Promise<{ formats: ReportFormatCapability[] }> => {
    const res = await call<{ ok: boolean; data: { formats: ReportFormatCapability[] } }>(
      '/v1/teams/report/formats', { method: 'GET' });
    return res.data ?? { formats: [] };
  },

  // Store an API credential SECRET in the encrypted vault → returns a secret_ref. The
  // secret value is sent once and NEVER returned/persisted in the spec (only the ref).
  setFetchSecret: async (sessionId: string, agentId: string, opId: string, kind: string, secret: string): Promise<{ secret_ref: string }> => {
    const res = await call<{ ok: boolean; data: { secret_ref: string } }>(
      `/v1/teams/${sessionId}/agents/${encodeURIComponent(agentId)}/operations/${encodeURIComponent(opId)}/fetch-secret`,
      { method: 'POST', body: { kind, secret } });
    return res.data;
  },
};
