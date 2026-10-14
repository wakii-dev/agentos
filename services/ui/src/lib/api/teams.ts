// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).

import { BASE, call, qs, token, type PageParams } from './_client';
import type { Paginated, ProposedNewType, SpecEditApproveResult, SpecEditResult, WorkflowSchedule } from '@/types/api';
import type { AgentSpec } from '@/types/agent-spec';
import { mapTeamDetailTrial, trialRunRequestBody, type TrialRunWireEnvelope, type TrialWireResult, type TrialWireStatus } from '@/lib/trialApi';
import { fetchEventSource } from '@microsoft/fetch-event-source';
import type { AgentInputColumnItem, TeamContractValidation } from './intakeTypes';

export const TeamStatus = {
  Draft: 'draft',
  Activated: 'activated',
  Deactivated: 'deactivated',
} as const;
export type TeamStatus = typeof TeamStatus[keyof typeof TeamStatus];

// Async analyze (R-1): a SEPARATE lifecycle from the durable draft `status`.
// A fresh/re-analyze sets `analyzing` while the LLM runs in the background, then
// `analyzed` (result ready) or `failed` (carries analysis_error). The FE waits on
// the SSE event (or a deadline safety-net). Does NOT disturb TeamStatus.
export const AnalyzeStatus = {
  Analyzing: 'analyzing',
  Analyzed: 'analyzed',
  Failed: 'failed',
} as const;
export type AnalyzeStatus = typeof AnalyzeStatus[keyof typeof AnalyzeStatus];

// teams-unified-flow R-13: the funnel dimension is the KIND of input the user
// seeded step 1 with — a typed NL description ('text'), an uploaded source
// ('upload'), or both. This replaces the retired conversational-vs-wizard
// entry-mode fork (R-01). FE-only (telemetry tag), never persisted on the session.
export const TeamInputType = {
  Text: 'text',
  Upload: 'upload',
  Both: 'both',
} as const;
export type TeamInputType = typeof TeamInputType[keyof typeof TeamInputType];

// ── Interactive orchestration editor graph-op contract ───────────────────────
// The deterministic directive-engine operations the editor POSTs to
// /v1/teams/{id}/graph/operations. Discriminated by `type` so callers build
// well-formed ops; the backend ignores unknown shapes. Kept loose on the extra
// fields (the engine only reads the ones it needs per op type).
export interface GraphPosition { x: number; y: number }
export interface ExecutableGraphOperation {
  id: string;
  kind: string;
  params: Record<string, unknown>;
  input_ref?: string | string[];
  source_br?: string[];
}
export type GraphOperation =
  | { type: 'set_position'; agent_id: string; x: number; y: number }
  | { type: 'add_edge'; source: string; target: string }
  | { type: 'remove_edge'; id?: string; source?: string; target?: string }
  | { type: 'add_agent'; agent: { name?: string; id?: string; archetype?: string; position?: GraphPosition; needs_spec?: boolean; config?: Record<string, unknown>; operation?: ExecutableGraphOperation; input_refs?: string[] }; insert_after?: string }
  | { type: 'remove_agent'; agent_id: string; reconnect?: boolean };

// Full graph node as carried in current_graph (position + type are load-bearing
// for the editor — they MUST round-trip, unlike the lossy reducer GraphData).
export interface GraphFullNode {
  id: string;
  type?: string;
  position?: GraphPosition;
  parallel_group?: string;
  data?: { label?: string; title?: string; stepType?: string; mission?: string; needs_spec?: boolean; config?: Record<string, unknown> };
}
export interface GraphFullEdge { id?: string; source: string; target: string }
export interface GraphOperationResult {
  applied: Array<{ type: string; before: unknown; after: unknown }>;
  current_graph: { nodes: GraphFullNode[]; edges: GraphFullEdge[]; parallel_groups?: string[][] };
}

/** Normalize the backend's raw analysis blob into the UI's analysis shape.
 * Shared by teamFromRequirement (fresh) and teamGet (resume) so a resumed
 * draft renders identically to a freshly-analyzed one. */
function mapTeamAnalysis(a: Record<string, unknown> | null | undefined) {
  const src = a || {};
  // `confidence` is now the GROUNDED headline (backend points it at the
  // structure-derived score, not the LLM self-report). Carry `grounded_confidence`
  // + `llm_self_confidence` through so the badge can prefer the grounded number and
  // an audit view can still see the demoted model gut-feel.
  const groundedConfidence =
    typeof src.grounded_confidence === 'number' ? (src.grounded_confidence as number) : undefined;
  const llmSelfConfidence =
    typeof src.llm_self_confidence === 'number' ? (src.llm_self_confidence as number) : undefined;
  return {
    confidence: (src.confidence as number) || 0,
    grounded_confidence: groundedConfidence,
    llm_self_confidence: llmSelfConfidence,
    domain: (src.domain_detected as string) || (src.domain as string) || 'unknown',
    requirements: (src.business_rules as Array<{ condition?: string; action?: string }>)?.map(
      (r) => `${r.condition || ''} → ${r.action || ''}`.trim()
    ) || [],
    suggested_agents: (src.suggested_agents as string[]) || [],
    clarification_needed: (src.clarification_needed as string[]) || [],
    summary: (src.summary as string) || '',
    data_sources: (src.data_sources as Array<{ name: string; description: string }>) || [],
    human_gates: (src.human_gates as Array<{ role: string; required_action: string }>) || [],
    required_sessions: (src.required_sessions as Array<{ source_system: string; display_name: string; login_url?: string | null; matched: boolean; suggest_add?: boolean }>) || undefined,
  };
}

export const teamsApi = {

  // Team Creation (AI-Native Workflow) — see GraphOperation / GraphOperationResult
  // (exported below this object) for the interactive-editor graph-op contract.
  // sessionId (optional): re-analyze IN PLACE on an existing OWNED session row
  // (overwrites that session's analysis, reuses the same session_id) instead of
  // minting a new session that orphans the prior proposal/graph/trial. The backend
  // owner-checks the id — a client cannot re-target an arbitrary session.
  // R-2 (Issue 2): `file` is OPTIONAL. The BE now accepts a typed description with
  // no file (UploadFile | None = File(default=None)); we only append the file part
  // when one is present so the multipart body carries no empty file field.
  // teams-unified-flow R-01: the entry-mode fork is gone — /teams/new is ONE flow,
  // so the create form carries no mode (no door to persist).
  teamFromRequirement: async (file: File | null, description: string, name: string, sessionId?: string) => {
    const fd = new FormData();
    if (file) fd.append('file', file);
    fd.append('description', description);
    fd.append('name', name);
    if (sessionId) fd.append('session_id', sessionId);
    // Hybrid async analyze (R-1): the POST waits a short budget for a FAST analyze
    // to settle. A quick doc returns status="analyzed" WITH `analysis` inline (old
    // path — dispatch immediately). A slow BRD returns status="analyzing" with no
    // analysis → the caller waits for the `phase_complete{analysis}` SSE event (or
    // `analysis_failed`) and hydrates via teamGet. The request always returns well
    // under the upstream LB timeout that caused "Lỗi máy chủ".
    const res = await call<{ ok: boolean; data: { session_id: string; name?: string; analyze_status?: AnalyzeStatus; analysis?: Record<string, unknown>; intake_structured_enabled?: boolean } }>('/v1/teams/from-requirement', { method: 'POST', body: fd });
    return {
      session_id: res.data.session_id,
      analyzeStatus: res.data.analyze_status || AnalyzeStatus.Analyzing,
      analysis: res.data.analysis ? mapTeamAnalysis(res.data.analysis) : null,
      intake_structured_enabled: !!res.data.intake_structured_enabled,
    };
  },
  teamPropose: async (sessionId: string) => {
    // The /propose response embeds an executable `agent_spec` per agent (routes_teams.py
    // injects it after generate_agent_specs). Keep it on the agent so the proposal card
    // can render the concrete "Thao tác" (operations) list without a second fetch (R-6).
    const res = await call<{ ok: boolean; data: { agents: Array<{ id: string; name: string; archetype: string; mission: string; config_draft: Record<string, unknown>; agent_spec?: AgentSpec }>; new_types_needed: ProposedNewType[]; orchestration: { edges: Array<{ source: string; target: string }>; parallel_groups?: string[][] } } }>(`/v1/teams/${sessionId}/propose`, { method: 'POST' });
    const d = res.data;
    // Build nodes from agents since API only returns edges + parallel_groups
    const parallelSet = new Set((d.orchestration.parallel_groups || []).flat());
    const nodes = d.agents.map((a) => ({
      id: a.id,
      label: a.name,
      parallel_group: parallelSet.has(a.id) ? 'parallel' : undefined,
    }));
    return {
      agents: d.agents,
      new_types_needed: d.new_types_needed,
      orchestration: { nodes, edges: d.orchestration.edges, parallel_groups: d.orchestration.parallel_groups },
    };
  },
  teamActivityConfig: async (sessionId: string, agentId: string, config: Record<string, unknown>) => {
    const res = await call<{ ok: boolean; data: { agent_id: string; config: Record<string, unknown> } }>(
      `/v1/teams/${sessionId}/activities/${agentId}/config`,
      { method: 'PATCH', body: { config } },
    );
    return res.data;
  },
  teamDirective: async (sessionId: string, body: { directive: string; scope?: string; agent_id?: string }) => {
    const res = await call<{ ok: boolean; data: { directive_id: string; interpretation: string; operations: unknown[]; changes: Array<{ type: string; description: string }>; preview_graph: { nodes: unknown[]; edges: unknown[] }; validation_errors: string[]; suggestions: string[]; clarification_needed: string | null } }>(`/v1/teams/${sessionId}/directive`, { method: 'POST', body });
    return res.data;
  },
  teamRefine: async (sessionId: string, message: string) => {
    const res = await call<{ ok: boolean; data: { analysis: Record<string, unknown>; reply: string } }>(`/v1/teams/${sessionId}/refine`, { method: 'POST', body: { message } });
    // Normalise through the shared mapper (same shape as teamGet) so callers get a
    // typed analysis without an `as` cast.
    return { analysis: mapTeamAnalysis(res.data.analysis), reply: res.data.reply };
  },
  // AI-native chat (spec teams-new-ai-native-redesign R-01/02/03). Streams ONE
  // turn over POST SSE (token-by-token reply + tool_call/draft_updated events).
  // Returns an abort() fn. A chat turn is single-flight + non-retrying: any
  // transport error terminates the turn via onError (we never auto-reconnect a
  // half-streamed reply). Token streams on THIS response, never the sse_bus.
  teamChatStream: (
    sessionId: string,
    message: string,
    handlers: {
      onDelta?: (text: string) => void;
      onToolCall?: (name: string, summaryVi: string) => void;
      onDraftUpdated?: (fields: string[], version: number) => void;
      // W2.5 T-2.5.1: the conversational-mode interview turn. The AI called the
      // ask_user tool — the stream emits ONE question (with optional choice chips)
      // and the agent turn ENDS waiting. The user's reply is sent as the NEXT POST
      // /chat message (a normal turn). Terminal, like onDone/onError.
      onAskUser?: (d: { question: string; options: string[]; turn_id: string }) => void;
      onDone?: (d: { reply: string; analysis_changed: boolean; suggested_replies: string[]; clarifying_questions: string[]; mock: boolean; turn_id: string }) => void;
      onError?: (messageVi: string) => void;
    },
  ): (() => void) => {
    const ctrl = new AbortController();
    let settled = false; // a done/error frame (or our abort) ended the turn
    const tok = token() ?? '';
    fetchEventSource(`${BASE}/v1/teams/${encodeURIComponent(sessionId)}/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${tok}` },
      body: JSON.stringify({ message }),
      signal: ctrl.signal,
      openWhenHidden: true,
      onopen: async (res) => {
        if (res.ok && (res.headers.get('content-type') ?? '').includes('text/event-stream')) return;
        // Non-stream response (429 rate-limit, 4xx/5xx) — surface the body detail.
        let detail = `HTTP ${res.status}`;
        try { const j = await res.json() as { detail?: string; error?: string }; detail = j.detail ?? j.error ?? detail; } catch { /* keep status */ }
        throw new Error(detail);
      },
      onmessage: (ev) => {
        let data: Record<string, unknown> = {};
        try { data = ev.data ? JSON.parse(ev.data) as Record<string, unknown> : {}; } catch { /* tolerate a torn frame */ }
        switch (ev.event) {
          case 'delta': handlers.onDelta?.(String(data.text ?? '')); break;
          case 'tool_call': handlers.onToolCall?.(String(data.name ?? ''), String(data.summary_vi ?? '')); break;
          case 'draft_updated': handlers.onDraftUpdated?.((data.fields as string[]) ?? [], Number(data.version ?? 0)); break;
          case 'ask_user':
            // The interview question ends the turn (the AI waits for the reply,
            // which arrives as the next POST /chat message). Terminal frame.
            settled = true;
            handlers.onAskUser?.({
              question: String(data.question ?? ''),
              options: Array.isArray(data.options) ? (data.options as unknown[]).map(String) : [],
              turn_id: String(data.turn_id ?? ''),
            });
            ctrl.abort();
            break;
          case 'done':
            settled = true;
            handlers.onDone?.({
              reply: String(data.reply ?? ''),
              analysis_changed: Boolean(data.analysis_changed),
              suggested_replies: (data.suggested_replies as string[]) ?? [],
              clarifying_questions: (data.clarifying_questions as string[]) ?? [],
              mock: Boolean(data.mock),
              turn_id: String(data.turn_id ?? ''),
            });
            ctrl.abort();
            break;
          case 'error':
            settled = true;
            handlers.onError?.(String(data.message_vi ?? data.error ?? 'Đã xảy ra lỗi.'));
            ctrl.abort();
            break;
        }
      },
      onerror: (err) => {
        if (settled) throw err; // normal termination (our abort) — stop, don't surface
        settled = true;
        handlers.onError?.(err instanceof Error ? err.message : 'Mất kết nối máy chủ.');
        throw err; // do NOT retry a chat turn
      },
    }).catch(() => { /* terminal: already surfaced via onError */ });
    return () => { settled = true; ctrl.abort(); };
  },
  teamChatUndo: async (sessionId: string, turnId: string) => {
    const res = await call<{ ok: boolean; analysis: Record<string, unknown> }>(`/v1/teams/${sessionId}/chat/undo`, { method: 'POST', body: { turn_id: turnId } });
    return { analysis: mapTeamAnalysis(res.analysis) };
  },
  teamDirectiveApprove: async (sessionId: string, directiveId?: string) => {
    const res = await call<{ ok: boolean; data: { applied: boolean; current_graph: { nodes: unknown[]; edges: unknown[] } } }>(`/v1/teams/${sessionId}/directive/approve`, { method: 'POST', body: { directive_id: directiveId } });
    return { status: 'applied', graph: res.data.current_graph };
  },
  teamDirectiveUndo: async (sessionId: string, directiveId?: string) => {
    const res = await call<{ ok: boolean; data: { reverted: boolean; current_graph: { nodes: unknown[]; edges: unknown[] } } }>(`/v1/teams/${sessionId}/directive/undo`, { method: 'POST', body: { directive_id: directiveId } });
    return { status: 'reverted', graph: res.data.current_graph };
  },
  // Interactive orchestration editor: single-shot deterministic graph edit
  // (set_position / add_edge / remove_edge / add_agent / remove_agent). No LLM —
  // the backend applies → validates → persists in one pass. On an invalid result
  // (e.g. an edge closing a cycle) it throws ApiError(422) whose body is the typed
  // {error:'GRAPH_INVALID', validation_errors} shape (see GraphOperationError),
  // so the editor can revert local state + surface validation_errors inline.
  teamGraphOperations: async (sessionId: string, operations: GraphOperation[]): Promise<GraphOperationResult> => {
    const res = await call<{ ok: boolean; data: GraphOperationResult }>(`/v1/teams/${sessionId}/graph/operations`, { method: 'POST', body: { operations } });
    return res.data;
  },
  // Spec-scoped agent edit via whole-spec re-proposal (returns a FeedbackState + diff,
  // never a silent no-op). spec: llm-agent-edit-spec-reproposal.
  teamSpecEdit: async (sessionId: string, agentId: string, directive: string): Promise<SpecEditResult> => {
    const res = await call<{ ok: boolean; data: SpecEditResult }>(`/v1/teams/${sessionId}/directive`, { method: 'POST', body: { directive, scope: 'spec', agent_id: agentId } });
    return res.data;
  },
  teamSpecEditApprove: async (sessionId: string, directiveId: string): Promise<SpecEditApproveResult> => {
    const res = await call<{ ok: boolean; data: SpecEditApproveResult }>(`/v1/teams/${sessionId}/directive/approve`, { method: 'POST', body: { directive_id: directiveId } });
    return res.data;
  },
  // R-13: `mode` selects the trial lane — 'sample' (Mode A, fetch-free logic check)
  // or 'real' (Mode B, real recording replay end-to-end). MUST be sent in the body:
  // the backend defaults an absent mode to 'sample', so omitting it would silently run
  // Mode A while the UI believes it ran the real flow (a false green). Payload type +
  // body shape: `lib/trialApi`; `data` is returned VERBATIM (absent stays absent).
  teamTrial: async (sessionId: string, mode: 'sample' | 'real' = 'sample') => {
    const res = await call<TrialRunWireEnvelope>(`/v1/teams/${sessionId}/trial`, { method: 'POST', body: trialRunRequestBody(mode) });
    return res.data;
  },
  // R-04: run the front-door CONTRACT VALIDATOR for the current team WITHOUT activating —
  // returns the SAME issue set the activate gate enforces (incl. the hard codes
  // COLUMN_NOT_IN_SAMPLE / NEEDS_SAMPLE_PREFLIGHT / GRAPH_INVALID / UNDECLARED_SESSION).
  // Read-only (no mutation / no run). The activate UI calls this to surface blocking
  // issues in the readiness checklist + disable the activate button, so the checklist +
  // button stay in lock-step with the gate (no "click → 422 surprise").
  teamValidate: async (sessionId: string): Promise<TeamContractValidation> => {
    const res = await call<{ ok: boolean; data: TeamContractValidation }>(`/v1/teams/${sessionId}/validate`, { method: 'POST' });
    return res.data;
  },
  teamActivate: async (sessionId: string, body: { schedule?: string; schedule_mode?: 'auto' | 'manual'; department_scope?: string[]; notify_on?: string[]; supervisor?: string; workflow_name?: string }) => {
    const res = await call<{ ok: boolean; data: { workflow_id: string; status: string; next_run?: string | null; schedule_mode?: string } }>(`/v1/teams/${sessionId}/activate`, { method: 'POST', body });
    return res.data;
  },
  // Update an activated workflow's schedule after the fact (step-5 success card
  // "Chỉnh sửa lịch chạy"). `schedule` is the NATURAL-LANGUAGE string — the BACKEND
  // parses it via parse_schedule to derive the cron (the client must NOT compute
  // cron). On a mode switch the backend pauses/recreates the Temporal schedule
  // best-effort. Returns the updated schedule summary incl. schedule_mode.
  teamUpdateWorkflowSchedule: async (
    workflowId: string,
    body: { schedule_mode: 'auto' | 'manual'; schedule?: string; default_inputs?: Record<string, unknown> },
  ) => {
    const res = await call<WorkflowSchedule & { schedule_mode?: 'auto' | 'manual'; next_run?: string | null }>(
      `/workflows/${encodeURIComponent(workflowId)}/schedule`,
      { method: 'PUT', body },
    );
    return res;
  },
  // Drafts: per-user list, detail (rehydrate), meta update, delete.
  // Phase-1 server pagination: the BE wraps the page as {ok, data, page,
  // page_size, total}. We preserve the `.data` unwrap (returning the items array)
  // BUT also surface page/page_size/total as a Paginated<draft> so the page can
  // render a pager. `.items` === the unwrapped `data`.
  teamList: async (params: PageParams = {}): Promise<Paginated<{ session_id: string; name: string | null; phase: string; status: TeamStatus; agent_count: number; updated_at: string | null }>> => {
    const res = await call<{ ok: boolean; data: Array<{ session_id: string; name: string | null; phase: string; status: TeamStatus; agent_count: number; updated_at: string | null }>; page: number; page_size: number; total: number }>(`/v1/teams${qs(params)}`, { method: 'GET' });
    return { items: res.data, page: res.page, page_size: res.page_size, total: res.total };
  },
  teamGet: async (sessionId: string) => {
    const res = await call<{ ok: boolean; data: { session_id: string; name: string | null; phase: string; status: TeamStatus; analyze_status?: AnalyzeStatus | null; analysis_error?: { code?: string; message_vi?: string } | null; analysis_error_canonical?: unknown; analysis: Record<string, unknown> | null; rule_coverage?: { status: 'covered' | 'uncovered' | 'ambiguous'; covered: string[]; uncovered: string[]; ambiguous: string[] }; team_proposal: { agents?: Array<{ id: string; name: string; archetype: string; mission: string; config_draft: Record<string, unknown>; needs_spec?: boolean; agent_spec?: AgentSpec }> } | null; current_graph: { nodes?: Array<{ id: string; label?: string; type?: string; position?: { x: number; y: number }; parallel_group?: string; data?: { label?: string; title?: string; stepType?: string; needs_spec?: boolean } }>; edges?: Array<{ source: string; target: string }>; parallel_groups?: string[][] } | null; activation: { workflow_id?: string; next_run?: string; schedule_mode?: string } | null; trial_results?: TrialWireResult[]; trial_status?: TrialWireStatus; publish_gate_enabled?: boolean; intake_structured_enabled?: boolean; form_draft?: { schedule?: string; scheduleMode?: 'auto' | 'manual'; departments?: string; notifyOn?: string[]; supervisor?: string; workflow_name?: string }; chat_history?: Array<{ role: 'user' | 'assistant' | 'tool'; content: string; ts: string; phase: string; turn_id: string }>; agent_input_columns?: Record<string, Array<{ column: string; producing_agent_id: string; producing_agent_name: string; op_kind: string }>> } }>(`/v1/teams/${sessionId}`, { method: 'GET' });
    const d = res.data;
    const g = d.current_graph || {};
    return {
      session_id: d.session_id,
      name: d.name,
      phase: d.phase,
      status: d.status,
      analyzeStatus: d.analyze_status ?? null,
      analysis_error: d.analysis_error ?? null,
      // TD-0044: raw canonical RFC-9457 problem for a FAILED background analyze. The wizard
      // builds an ApiError from it to render a persistent banner (trace id + resolution) on
      // resume of a failed draft — not only the transient toast.
      analysis_error_canonical: d.analysis_error_canonical ?? null,
      analysis: d.analysis ? mapTeamAnalysis(d.analysis) : null,
      ruleCoverage: d.rule_coverage ?? { status: 'covered', covered: [], uncovered: [], ambiguous: [] },
      agents: d.team_proposal?.agents || [],
      // Normalise heterogeneous current_graph node shapes (propose vs directive DSL)
      // to {id,label,type,position,parallel_group}. CARRY position + type: the
      // interactive editor persists positions in current_graph.nodes[].position, so
      // a resumed draft must reload them (else the diagram re-seeds + the user's
      // drags are lost). type drives node-kind styling. (R-3 editor persistence.)
      graph: {
        nodes: (g.nodes || []).map((n) => ({
          id: n.id,
          label: n.label ?? n.data?.label ?? n.data?.title ?? n.id,
          type: n.data?.stepType ?? n.type,
          position: n.position,
          needs_spec: n.data?.needs_spec,
          parallel_group: n.parallel_group,
        })),
        edges: (g.edges || []).map((e) => ({ source: e.source, target: e.target })),
        parallel_groups: g.parallel_groups || [],
      },
      // Carry schedule_mode so a resumed/reloaded draft activated in MANUAL mode
      // renders the correct success card (manual hint + mode) instead of falling
      // through to the default 'auto'. ActivationResult declares optional
      // schedule_mode and the success card reads it — no further FE change needed.
      activation: d.activation && d.activation.workflow_id
        ? { workflow_id: d.activation.workflow_id, next_run: d.activation.next_run, schedule_mode: d.activation.schedule_mode }
        : null,
      // Package 3A.4: trialResults / trialStatus / publishGateEnabled are mapped by
      // `lib/trialApi.mapTeamDetailTrial` — the ONE owner of the trial wire boundary.
      // Spread so key order, values and absent-vs-empty behaviour stay as they were.
      ...mapTeamDetailTrial(d),
      // Structured-intake ("Cổng vào") per-tenant flag (intake.structured). Read
      // from the session/bootstrap detail so the wizard mounts the IntakePanel ONLY
      // for flagged tenants; absent ⇒ false (the existing wizard is unchanged).
      intakeStructuredEnabled: !!d.intake_structured_enabled,
      formDraft: d.form_draft || {},
      // AI-native chat transcript (R-02) — render-ready ascending turns, tool
      // rows dropped (not user-facing). Seeds the ChatThread on resume/reload so
      // the conversation survives F5 instead of living only in component state.
      chatHistory: (d.chat_history || [])
        .filter((m) => m.role === 'user' || m.role === 'assistant')
        .map((m) => ({ role: m.role as 'user' | 'assistant', text: m.content, turnId: m.turn_id })),
      // spec intake-column-provenance-picker R-1/R-2: per-agent input columns with
      // provenance, keyed by agent_id. Each entry = [{column, producing_agent_id,
      // producing_agent_name, op_kind}]. The FE derives the live step-ordinal ("bước N")
      // itself from graph order so the label stays current on reorder without a re-fetch.
      // Absent (no graph/specs yet) → {}; missing column falls back to agentSpecColumns.
      agentInputColumns: (d.agent_input_columns || {}) as Record<string, AgentInputColumnItem[]>,
    };
  },

  teamUpdateMeta: async (sessionId: string, body: { name?: string; phase?: string; form_draft?: { schedule?: string; scheduleMode?: 'auto' | 'manual'; departments?: string; notifyOn?: string[]; supervisor?: string; workflow_name?: string }; domain?: string }) => {
    const res = await call<{ ok: boolean; data: Record<string, unknown> }>(`/v1/teams/${sessionId}`, { method: 'PATCH', body });
    return res.data;
  },

  // teams-unified-flow R-13: per-phase funnel telemetry. Best-effort, fire-and-forget —
  // the caller wraps it in `.catch()` so a telemetry failure NEVER blocks the wizard.
  // The BE records an audit/metrics row + increments the Prometheus counter
  // teams_phase_transitions_total{input_type,phase,event} (+ time-to-value
  // histogram). `event` is the funnel transition: 'enter' a phase, 'complete' it,
  // or 'drop' (leave without completing). Tagged with the step-1 input type
  // (text/upload/both) so time-to-value can be compared by how the draft was seeded.
  // `elapsed_seconds` (client-measured seconds since this mount first owned the
  // session) feeds the BE time-to-value histogram — optional, best-effort.
  teamTelemetry: async (
    sessionId: string,
    body: { input_type: TeamInputType; phase: string; event: 'enter' | 'complete' | 'drop'; elapsed_seconds?: number },
  ) => {
    const res = await call<{ ok: boolean }>(`/v1/teams/${sessionId}/telemetry`, { method: 'POST', body });
    return res;
  },
  teamDelete: async (sessionId: string) => {
    // Status-aware delete: an activated team is deactivated (workflow archived, row
    // stays) on the 1st call; a draft or already-deactivated team is hard-deleted.
    const res = await call<{ ok: boolean; data: {
      session_id: string;
      action: 'deleted' | 'deactivated';
      workflow_id?: string | null;
    } }>(`/v1/teams/${sessionId}`, { method: 'DELETE' });
    return res.data;
  },
};
