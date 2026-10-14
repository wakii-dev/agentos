// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).

import { call } from './_client';

export const recordingApi = {

  // Recordings (Agent Browser Recording — Stage 3)
  recordingStart: (agentId: string, body: { target_url: string; success_pattern?: string | null; session_ref?: string | null; team_session_id?: string | null }) =>
    call<{ recording_id: string; session_id: string; ws_url: string }>(`/v1/agents/${agentId}/recordings/start`, { method: 'POST', body }),
  // TD-0148: mint a SHORT-LIVED, resource-scoped ticket for the live-stream WS. The
  // bearer travels in the Authorization HEADER (not the URL); the FE then puts the
  // returned ticket in ?ticket= on the stream WS instead of the long-lived ?token= JWT.
  recordingStreamTicket: (agentId: string, recordingId: string) =>
    call<{ ticket: string; expires_in: number }>(`/v1/agents/${agentId}/recordings/${recordingId}/stream-ticket`, { method: 'POST' }),
  portalCatalog: () => call<Array<{ source_system: string; display_name: string; login_url: string; success_pattern?: string; entities?: string[] }>>("/portal-catalog"),
  // Portal catalog self-service add (spec portal-catalog-self-service). source_system is
  // OMITTED for add-new — the server derives a collision-safe slug from the login host
  // and returns it. A 409 PORTAL_HOST_CONFLICT (with the conflicting name in `detail`)
  // is thrown as an ApiError when the host is already catalogued.
  addPortal: (body: { display_name: string; login_url: string; success_pattern?: string | null; entities?: string[] }) =>
    call<{ ok: boolean; source_system: string }>("/portal-catalog", { method: "POST", body }),
  recordingStop: (agentId: string, recordingId: string) =>
    call<{ recording_id: string; version: number; step_count: number; status: string }>(`/v1/agents/${agentId}/recordings/${recordingId}/stop`, { method: 'POST' }),
  recordingDiscard: (agentId: string, recordingId: string) =>
    call<{ ok: boolean; recording_id: string; unbound: boolean }>(`/v1/agents/${agentId}/recordings/${recordingId}/discard`, { method: 'POST' }),
  recordingList: (agentId: string) =>
    call<Array<{ id: string; version: number; status: string; recorded_at: string; recorded_by: string; step_count: number }>>(`/v1/agents/${agentId}/recordings`),
  recordingGet: (agentId: string, recordingId: string) =>
    call<{ recording_id: string; agent_id: string; version: number; status: string; recorded_steps: Array<{ seq: number; action: string; selectors: Array<{ strategy: string; value: string }>; url?: string; value: string | null; timeout_seconds: number; dynamic: boolean; sensitive: boolean; description_auto: string; filename_pattern?: string }> }>(`/v1/agents/${agentId}/recordings/${recordingId}`),
  // Starts the replay as a BACKGROUND job. Returns {status:'running', invocation_id}
  // immediately (a slow legacy portal can take tens of minutes) — poll
  // recordingTestRunStatus until status !== 'running'. A stale-session check still
  // fails fast and returns {status:'failed', error} synchronously.
  recordingTestRun: (agentId: string, recordingId: string, body: { dynamic_params: Record<string, string>; session_id?: string | null }) =>
    call<{ status: string; invocation_id?: string; poll_url?: string; error?: string | null }>(`/v1/agents/${agentId}/recordings/${recordingId}/test-run`, { method: 'POST', body }),
  recordingTestRunStatus: (agentId: string, recordingId: string, invocationId?: string) =>
    call<{ status: string; invocation_id?: string; total_steps?: number; downloads: Array<Record<string, unknown>>; screenshots?: Array<Record<string, unknown>>; error: string | null; failed_step_seq: number | null; started_at?: string; finished_at?: string }>(`/v1/agents/${agentId}/recordings/${recordingId}/test-run/status${invocationId ? `?invocation_id=${encodeURIComponent(invocationId)}` : ''}`),
  recordingUpdate: (agentId: string, recordingId: string, body: { recorded_steps?: Array<Record<string, unknown>>; session_phase_end?: number | null }) =>
    call<{ ok: boolean; recording_id: string }>(`/v1/agents/${agentId}/recordings/${recordingId}`, { method: 'PUT', body }),
  recordingDetect: (agentId: string, recordingId: string) =>
    call<{ steps: Array<Record<string, unknown>>; suggestions: Array<{ seq: number; field: string; current: string | null; suggested: string; param: string; reason: string }> }>(`/v1/agents/${agentId}/recordings/${recordingId}/detect`, { method: 'POST' }),

  // Stage 2: Failure Recovery + Versioning
  recordingRerecord: (agentId: string, recordingId: string) =>
    call<{ recording_id: string; version: number; parent_recording_id: string }>(`/v1/agents/${agentId}/recordings/${recordingId}/rerecord`, { method: 'POST' }),
  recordingVersions: (agentId: string, recordingId: string) =>
    call<Array<{ id: string; version: number; status: string; recorded_at: string; recorded_by: string; parent_recording_id: string | null }>>(`/v1/agents/${agentId}/recordings/${recordingId}/versions`),
  recordingRollback: (agentId: string, recordingId: string) =>
    call<{ ok: boolean; recording_id: string; status: string }>(`/v1/agents/${agentId}/recordings/${recordingId}/rollback`, { method: 'POST' }),
  recordingDiff: (agentId: string, recordingId: string, compareToId: string) =>
    call<{ added: Array<Record<string, unknown>>; removed: Array<Record<string, unknown>>; changed: Array<{ seq: number; field: string; old: unknown; new: unknown }> }>(`/v1/agents/${agentId}/recordings/${recordingId}/diff?compare_to=${encodeURIComponent(compareToId)}`),

  // Stage 3: Human Tasks
  tasksPending: () => call<Array<{ id: string; task_type: string; title: string; description: string; input_fields: Array<{ name: string; label: string; type: string; required: boolean }>; status: string; agent_id: string; recording_id: string | null; step_seq: number | null; created_at: string; expires_at: string | null }>>('/v1/tasks/pending'),
  taskGet: (taskId: string) => call<{ id: string; task_type: string; title: string; description: string; input_fields: Array<{ name: string; label: string; type: string; required: boolean }>; status: string; response_data: Record<string, unknown> | null; agent_id: string; created_at: string; expires_at: string | null; completed_at: string | null }>(`/v1/tasks/${taskId}`),
  taskComplete: (taskId: string, responseData: Record<string, unknown>) => call<{ ok: boolean; task_id: string }>(`/v1/tasks/${taskId}/complete`, { method: 'POST', body: { response_data: responseData } }),
};
