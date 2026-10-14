// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).

import { call } from './_client';
import type { Agent, AgentTypeProposal, AgentTypeProposalDetail, Archetype, BuilderKinds, Capability, OrgChartDept, ToolDescriptor } from '@/types/api';

export const agentsApi = {

  // Builder palette kinds SoT (sot-closeout A1). GET /builder/kinds returns
  // {op_kinds, ac_kinds, step_types} read from the agent-spec validator's own
  // definitions (any authed caller). The FE builder palette consumes this instead
  // of hardcoding the lists; the hardcoded arrays survive only as a fallback.
  getBuilderKinds: () => call<BuilderKinds>("/builder/kinds"),

  // Agent types (Builder config schema)
  getArchetypes: () => call<Archetype[]>('/archetypes'),

  // Agent org-chart (Nhân sự Agent): Phòng → Tổ → Nhân viên.
  getOrgChart: () => call<OrgChartDept[]>('/org-chart'),
  getAgentTypeConfigSchema: (type: string) => call<Record<string, unknown>>('/archetypes/' + encodeURIComponent(type) + '/config-schema'),

  // MCP tool catalog (authoring-loop R-A4 — tool picker). GET /v1/tools returns
  // {tools, count}; we surface the descriptor list.
  listTools: async (): Promise<ToolDescriptor[]> => {
    const res = await call<{ tools: ToolDescriptor[]; count: number }>('/v1/tools');
    return res.tools ?? [];
  },

  // Read-only GLOBAL capability catalog. GET /capabilities is open to any authed
  // caller (the admin-gated /admin/capabilities shares the same BE read logic), so
  // a non-admin proposing a new agent type can see the existing capability
  // vocabulary. Returns the {name, description, risk_level} list directly.
  listCapabilities: () => call<Capability[]>('/capabilities'),

  // Agent-type proposals review queue (authoring-loop R-B4).
  listAgentTypeProposals: (status?: string) =>
    call<AgentTypeProposal[]>('/agent-type-proposals' + (status ? `?status=${encodeURIComponent(status)}` : '')),
  proposeAgentType: (body: { proposed_id: string; reason: string; suggested_config_schema: Record<string, unknown> }) =>
    call<AgentTypeProposal>('/agent-type-proposals', { method: 'POST', body }),
  approveAgentTypeProposal: (id: string) =>
    call<AgentTypeProposal>(`/agent-type-proposals/${encodeURIComponent(id)}/approve`, { method: 'POST' }),
  rejectAgentTypeProposal: (id: string, reason: string) =>
    call<AgentTypeProposal>(`/agent-type-proposals/${encodeURIComponent(id)}/reject`, { method: 'POST', body: { reason } }),
  // Reviewer diff view: proposal + existing archetype it would supersede.
  getAgentTypeProposal: (id: string) =>
    call<AgentTypeProposalDetail>(`/agent-type-proposals/${encodeURIComponent(id)}`),
  // Owner-edit a pending proposal (reason + config schema only; proposed_id immutable).
  editAgentTypeProposal: (id: string, body: { reason?: string; suggested_config_schema?: Record<string, unknown> }) =>
    call<AgentTypeProposal>(`/agent-type-proposals/${encodeURIComponent(id)}`, { method: 'PATCH', body }),
  // Owner-withdraw a pending proposal.
  withdrawAgentTypeProposal: (id: string) =>
    call<AgentTypeProposal>(`/agent-type-proposals/${encodeURIComponent(id)}/withdraw`, { method: 'POST' }),
  getAgents: () => call<Agent[]>("/agents"),
  getAgent: (id: string) => call<Agent>('/agents/' + id),
  createAgent: (body: { display_name: string; archetype?: string; description?: string; config?: Record<string, unknown>; config_json?: Record<string, unknown>; risk_level?: string }) => call<{ agent_id: string; display_name: string; status: string }>('/agents', { method: 'POST', body }),
  updateAgent: (id: string, body: Partial<Agent>) => call<Agent>('/agents/' + id, { method: 'PUT', body }),
  updateAgentConfig: (id: string, config: Record<string, unknown>) => call<unknown>('/agents/' + id + '/config', { method: 'PUT', body: { config } }),
  deleteAgent: (id: string) => call<unknown>('/agents/' + id, { method: 'DELETE' }),
};
