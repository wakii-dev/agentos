// Agent-fidelity spec types — mirror services/runtime/specs validator shape
// (golden fixture: services/tests/fixtures/an_khoa_agent_spec.json).
// Used by the Builder "Agent Spec" tab to render an editable form and by the
// trial panel to surface acceptance-criteria results.

// Mirrors operation_kinds.schema.json `operation.kind` enum EXACTLY (the single
// source of truth the BE validator is fail-closed on). Keep in lock-step with the
// schema — a member here that the schema lacks (or vice versa) is the drift this
// union exists to prevent.
export type OperationKind =
  | 'merge'
  | 'transform'
  | 'reconcile'
  | 'detect'
  | 'report'
  | 'fetch'
  | 'aggregate'
  | 'derive_column'
  | 'pivot'
  | 'llm_generate';

export interface SpecInput {
  name: string;
  type: string;
  source?: string;
  constraint?: string;
  schema?: Record<string, string>;
}

export interface SpecOutput {
  name: string;
  type: string;
  schema?: Record<string, string>;
}

export interface SpecOperation {
  id: string;
  kind: OperationKind | string;
  /** A single ref, OR a list of refs for a merge that concatenates several
   *  declared inputs (multi-source). The interpreter resolves each ref to a
   *  frame; a list yields N frames for the merge. */
  input_ref?: string | string[];
  params?: Record<string, unknown>;
  /** One-sentence human-readable description (R-02). When absent the UI
   *  generates one from kind+params via describeOp (R-04 fallback). */
  description?: string;
  /** Business-rule ids this operation traces to, e.g. ["BR-05"] (R-02). */
  source_br?: string[];
  /** Op-level lineage back-pointer to the source work-chain op this operation was
   *  normalized from (Q4 — teams-wizard-coherence). OPTIONAL + additive. `intake_idx`
   *  is the 0-based index of the source op in its entry-mode list; `entry_mode` is the
   *  ingestion lane ('intake' = structured intake transforms, 'analysis' = classic
   *  analysis detailed_operations). Lets Đề xuất/Đặc tả render "← từ Phân tích: [op]".
   *  Distinct from source_br (business-rule trace). */
  provenance?: { intake_idx?: number; entry_mode?: string };
}

export interface SpecAcceptanceCriterion {
  id: string;
  kind: string;
  expect?: string;
  source_br?: string[];
}

export interface AgentSpec {
  agent_id: string;
  name: string;
  archetype: string;
  mission: string;
  inputs: SpecInput[];
  outputs: SpecOutput[];
  operations: SpecOperation[];
  acceptance_criteria: SpecAcceptanceCriterion[];
  /** Explicit MCP tool allow-list (authoring-loop R-A2/R-A4). When omitted the
   *  agent inherits its archetype's default_tools; an explicit [] = deny-all. */
  allowed_tools?: string[];
  code_gen?: Record<string, unknown>;
  provenance?: Record<string, unknown>;
  /** Wave 2 foreach: run this agent once per item, fanning out <output>__<item>. */
  iteration?: SpecIteration;
  version: number;
  code_hash?: string;
  [key: string]: unknown;
}

export interface SpecIteration {
  over: string[] | string;
  as: string;
  bind_session_by?: string;
  output_suffix?: string;
}

/** One structured validator error from validate_agent_spec (422 INVALID_SPEC). */
export interface SpecValidationError {
  path?: string;
  message: string;
  code?: string;
  [key: string]: unknown;
}

/** Per-criterion result from the contract trial runner. passed: true=pass,
 *  false=fail, null=advisory (not machine-checked, never silently green). */
export interface AcceptanceResult {
  id: string;
  kind: string;
  passed: boolean | null;
  detail?: string;
}
