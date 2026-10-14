// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).

// ── Structured intake ("Cổng vào") contract ──────────────────────────────────
// Mirrors services/runtime/ai/intake_mapper.py (the canonical SoT) + the
// routes_intake.py response envelopes. The mapper REFUSES unbuilt ops — they land
// in `unmapped[]` (map-or-refuse), never as a silently-defaulted runnable op.

/** One mapped element of the user's doc → a concrete system primitive (R-02). */
export interface IntakeMappedEntry {
  /** A stable ref back into the IntakeSchema element (e.g. "source[0]"). */
  element_ref: string;
  /** Which schema bucket this element came from: source / transform / output / agent_type. */
  primitive_kind: string;
  /** The concrete primitive it mapped to (e.g. "portal-fetch", "merge", "aggregate"). */
  primitive: string;
  /** Mapper confidence in [0,1]. An `unknown` entry is pinned to 0 (validator invariant). */
  confidence: number;
  /** One-line VI rationale ("Tôi hiểu nguồn này là cổng BI, đăng nhập 1 lần"). */
  rationale: string;
  /** True when the element could NOT be mapped to a built capability → flagged distinctly. */
  unknown: boolean;
  /** Present on an unknown entry: the capability the dev team must build (map-or-refuse). */
  needs_capability?: string;
  /** R-5 org hierarchy: the inherited archetype (Tổ / Team) the mapped primitive resolves to
   * (transform / reconcile / fetch / report). ADDITIVE — present once the backend stamps it. */
  archetype?: string;
  /** R-5 org hierarchy: the archetype's Category facet (Phòng / Department). ADDITIVE. */
  category?: string;
}

/** An element with no buildable primitive → a new-capability request (R-07, map-or-refuse). */
export interface IntakeUnmappedEntry {
  /** The user-facing requirement that could not be mapped (VI). */
  requirement: string;
  /** Why it was refused (VI). */
  reason: string;
  /** The capability the dev team must build to support it. */
  needs_capability: string;
}

/** One structured checklist row from the post-build contract re-validation
 * (`_summarize_contract_issues`): {code, severity, where, message}. The /intake and
 * builder-refusal lanes carry plain VI strings instead — render both honestly. */
export interface IntakeReadinessIssueDetail {
  code?: string;
  /** "error" (hard blocker) | "warning" (resolvable) — from the contract validator. */
  severity?: string;
  where?: string;
  message?: string;
}

/** A readiness issue: a VI string (mapper/builder lanes) OR a structured row
 * (post-build checklist lane). The IntakePanel normalizes both for display. */
export type IntakeReadinessIssue = string | IntakeReadinessIssueDetail;

/** POST /{sessionId}/validate response data (`_summarize_contract_issues`): the EXACT
 * front-door contract gate the activate pre-check enforces (orphan / unresolved ref /
 * missing op param / undeclared session / COLUMN_NOT_IN_SAMPLE / NEEDS_SAMPLE_PREFLIGHT /
 * GRAPH_INVALID). `ok` ⇒ activate is unblocked by the contract gate; `blocking` is the
 * subset that BLOCKS activation (the same 422 activate would raise) — surfaced
 * proactively so the activate checklist + button match the gate (no click→422 surprise).
 * Each issue carries {code, severity, where, message} (an `IntakeReadinessIssueDetail`). */
export interface TeamContractValidation {
  ok: boolean;
  issues: IntakeReadinessIssueDetail[];
  blocking: IntakeReadinessIssueDetail[];
  counts: { total: number; blocking: number; by_code: Record<string, number> };
}

/** The live readiness checklist (R-04). `issues` are the items the user must resolve. */
export interface IntakeReadiness {
  ok: boolean;
  issues: IntakeReadinessIssue[];
  /** Structured per-op param issues so the op-chain editor can COLOR + name the exact
   *  step that is incomplete (back-compat: absent on older responses). */
  op_issues?: { op_index: number; message: string }[];
}

/** The full mapped proposal (intake_mapper.MappedProposal.as_dict()). */
export interface IntakeMapped {
  mapped: IntakeMappedEntry[];
  unmapped: IntakeUnmappedEntry[];
  readiness: IntakeReadiness;
  /** Headline "Độ tin cậy" for the WHOLE extraction in [0,1] — a representative MEAN
   * of the per-element confidences (NOT a product, which under-sold a long faithful
   * chain). Computed by intake_mapper.overall_confidence(); ADDITIVE (may be absent on
   * older payloads → the panel falls back to averaging mapped[] client-side). */
  overall_confidence?: number;
}

/** One transform in the raw IntakeSchema (`intake.transforms[]`, R-03a editable op-chain).
 * `op` is the verb (join/group/filter/derive/reconcile/merge/pivot); `params` are the
 * concrete params the OpChainEditor fills via column-aware pickers:
 *   join/merge → {on:[…], how}         group → {by:[…], agg:{col:func}}
 *   filter     → {column, predicate}    derive → {field, expr}
 *   reconcile  → {left, right, key:[…]} (left_ref/right_ref pickers).
 * `params` is left open (Record) because the verb dictates which keys are present. */
export interface IntakeTransform {
  op: string;
  params: Record<string, unknown>;
  description?: string;
  /** Data-flow refs live on the transform itself in IntakeSchema. Legacy payloads
   * may still carry them inside `params`, so consumers support both shapes. */
  from_ref?: string;
  left_ref?: string;
  right_ref?: string;
}

/** One RESOLVABLE INPUT the deterministic build DEGRADED rather than dead-ended on
 * (spec intake-resolvable-inputs; Stage-1 backend contract). A build that produced a
 * DRAFT carries a FLAT list of these; the wizard surfaces them in the "Cần bạn xác
 * nhận" panel and BLOCKS activation until the list is empty (R-5). Field-for-field the
 * exact shape `build_from_mapped(...).unresolved` emits (do NOT reshape):
 *   • `step_id`         — "T{n}" (1-based), always == f"T{transform_index+1}"; co-locates
 *                         the panel entry with the op-chain step card.
 *   • `transform_index` — 0-based index into `intake.transforms[]`; the resolution WRITES
 *                         BACK here (source_choice → transforms[i].from_ref; op_param →
 *                         transforms[i].params.union_columns).
 *   • `kind`            — "source_choice" (an ambiguous single-input step: pick a source)
 *                         | "op_param" (an incomplete but buildable union: fill columns).
 *   • `field`           — the target param path: "from_ref" | "union_columns".
 *   • `options`         — source DISPLAY-names for source_choice (render + write back as-is);
 *                         [] for op_param (the FE sources union columns from sample_columns,
 *                         free-text fallback when samples are absent). */
export interface Unresolved {
  step_id: string;
  transform_index: number;
  // 'join_inputs' (spec intake-branch-wiring-trial-gate R-2): a 2-input op (join/reconcile)
  // whose left_ref/right_ref did not resolve → the user names BOTH input branches.
  // 'sheet_choice' (spec excel-multi-sheet-selection R-3): a workbook SOURCE with several sheets
  // and none bound (or a named sheet missing/ambiguous) → the user picks the sheet(s). SOURCE-
  // scoped: step_id "S{n}", transform_index -1, source_index = index into intake.sources.
  kind: 'source_choice' | 'op_param' | 'join_inputs' | 'sheet_choice';
  label: string;
  field: 'from_ref' | 'union_columns' | 'join_refs' | 'sheets';
  options: string[];
  source_index?: number;
  multi?: boolean;
  reason?: 'multi' | 'not_found' | 'ambiguous';
  /** Proposed period pattern per option whose name carries a number ('*' = one digit run). */
  pattern_suggestions?: Record<string, string>;
}

/** One sheet of a sampled workbook (spec excel-multi-sheet-selection R-1). */
export interface WorkbookSheet {
  name: string;
  index: number;
  visible: boolean;
}

/** Column provenance item (spec intake-column-provenance-picker R-1/R-2).
 * One entry per column available at a given agent's INPUT (from upstream agents).
 * ``producing_agent_id`` / ``producing_agent_name`` identify the agent that created
 * this column; ``op_kind`` is the BE op type (e.g. "aggregate", "derive_column").
 * The FE combines this with the live graph order to build the "bước {n}" label. */
export interface AgentInputColumnItem {
  column: string;
  producing_agent_id: string;
  producing_agent_name: string;
  op_kind: string;
}

/** POST /intake body. `doc` omitted → the backend uses the session's source text. */
export interface IntakeBody {
  doc?: string;
  locale?: string;
}

/** R-07 map-or-refuse → notify dev: when `mapped.unmapped[]` is non-empty, the backend
 * files a capability request in the dev review queue + notifies the dev team (FPT Chat,
 * gated by `integrations.fptchat_enabled`) and returns this block so the FE can surface a
 * user-facing tracking reference ("đã gửi yêu cầu cho đội phát triển #REF"). Present ONLY
 * when there was something to escalate; idempotent per session (stable `ref`). */
export interface IntakeCapabilityRequest {
  /** The user-facing tracking reference (e.g. "CAP-1A2B3C4D"). */
  ref: string;
  /** Every capability the doc needs that the engine cannot build today. */
  capabilities: string[];
  /** The capabilities NEWLY filed on this call (empty on an idempotent re-run). */
  filed: string[];
  /** Whether the dev-team notify (FPT Chat) succeeded (false when off/unconfigured/failed). */
  notified: boolean;
  /** The ready-to-render VI copy: "đã gửi yêu cầu cho đội phát triển #REF". */
  message_vi: string;
}

/** POST /intake response data ({intake, mapped, readiness}). `intake` is the raw IntakeSchema. */
export interface IntakeResponse {
  intake: Record<string, unknown>;
  mapped: IntakeMapped;
  readiness: IntakeReadiness;
  /** R-07: present only when an unmapped capability was escalated to the dev team. */
  capability_request?: IntakeCapabilityRequest;
  /** intake-resolvable-inputs: resolvable gaps a degraded DRAFT build left open. Empty /
   * absent ⇒ nothing to resolve. Present (non-empty) ⇒ the "Cần bạn xác nhận" panel + the
   * activation block (R-5). */
  unresolved?: Unresolved[];
}

/** POST /intake/confirm body — the user-confirmed proposal (Phase 6 fills the params). */
export interface IntakeConfirmBody {
  mapped?: IntakeMapped;
  intake?: Record<string, unknown>;
  name?: string;
  overrides?: Record<string, unknown>;
  /**
   * Explicit build INTENT. This endpoint is called for BOTH the terminal "Dựng đội"
   * build AND non-terminal staging (op-param edits, dry-run prep, source-kind change).
   * Only a genuine build sets this true so the backend emits the `intake_confirm`
   * advance signal — a config/dry-run must leave it false/omitted so the wizard does
   * NOT auto-jump to Propose without the user clicking "Dựng đội".
   */
  build_intent?: boolean;
}

/** POST /intake/confirm response — a build success OR a refusal whose issues feed the checklist. */
export interface IntakeConfirmResponse {
  built: boolean;
  /** On built:true — the runnable WorkflowDefinition. */
  definition?: Record<string, unknown>;
  /** On built:true — the post-build readiness checklist. */
  readiness?: IntakeReadiness;
  /** On built:false — the VI checklist items the user must resolve (e.g. "cần chọn join_key"). */
  issues?: string[];
  /** intake-resolvable-inputs: resolvable gaps this (re)build left open. A DRAFT with a
   * non-empty `unresolved` is `built:true` (HTTP 200) but NOT activatable until the list
   * shrinks to []. Each resolution re-POSTs the mutated intake → this list gets smaller. */
  unresolved?: Unresolved[];
  /** SoT: the server's persisted (grounded) intake after this confirm. The FE adopts THIS
   * as its working copy after every confirm so there is one source of truth — no divergent
   * client copy can later overwrite the op-chain (e.g. drop a just-added derive op). */
  intake?: Record<string, unknown>;
}

/** Column-sampling response (R-05) — REAL column names for Phase-6 pickers. */
export interface SampleColumnsResponse {
  /** The sanitized basename the backend detected columns from. */
  filename?: string;
  columns: string[];
  row_sample?: Array<Record<string, unknown>>;
  /** Stable slot key (agent/op or intake:name) — present in the persisted slot shape. */
  __slot__?: string;
  /** The list of files uploaded to this slot (new shape). Union of their columns is
   * mirrored into `columns` for backward-compat with consumers reading the flat list. */
  files?: Array<{ filename: string; columns: string[] }>;
  /** spec derive-date-format R-6: columns that arrive as a REAL date (Excel datetime), so the
   * derive picker auto-fills + DISABLES their date-format input — such a value is unambiguous
   * and needs no parse format. A text column is absent here, which keeps its input required. */
  column_meta?: Record<string, { is_datetime?: boolean }>;
  /** spec excel-multi-sheet-selection R-1: the workbook's sheets (absent for CSV). */
  sheets?: WorkbookSheet[];
  /** The sheet `columns` came from; null ⇒ several sheets and none chosen yet (R-3). */
  sheet_used?: string | null;
  /** Every sheet picked when the workbook feeds the flow from SEVERAL sheets (absent for one). */
  sheets_used?: string[];
  /** Header of each visible sheet when none is chosen, so a pick needs no re-upload. */
  sheet_columns?: Record<string, string[]>;
}

/** Safe source sample manifest returned by intake restore. Object-store locators stay server-side. */
export interface SourceSample {
  /** Absent on legacy URL entries; `value` then identifies the URL sample. */
  kind?: 'upload' | 'url' | 'fetch_standin';
  content_kind?: 'table' | 'document';
  input_name?: string;
  value?: string;
  format?: 'uri';
  revision?: number;
  files?: Array<{
    sample_id: string;
    filename: string;
    sha256: string;
    size_bytes: number;
    content_type?: string;
    sheet_used?: string | null;
  }>;
}

/** Slot data returned inline from POST/DELETE sample-columns (TD-0004). */
export type SlotData = Pick<SampleColumnsResponse, '__slot__' | 'files' | 'columns' | 'sheets'>;

/** One ranked join-key candidate from POST /intake/infer-join (value-overlap discovery). */
export interface JoinCandidate {
  left_col: string;
  right_col: string;
  /** Value normalize to apply before matching: 'none' | 'strip_apostrophe' | 'alnum' | … */
  normalize: string;
  overlap: number;
  score: number;
  left_fanout?: number;
  right_fanout?: number;
  left_unique?: boolean;
  right_unique?: boolean;
}

/** POST /intake/infer-join response — ranked join candidates + the per-side aggregate hint. */
export interface InferJoinResponse {
  candidates: JoinCandidate[];
  pre_join_aggregate: {
    left: { group_by: string; sum_columns: string[] } | null;
    right: { group_by: string; sum_columns: string[] } | null;
  } | null;
}

// ── R-06 per-op dry-run on the real uploaded sample ──────────────────────────
// Mirrors services/api/_intake_dry_run.dry_run_for_session: the CONFIRMED op-chain
// is run over the user's sample file(s) at intake, BEFORE teaching the expensive
// browser fetch (logic ⟂ fetch). The honest oracle is the CHAINED per-op preview
// (run_real_trial does NOT chain cross-agent), so per_agent is reconciled from it.

/** One step of the chained op-chain preview — the "table after each op" panel. */
export interface IntakeDryRunOpResult {
  agent_id: string;
  agent_name: string;
  op_id: string;
  kind: 'merge' | 'aggregate' | 'transform' | 'fetch' | 'report' | string;
  status: 'ok' | 'error' | 'simulated' | string;
  /** Present when the op produced a frame. */
  rows?: number;
  columns?: string[];
  sample_rows?: Array<Record<string, unknown>>;
  /** Present on status=error — the precise op message ("join_key ['RSA'] missing …"). */
  error?: string;
  /** Simulated note ("Mô phỏng (chưa có dữ liệu fetch): …") or a non-frame shape note. */
  detail?: string;
  /** R-5 org hierarchy: the step's inherited archetype (Tổ / Team) id — e.g. transform /
   * reconcile / fetch / report. ADDITIVE field on the dry-run per_op response so preview
   * cards can show "persona · Tổ · Phòng" before confirm. */
  archetype?: string;
  /** R-7 editable Tổ (archetype) display LABEL — the renameable wording ("Chuẩn hoá dữ
   * liệu"). Prefer this over the raw `archetype` id when rendering. ADDITIVE. */
  archetype_label?: string;
  /** R-5 org hierarchy: the archetype's Category facet (Phòng / Department) id. ADDITIVE. */
  category?: string;
  /** R-7 editable Phòng (category) display LABEL ("Chuẩn hoá"). Prefer over `category`. */
  category_label?: string;
}

/** Terminal op-chain output (the final frame), or null when nothing ran. */
export interface IntakeDryRunFrame {
  rows: number;
  columns: string[];
  sample_rows: Array<Record<string, unknown>>;
}

/** Per-agent honest verdict, reconciled from the chained preview (not the stand-in trial). */
export interface IntakeDryRunAgent {
  agent_id: string;
  name: string;
  status: 'pass' | 'error' | 'simulated' | 'fail' | string;
  mode: 'executed' | 'simulated' | string;
  error?: string;
}

// ── R-10 golden-fixture diff (the actual terminal frame vs an uploaded known-good
// expected output). Mirrors services/api/_intake_golden.compute_golden_diff: a
// keyed-tolerant diff with three discrepancy buckets. Present under preview.golden
// ONLY when an `expected` file was uploaded (it is an optional overlay).

/** One value-differs row: same key, a shared column whose cell differs beyond tolerance.
 * `key` is the raw (un-normalized) key-column values so the user recognises the row. */
export interface IntakeGoldenValueDiff {
  key: Record<string, unknown>;
  col: string;
  actual: unknown;
  expected: unknown;
}

/** The keyed-tolerant golden diff (R-10): a match% + the 3 discrepancy buckets, OR a
 * `key_error` (then `match_pct` is null — render the error, NOT a false 100%). */
export interface IntakeGoldenDiff {
  /** null ⇒ a key_error (a wrong/absent key column) — render `key_error`, NOT a %. 100 ⇒ full match. */
  match_pct: number | null;
  total_expected: number;
  total_actual: number;
  matched: number;
  /** The key columns actually used (echoed for display). */
  keys: string[];
  tolerance: number;
  /** Rows in expected, not in actual (each is the raw key-column values). */
  missing: Array<Record<string, unknown>>;
  /** Rows in actual, not in expected. */
  extra: Array<Record<string, unknown>>;
  /** Same key, a shared column differs beyond tolerance. */
  value_differs: IntakeGoldenValueDiff[];
  /** A bucket was capped (GOLDEN_BUCKET_CAP=200/bucket). */
  truncated: boolean;
  /** Present when match_pct === null — the clear reason the diff could not run (render instead of a %). */
  key_error?: string;
  /** Present when the key is non-unique (a weak oracle) — render as a caution, not a blocker. */
  key_warning?: string;
}

/** The per-op preview bundle (R-06): table after each op + the terminal frame. */
export interface IntakeDryRunPreview {
  per_op: IntakeDryRunOpResult[];
  final: IntakeDryRunFrame | null;
  /** OQ-3 wall-clock/cap note — the run was bounded. */
  truncated: boolean;
  note?: string;
  /** R-10: the golden diff, present ONLY when an `expected` known-good output was uploaded. */
  golden?: IntakeGoldenDiff;
}

/** POST /intake/dry-run response data. A refusal is `ok:false` + `issues` (NOT an HTTP error);
 * a ran result is `ok:true` + per_agent / preview / matched_inputs. */
export interface IntakeDryRunResult {
  ok: boolean;
  /** On ok:false (build not ready / no intake) — the VI issues to resolve first. */
  issues?: string[];
  overall_status?: 'pass' | 'fail' | 'simulated' | 'partial' | string;
  per_agent?: IntakeDryRunAgent[];
  preview?: IntakeDryRunPreview;
  /** Run-input names a sample was bound to. */
  matched_inputs?: string[];
  /** The sample files actually processed — a `.zip` is surfaced as its EXTRACTED members
   * (OQ-1), so the user sees what an uploaded archive unpacked to. */
  sample_files?: string[];
  /** intake-resolvable-inputs: resolvable gaps in the definition the dry-run ran against
   * (mirrors the confirm/get shape) — advisory here; the activation block reads the SoT. */
  unresolved?: Unresolved[];
}

/** GET /intake response data (R-09) — the persisted IntakeSpec for re-open restore.
 * `intake` is null when intake has not been run on the session yet. */
export interface IntakeSpecRestore {
  intake: Record<string, unknown> | null;
  mapped?: IntakeMapped | null;
  overrides?: Record<string, unknown>;
  definition?: Record<string, unknown> | null;
  readiness?: Partial<IntakeReadiness>;
  /** R-05: detected columns per input name, restored for the Phase-6 pickers. */
  sample_columns?: Record<string, SampleColumnsResponse>;
  /** Session-only scalar samples for Trial; never part of the activated definition. */
  test_inputs?: Record<string, { input_name: string; value: string; format: 'uri' }>;
  source_samples?: Record<string, SourceSample>;
  source_sample_revision?: number;
  /** intake-resolvable-inputs: the persisted resolvable gaps (R-4/R-5) so a resumed
   * degraded draft re-shows its pending resolutions + keeps activation blocked. */
  unresolved?: Unresolved[];
}
