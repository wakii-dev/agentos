// Platform administration, configuration, recording, and spec-edit API types.
// Re-exported by api.ts so existing consumers keep the same import path.

/** GET /me/identity — the identity provider auth is delegated to, and its real
 *  account-console URL. The Security panel links here instead of fabricating
 *  MFA/SSO/session statuses AgentOps does not expose. `account_url` is null in
 *  dev-auth (no external IdP). */
export interface IdentityInfo {
  provider: 'keycloak' | 'dev';
  account_url: string | null;
}

/** Department catalog entry (sot-closeout A1 — Department SoT). The `departments`
 *  table is the DB source of truth the FE reads for the TeamCreation dept picker +
 *  the Templates dept→domain filter. `domain` is the vertical link; `domain_filters`
 *  is the curated substring grouping used to match a template's domain to a dept.
 *  NOT a security boundary — catalog metadata only. */
export interface Department {
  slug: string;
  name: string;
  domain: string;
  domain_filters: string[];
  icon?: string;
  display_order?: number;
  enabled?: boolean;
  created_at?: string;
  updated_at?: string;
}

/** Builder palette kinds (sot-closeout A1 — `GET /builder/kinds`). The op/ac/step
 *  kinds are READ FROM the agent-spec validator's own definitions (SoT = the code
 *  validator), so the FE builder palette stops hardcoding them. */
export interface BuilderKinds {
  op_kinds: string[];
  ac_kinds: string[];
  step_types: string[];
  fetch_sources: string[];
}

export interface Policy {
  [key: string]: unknown;
}

/** Tenant registry entry (tenant-management-db-sot R-4). The DB is the source
 *  of truth for which tenants exist + their admin/brand metadata. NOT a
 *  security boundary — request→tenant binding stays the JWT `chain` claim. */
export interface TenantMeta {
  slug: string;
  display_name: string;
  sub_label: string;
  logo: string;
  brand_color: string;
  status: 'active' | 'inactive';
}

/** Partial patch body for `PUT /admin/tenants/{slug}`. */
export interface TenantUpdate {
  display_name?: string;
  sub_label?: string;
  logo?: string;
  brand_color?: string;
  status?: 'active' | 'inactive';
}

/** Body for `POST /admin/tenants`. */
export interface TenantCreate {
  slug: string;
  display_name: string;
  sub_label?: string;
  logo?: string;
  brand_color?: string;
}

/** One per-tenant feature flag with its effective value + source
 *  (admin-tenant-feature-flags R-4). `label`/`description` are i18n message ids;
 *  `source` ∈ {tenant|env|default} drives the source badge. */
export interface TenantFlag {
  key: string;
  label: string;
  description: string;
  enabled: boolean;
  source: 'tenant' | 'env' | 'default';
  /** config-sot P3 — risk marker. `live_action` flags gate a REAL, irreversible
   *  external side effect (e.g. a live tax-portal submission); the FE shows a
   *  prominent warning + extra confirmation before enabling. `null` otherwise. */
  risk?: 'live_action' | null;
  /** config-sot P3 — true iff a per-tenant override can weaken a PII/security
   *  control (e.g. disabling redaction). The FE surfaces a caution. */
  security_sensitive?: boolean;
}

/** Domain catalog entry (config-sot P1 — Domain SoT). The `domains` table is
 *  the source of truth for the FE domain/vertical enum. Catalog metadata only,
 *  NOT a security boundary (tenant binding stays the JWT `chain` claim). */
export interface DomainMeta {
  slug: string;
  name: string;
  vertical: string;
  owner_role: string;
  default_approver_role: string;
  status: 'active' | 'inactive';
  template_ids: string[];
  keywords: string[];
  updated_at?: string;
}

/** Body for `POST /admin/domains`. */
export interface DomainCreate {
  slug: string;
  name: string;
  vertical?: string;
  owner_role?: string;
  default_approver_role?: string;
  status?: 'active' | 'inactive';
  template_ids?: string[];
  keywords?: string[];
}

/** Partial patch body for `PUT /admin/domains/{slug}`. */
export interface DomainUpdate {
  name?: string;
  vertical?: string;
  owner_role?: string;
  default_approver_role?: string;
  status?: 'active' | 'inactive';
  template_ids?: string[];
  keywords?: string[];
}

/** Per-vertical NIST compliance profile (config-sot P1). Compliance-sensitive:
 *  every edit is audited AND versioned server-side. `extra` holds the long-tail
 *  per-vertical knobs (bias_check_required, max_ai_turns, csat_minimum…). */
export interface NistProfile {
  vertical?: string;
  name?: string;
  mandatory_controls: string[];
  delegation_max: string;
  confidence_threshold?: number | null;
  amount_threshold_vnd?: number | null;
  extra: Record<string, unknown>;
  version?: number | string;
  updated_by?: string;
  updated_at?: string;
}

/** Partial patch body for `PUT /admin/domains/{slug}/nist`. */
export interface NistUpdate {
  name?: string;
  mandatory_controls?: string[];
  delegation_max?: string;
  confidence_threshold?: number | null;
  amount_threshold_vnd?: number | null;
  extra?: Record<string, unknown>;
}

/** Per-domain×feature PII redaction policy (config-sot P1). PII-sensitive: every
 *  edit is audited AND versioned server-side. */
export interface RedactionPolicy {
  domain: string;
  feature: string;
  mask_identity: boolean;
  mask_sample_values: boolean;
  preserve_deidentified_amounts: boolean;
  extra: Record<string, unknown>;
  version?: number | string;
  updated_by?: string;
  updated_at?: string;
}

/** Partial patch body for `PUT /admin/domains/{slug}/redaction`. `feature` keys
 *  the policy and is required. */
export interface RedactionUpdate {
  feature: string;
  mask_identity?: boolean;
  mask_sample_values?: boolean;
  preserve_deidentified_amounts?: boolean;
  extra?: Record<string, unknown>;
}

/** One tenant↔domain binding (config-sot P1). No rows for a tenant → that tenant
 *  may use any domain. NOT a security boundary. */
export interface TenantDomainBinding {
  tenant_id: string;
  domain_id: string;
  enabled: boolean;
  default_vertical: boolean;
  updated_at?: string;
}

/** One row of the RBAC permission→roles matrix (config-sot P4). The matrix only
 *  OVERRIDES the code-default gate; role identities stay code-defined. NOT a tenant
 *  boundary. `source` = 'db' (admin override) | 'default' (untouched seed) |
 *  'open_all' (open to any authenticated role — resolves dynamically to the current
 *  VALID_ROLES, DB row ignored, NOT editable here; spec rbac-open-to-all-drift). */
export interface RbacPermission {
  permission_key: string;
  label: string;
  roles: string[];
  default_roles: string[];
  admin_floor: boolean;
  open_to_all?: boolean;
  source: 'db' | 'default' | 'open_all';
  version?: number;
  updated_by?: string;
  updated_at?: string | null;
}

// Payload types for mutations
export interface ApprovalDecisionPayload {
  reason_category?: string | null;
  reason_note?: string | null;
  comment?: string | null;
}

// --- Recording types (Stage 3 D3) ---

export interface RecordingSelector {
  strategy: 'data-testid' | 'aria-label' | 'role-name' | 'text' | 'css';
  value: string;
}

export interface RecordingStep {
  seq: number;
  action: string;
  selectors: RecordingSelector[];
  url?: string;
  value: string | null;
  timeout_seconds: number;
  dynamic: boolean;
  sensitive: boolean;
  description_auto: string;
  filename_pattern?: string;
  tags?: string[];
}

// ── LLM agent-edit via spec re-proposal (spec: llm-agent-edit-spec-reproposal) ──
export interface SpecDiff {
  added: string[];
  removed: string[];
  changed: Array<{ path: string; old: unknown; new: unknown }>;
}

export type SpecEditStatus = 'proposed' | 'not_applicable' | 'needs_clarification' | 'error';

export interface SpecEditResult {
  directive_id: string | null;
  status: SpecEditStatus;
  interpretation: string;
  change_summary: string;
  diff: SpecDiff;
  validation_errors: string[];
  not_applicable_reason: string | null;
  suggestion: string | null;
  clarification_question: string | null;
}

export interface SpecEditApproveResult {
  applied: boolean;
  agent_id?: string;
  agent_spec?: Record<string, unknown>;
  diff: SpecDiff;
  /** Wave 3 decompose: the original agent id that was replaced + the new agent ids. */
  decomposed?: string;
  into?: string[];
}

// Recording lifecycle status. 'needs_rerecord' is set by the replay engine when a
// portal change is detected (replay_engine.py) + allowed by the agent_recordings
// CHECK constraint — the UI's "cần dạy lại" alert keys off it, so the type must
// include it (the union previously lied and the alert branch failed typecheck).
export type RecordingStatus = 'draft' | 'active' | 'archived' | 'needs_rerecord';

export interface RecordingSummary {
  id: string;
  version: number;
  status: RecordingStatus;
  recorded_at: string;
  recorded_by: string;
  step_count: number;
}

export interface Recording {
  recording_id: string;
  agent_id: string;
  version: number;
  status: RecordingStatus;
  recorded_steps: RecordingStep[];
  recorded_at?: string;
  recorded_by?: string;
}

export interface RecordingStartResponse {
  recording_id: string;
  session_id: string;
  ws_url: string;
}

export interface RecordingStopResponse {
  recording_id: string;
  version: number;
  step_count: number;
  status: 'draft';
}

export interface ReplayResult {
  status: 'success' | 'failed' | 'running';
  steps_completed: number;
  /** Seq of the step currently executing (live progress while status==='running'); null when idle/done. */
  current_step_seq?: number | null;
  total_steps: number;
  downloads: Array<{ filename: string; minio_key: string | null; size_bytes: number; download_url?: string | null }>;
  screenshots: Array<{ step_seq: number; minio_key: string }>;
  error: string | null;
  failed_step_seq: number | null;
  duration_ms: number;
}
