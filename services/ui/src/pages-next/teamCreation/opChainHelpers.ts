// Helpers shared by OpChainEditor + IntakePanel (spec docs/specs/intake-opchain-ux.html):
//   R-1 op insert/move + dataflow-ref coherence after a reorder.
//   R-3 column suggestions = sampled columns ∪ upstream dry-run output columns.
//   R-5 the org line per step (Nhân viên · Tổ · Phòng) derived from the built
//       agent_spec / dry-run per_op archetype+category — NEVER a hardcoded level word
//       (those are i18n; this only resolves the DATA: persona name + archetype + category).
import type {
  IntakeTransform,
  IntakeDryRunOpResult,
  SampleColumnsResponse,
} from '@/lib/api';

// ── R-1 op-kind catalog for "+ Thêm bước" ────────────────────────────────────
// The verb families the editor can insert. Each entry seeds the minimal params the
// builder expects for that op so a freshly-added step renders its picker (and the
// build REFUSES with a precise MISSING_OP_PARAM until the user fills it — never a
// silently-defaulted runnable op).
export interface OpKindOption {
  /** The canonical op verb written into `transform.op`. */
  op: string;
  /**
   * The i18n key for the human label in the "+ Thêm bước" menu.
   */
  labelId: string;
  /** Fallback label (mirrors the i18n default so the menu never renders blank). */
  defaultMessage: string;
  /** The seed params for a fresh op (the picker edits these in place). */
  seed: Record<string, unknown>;
}

export const ADD_OP_KINDS: OpKindOption[] = [
  { op: 'filter', labelId: 'team_creation.intake.opChain.add.filter', defaultMessage: 'Lọc dòng', seed: { column: '', predicate: '' } },
  { op: 'join', labelId: 'team_creation.intake.opChain.add.join', defaultMessage: 'Nối nguồn (join)', seed: { on: [], how: 'inner' } },
  { op: 'group', labelId: 'team_creation.intake.opChain.add.group', defaultMessage: 'Gộp & tổng hợp', seed: { by: [], agg: {} } },
  { op: 'derive', labelId: 'team_creation.intake.opChain.add.derive', defaultMessage: 'Tính cột mới', seed: { derivations: [{ as: '', expr: '' }] } },
  { op: 'normalize', labelId: 'team_creation.intake.opChain.add.normalize', defaultMessage: 'Chuẩn hóa / làm sạch cột', seed: { field: '', ops: [] } },
  { op: 'reconcile', labelId: 'team_creation.intake.opChain.add.reconcile', defaultMessage: 'Đối soát', seed: { left: '', right: '', key: [] } },
  { op: 'pivot', labelId: 'team_creation.intake.opChain.add.pivot', defaultMessage: 'Xoay bảng (pivot)', seed: { index: [], columns: [], values: [], aggfunc: 'sum' } },
  { op: 'unpivot', labelId: 'team_creation.intake.opChain.add.unpivot', defaultMessage: 'Bung bảng ngang thành dọc (unpivot/melt)', seed: { id_vars: [] } },
];

// The per-AGENT "+ Thêm bước" menu (teams-wizard-coherence P3) = the intake verbs PLUS the
// transform rule-verbs the agentOpAdapter now round-trips: merge-concat / dedupe / rename /
// cast. Agent-only — the intake builder (`_build_transform_op`) has NO verb for these rule
// types, so the intake editor keeps the base ADD_OP_KINDS (no unbuildable intake verb). On
// the agent side, freshSpecOp(kind.op) builds the lowered op (the `seed` here is unused —
// it mirrors the lowered shape only for type-correctness + intake-makeOp parity).
export const AGENT_ADD_OP_KINDS: OpKindOption[] = [
  ...ADD_OP_KINDS,
  { op: 'merge', labelId: 'team_creation.intake.opChain.add.merge', defaultMessage: 'Gộp nguồn (concat)', seed: { mode: 'concat' } },
  { op: 'dedupe', labelId: 'team_creation.intake.opChain.add.dedupe', defaultMessage: 'Khử trùng bản ghi', seed: { key: [], strategy: 'keep_first' } },
  { op: 'rename', labelId: 'team_creation.intake.opChain.add.rename', defaultMessage: 'Đổi tên cột', seed: { map: {} } },
  { op: 'cast', labelId: 'team_creation.intake.opChain.add.cast', defaultMessage: 'Ép kiểu cột', seed: { field: '', to_type: '' } },
];

// Build a fresh transform of the given op kind (R-1). Clones the seed so two inserts
// never share a params object.
export function makeOp(option: OpKindOption): IntakeTransform {
  return { op: option.op, params: structuredClone(option.seed) };
}

// ── R-1 move with array immutability (mirrors builder/StepEditor arrayMove). ──
export function moveOp(ops: IntakeTransform[], from: number, to: number): IntakeTransform[] {
  if (from === to || from < 0 || to < 0 || from >= ops.length || to >= ops.length) return ops;
  const next = ops.slice();
  const [moved] = next.splice(from, 1);
  next.splice(to, 0, moved);
  return next;
}

// Insert a fresh op at `at` (clamped). Append when `at` is omitted/out of range.
export function insertOp(ops: IntakeTransform[], op: IntakeTransform, at?: number): IntakeTransform[] {
  const next = ops.slice();
  const pos = at === undefined || at < 0 || at > next.length ? next.length : at;
  next.splice(pos, 0, op);
  return next;
}

// ── R-1 step-ref RENUMBERING on remove/move ──────────────────────────────────
// A transform wires its input via `from_ref` / `left_ref` / `right_ref` that is EITHER a
// source display-name (left as-is) OR a POSITIONAL step id — `T{n}` (1-based, IntakeSchema)
// or `transforms[<i>]` (0-based, legacy) — pointing at ANOTHER transform. Splicing the ops
// array (remove/move) shifts those positions, so the refs MUST be rewritten in the SAME
// commit, or a join/derive silently points at the wrong step — or at ITSELF (the "'T4' không
// tồn tại" a user hit after deleting a mid-chain step). This is the exact positional-ref
// silent-wrong the join-uniqueness detector's docstring warns about. Refs live top-level in
// IntakeSchema but legacy payloads carry them in `params`, so both shapes are renumbered.
const STEP_REF_KEYS = ['from_ref', 'left_ref', 'right_ref'] as const;

// Parse a positional step ref → its 0-based target index + a formatter that re-emits the
// SAME shape it came in. Returns null for a non-positional ref (a source display-name /
// empty / non-string) so it is left completely untouched.
function parseStepRef(value: unknown): { index: number; format: (i: number) => string } | null {
  if (typeof value !== 'string') return null;
  const oneBased = value.match(/^T(\d+)$/);
  if (oneBased) return { index: Number(oneBased[1]) - 1, format: (i) => `T${i + 1}` };
  const zeroBased = value.match(/^transforms\[(\d+)\]$/);
  if (zeroBased) return { index: Number(zeroBased[1]), format: (i) => `transforms[${i}]` };
  return null;
}

// Rewrite every positional step ref (top-level AND legacy `params`) via `remap`
// (old 0-based index → new index, or null when the referenced step was REMOVED). A ref to a
// removed step is DROPPED so the op falls back to its default input (reads the previous
// step) instead of dangling. Source-name refs and every non-ref field are preserved. Pure.
export function renumberStepRefs(
  ops: IntakeTransform[],
  remap: (oldIndex: number) => number | null,
): IntakeTransform[] {
  const rewrite = (holder: Record<string, unknown>): boolean => {
    let changed = false;
    for (const key of STEP_REF_KEYS) {
      const parsed = parseStepRef(holder[key]);
      if (!parsed) continue;
      const mapped = remap(parsed.index);
      changed = true;
      if (mapped === null || mapped < 0) delete holder[key];
      else holder[key] = parsed.format(mapped);
    }
    return changed;
  };
  return ops.map((op) => {
    const next: IntakeTransform = { ...op };
    const topChanged = rewrite(next as unknown as Record<string, unknown>);
    let paramsChanged = false;
    if (op.params && typeof op.params === 'object') {
      const nextParams = { ...op.params };
      paramsChanged = rewrite(nextParams);
      if (paramsChanged) next.params = nextParams;
    }
    return topChanged || paramsChanged ? next : op;
  });
}

// Index remap for a REMOVAL at `removed` (applied to the post-filter array). A ref to the
// removed step → null (dropped); a later step shifts down one; an earlier step is unchanged.
export function removalRemap(removed: number): (oldIndex: number) => number | null {
  return (i) => (i === removed ? null : i > removed ? i - 1 : i);
}

// Index remap for a MOVE of `from` → `to` (identical semantics to reindexMappedAfterMove so
// the transform refs and the mapped element_refs stay in lock-step after a reorder).
export function moveRemap(from: number, to: number): (oldIndex: number) => number {
  return (i) => {
    if (i === from) return to;
    if (from < to && i > from && i <= to) return i - 1;
    if (to < from && i >= to && i < from) return i + 1;
    return i;
  };
}

// ── R-1 dataflow-ref coherence (intake-dag-wiring) ───────────────────────────
// A transform may reference an EARLIER step's output via `from_ref` / `left_ref` /
// `right_ref` shaped like `transforms[<i>]` (or `${transforms[<i>]…}`). After a
// reorder, a ref that now points at a step at-or-AFTER its consumer is a forward
// reference the runtime cannot resolve — surfaced inline as a refusal (R-4 of the
// dag-wiring spec). Returns the list of human-readable problems (empty == coherent).
const REF_KEYS = ['from_ref', 'left_ref', 'right_ref'] as const;

function refTargetIndex(value: unknown): number | null {
  if (typeof value !== 'string') return null;
  // Accept a bare `transforms[2]` or an interpolated `${transforms[2].rows}`.
  const m = value.match(/transforms\[(\d+)\]/);
  return m ? Number(m[1]) : null;
}

export interface ForwardRefIssue {
  /** The 0-based index of the consuming step whose ref points forward. */
  consumer: number;
  /** Which ref key on that step is offending. */
  refKey: string;
  /** The 0-based index the ref resolves to (>= consumer == the problem). */
  target: number;
}

// Scan the chain for any `transforms[i]` ref that points at a step at-or-after the
// step that holds it (a forward/self reference no longer producible upstream).
export function forwardRefIssues(ops: IntakeTransform[]): ForwardRefIssue[] {
  const issues: ForwardRefIssue[] = [];
  ops.forEach((op, consumer) => {
    const params = op.params || {};
    for (const key of REF_KEYS) {
      const target = refTargetIndex((params as Record<string, unknown>)[key]);
      if (target !== null && target >= consumer) {
        issues.push({ consumer, refKey: key, target });
      }
    }
  });
  return issues;
}

// True when reordering `ops` so step `from` lands at `to` would introduce a forward
// ref that did not exist before — used to refuse a move that breaks the dataflow.
export function moveBreaksRefs(ops: IntakeTransform[], from: number, to: number): boolean {
  const before = forwardRefIssues(ops).length;
  const after = forwardRefIssues(moveOp(ops, from, to)).length;
  return after > before;
}

// ── group agg: keep the op-shaped `aggregations` list in LOCK-STEP with the `agg` map ──
// A group transform carries the aggregation in TWO shapes: the `agg` map `{col: func}` the
// GroupPicker edits, and the op-shaped `aggregations: [{field, func, as}]` list the
// deterministic builder actually reads (it PREFERS the list and ignores the map when both
// exist). If the picker edits only `agg`, a stale `aggregations` SHADOWS the edit and the
// group silently ignores the user's change (added/removed column has no effect). This derives
// the list straight from the map so the two never drift: existing output names (`as`) are
// PRESERVED (so a column keeps the name downstream steps + the report reference), and a newly
// added column defaults its `as` to its own (clean) field name — never `func_field`, which the
// report/derives would not find. Pure; order follows the map's insertion order.
export interface AggEntry { field: string; func: string; as: string }

export function syncAggregationsFromMap(
  aggMap: Record<string, string>,
  prevAggregations: unknown,
): AggEntry[] {
  const asByField = new Map<string, string>();
  for (const a of Array.isArray(prevAggregations) ? prevAggregations : []) {
    if (!a || typeof a !== 'object') continue;
    const rec = a as Record<string, unknown>;
    const field = typeof rec.field === 'string' ? rec.field
      : (typeof rec.column === 'string' ? rec.column : undefined);
    const as = typeof rec.as === 'string' && rec.as.trim() ? rec.as : undefined;
    if (field && as) asByField.set(field, as);
  }
  return Object.entries(aggMap).map(([field, func]) => ({
    field, func, as: asByField.get(field) ?? field,
  }));
}

// ── R-3 column suggestions ───────────────────────────────────────────────────
// The combobox menu for a step = every sampled column (union across uploads) PLUS,
// after a dry-run, the OUTPUT columns of the UPSTREAM steps (so a mid-chain produced
// column — e.g. a derive's `CL` that lives in no input file — is a real suggestion,
// not only free text). `stepIndex` bounds "upstream" to ops strictly before it.
// spec derive-date-format R-6: union of the per-column "is a real date" flags across every
// sampled source, so the derive picker can disable + auto-note that column's format input.
// First source that knows a column wins.
export function unionColumnMeta(
  samples: Record<string, SampleColumnsResponse>,
): Record<string, { is_datetime?: boolean }> {
  const out: Record<string, { is_datetime?: boolean }> = {};
  for (const slot of Object.values(samples)) {
    for (const [column, meta] of Object.entries(slot.column_meta ?? {})) {
      if (!(column in out)) out[column] = meta;
    }
  }
  return out;
}

export function unionSampleColumns(samples: Record<string, SampleColumnsResponse>): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const s of Object.values(samples)) {
    for (const c of s.columns || []) {
      if (!seen.has(c)) { seen.add(c); out.push(c); }
    }
  }
  return out;
}

// Match an uploaded sample File back to its detected-columns response (#5 UX: show the
// detected columns per uploaded file, not just the filename). The columns map is keyed
// by the backend-SANITIZED basename (`res.filename`, the key the sample-columns POST
// writes), so
// a raw `File.name` (with spaces/diacritics/a path prefix) may not key directly. Resolve
// by: (1) the file's own basename as a key, (2) any entry whose `.filename` equals that
// basename case-insensitively. Returns undefined when nothing detected yet (still sampling).
export function matchSampleColumns(
  file: File,
  columns: Record<string, SampleColumnsResponse>,
): SampleColumnsResponse | undefined {
  // A File.name can carry a path (some browsers/dirs) — compare on the basename only.
  const base = (file.name.split(/[\\/]/).pop() || file.name);
  if (columns[base]) return columns[base];
  if (columns[file.name]) return columns[file.name];
  const lower = base.toLowerCase();
  for (const res of Object.values(columns)) {
    if (res.filename && res.filename.toLowerCase() === lower) return res;
  }
  return undefined;
}

// Output columns produced by the dry-run preview steps strictly BEFORE `stepIndex`.
// The preview is index-aligned with the op-chain (per_op[i] is the table after op i),
// so steps 0..stepIndex-1 are this step's upstream producers.
export function upstreamOutputColumns(
  perOp: IntakeDryRunOpResult[] | undefined,
  stepIndex: number,
): string[] {
  if (!perOp || perOp.length === 0) return [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (let i = 0; i < stepIndex && i < perOp.length; i += 1) {
    for (const c of perOp[i]?.columns || []) {
      if (!seen.has(c)) { seen.add(c); out.push(c); }
    }
  }
  return out;
}

// Columns whose names are guaranteed by the configured chain before a trial can run.
// This breaks the readiness deadlock where a derive must choose an aggregate alias but
// dry-run outputs do not exist until that derive is complete.
export function configuredOutputColumns(ops: IntakeTransform[], stepIndex: number): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  const add = (value: unknown) => {
    if (typeof value !== 'string' || !value.trim() || seen.has(value.trim())) return;
    seen.add(value.trim());
    out.push(value.trim());
  };
  const addList = (value: unknown) => { if (Array.isArray(value)) value.forEach(add); };

  for (let i = 0; i < stepIndex && i < ops.length; i += 1) {
    const op = ops[i];
    const kind = String(op?.op || '').toLowerCase();
    const p = op?.params || {};
    if (['group', 'aggregate', 'groupby', 'group_by'].includes(kind)) {
      addList(p.by);
      addList(p.group_by);
      if (p.agg && typeof p.agg === 'object' && !Array.isArray(p.agg)) {
        for (const [field, func] of Object.entries(p.agg as Record<string, unknown>)) {
          if (typeof func === 'string' && func.trim()) add(`${func}_${field}`);
        }
      }
      for (const raw of (Array.isArray(p.aggregations) ? p.aggregations : [])) {
        if (!raw || typeof raw !== 'object') continue;
        const a = raw as Record<string, unknown>;
        const field = typeof a.field === 'string' ? a.field : (typeof a.column === 'string' ? a.column : '');
        const func = typeof a.func === 'string' ? a.func : '';
        add(a.as || (field && func ? `${func}_${field}` : ''));
      }
    }
    if (kind === 'derive' || kind === 'derive_column') {
      add(p.as);
      add(p.field);
      for (const raw of (Array.isArray(p.derivations) ? p.derivations : [])) {
        if (!raw || typeof raw !== 'object') continue;
        const d = raw as Record<string, unknown>;
        add(d.as);
        add(d.field);
      }
    }
    if (kind === 'rename' && p.map && typeof p.map === 'object' && !Array.isArray(p.map)) {
      Object.values(p.map as Record<string, unknown>).forEach(add);
    }
  }
  return out;
}

// The merged, de-duplicated suggestion list for one step (R-3). Sampled columns first
// (the user uploaded them), then any upstream produced columns not already present.
export function columnSuggestions(
  sampleColumns: string[],
  perOp: IntakeDryRunOpResult[] | undefined,
  stepIndex: number,
  ops: IntakeTransform[] = [],
): string[] {
  const seen = new Set(sampleColumns);
  const out = sampleColumns.slice();
  for (const c of configuredOutputColumns(ops, stepIndex)) {
    if (!seen.has(c)) { seen.add(c); out.push(c); }
  }
  for (const c of upstreamOutputColumns(perOp, stepIndex)) {
    if (!seen.has(c)) { seen.add(c); out.push(c); }
  }
  return out;
}

// ── R-3 soft-warn: a typed column the dry-run proves does not exist ───────────
// After a dry-run, a column referenced by a step that appears in NEITHER the sampled
// columns NOR any upstream output is almost certainly a typo — surfaced as a per-card
// soft warning (never silently dropped). Returns the unknown column names for `step`.
export function missingColumns(
  referenced: string[],
  knownColumns: string[],
): string[] {
  if (knownColumns.length === 0) return []; // nothing sampled/produced yet → cannot judge
  const known = new Set(knownColumns);
  return referenced.filter((c) => c && !known.has(c));
}

// The column names a step references (so missingColumns can validate them). Pulls the
// shape each op verb stores its column refs under. Free-text expr columns (derive /
// raw filter predicate) are deliberately NOT parsed here — they are validated by the
// dry-run engine itself, not by string-scraping.
export function referencedColumns(op: IntakeTransform): string[] {
  const p = op.params || {};
  const out: string[] = [];
  const pushList = (v: unknown) => { for (const x of (Array.isArray(v) ? v : [])) if (typeof x === 'string') out.push(x); };
  const pushStr = (v: unknown) => { if (typeof v === 'string' && v.trim()) out.push(v.trim()); };
  pushList((p as Record<string, unknown>).on);
  pushList((p as Record<string, unknown>).left_on);
  pushList((p as Record<string, unknown>).right_on);
  pushList((p as Record<string, unknown>).by);
  pushList((p as Record<string, unknown>).key);
  pushList((p as Record<string, unknown>).index);
  pushList((p as Record<string, unknown>).columns);
  pushList((p as Record<string, unknown>).values);
  pushList((p as Record<string, unknown>).union_columns);
  pushList((p as Record<string, unknown>).id_vars);       // unpivot: identifier columns
  pushList((p as Record<string, unknown>).value_vars);    // unpivot: columns to unfold
  pushStr((p as Record<string, unknown>).column);
  return out;
}

// ── R-5 org line DATA (Tổ/role · Phòng) ──────────────────────────────────────
// teams-wizard-coherence P4: the Phân tích org line shows the Tổ/VAI TRÒ (role
// category), NOT a fabricated employee NAME — pre-build NO agent exists yet, and the
// actual role-persona name belongs on the BUILT agent (Đề xuất/Đặc tả). The Tổ is the
// CONSISTENT BRIDGE across the 3 steps; the OLD `PERSONA_BY_OP`/`personaForOp`
// fake-name map is RETIRED. The Tổ label itself is resolved by ONE SoT —
// `archetypeGroupLabel` (the SAME fn the Đề xuất badge uses) — at render time in
// `OrgLine`; this module only resolves the archetype id (op→archetype, below).

// op-kind → archetype (Tổ) id, mirroring the backend `_intake_build_transforms`
// `_OP_KIND_TO_AGENT_TYPE` so the editor shows the SAME Tổ the builder will stamp,
// BEFORE a dry-run/build returns the real agent_spec. The DISPLAY label (Tổ/Phòng
// wording) is NOT here — it is the editable backend SoT, looked up via `typeMeta`.
export const OP_TO_ARCHETYPE: Record<string, string> = {
  join: 'transform', merge: 'transform', vlookup: 'transform',
  filter: 'transform', derive: 'transform', derive_column: 'transform',
  group: 'transform', groupby: 'transform', group_by: 'transform', aggregate: 'transform',
  reconcile: 'reconcile',
  pivot: 'transform', pivot_table: 'transform', crosstab: 'transform',
  unpivot: 'transform', melt: 'transform',
  normalize: 'transform', clean: 'transform', standardize: 'transform',
  report: 'report',
  extract: 'extractor',
};

export function archetypeForOp(op: string): string | undefined {
  return OP_TO_ARCHETYPE[(op || '').toLowerCase()];
}

/** Editable archetype/category labels (R-7) the FE caches from GET /archetypes so the
 * org line can render "Tổ <label> · Phòng <label>" from EDITABLE metadata before a
 * dry-run stamps them. Keyed by archetype id → its display label + category + the
 * category's display label. */
export type TypeMeta = Record<string, { label?: string; category?: string; categoryLabel?: string }>;

/** The resolved org-line DATA for a step (teams-wizard-coherence P4 — Tổ/role, NO fake
 * employee name). `archetype` (Tổ id) is derived from the op kind (or the dry-run's
 * stamped value once built); the DISPLAY Tổ label is resolved by `archetypeGroupLabel`
 * (the ONE SoT shared with the Đề xuất badge) at render time in `OrgLine`. `category`
 * (Phòng id) + `categoryLabel` are the R-7 editable Phòng labels from /archetypes (the
 * Phòng is not shown elsewhere, so it keeps the registry label). The persona NAME is
 * intentionally ABSENT — it appears on the BUILT agent in Đề xuất/Đặc tả, never here. */
export interface StepOrg {
  archetype?: string;
  category?: string;
  categoryLabel?: string;
}

// Resolve a step's org line DATA (P4 — role/Tổ, never a fabricated employee name). The
// archetype id comes from the dry-run's stamped value when built, else derived from the
// op kind (deterministic, mirrors the backend `_OP_KIND_TO_AGENT_TYPE`). The Phòng
// (category) label prefers the dry-run's stamped editable label, then the /archetypes
// SoT (`typeMeta`). The Tổ label is resolved from the archetype id by `archetypeGroupLabel`
// in `OrgLine` (one SoT, identical to the Đề xuất badge) — not here.
export function stepOrg(
  op: IntakeTransform,
  index: number,
  perOp: IntakeDryRunOpResult[] | undefined,
  typeMeta?: TypeMeta,
): StepOrg {
  const row = perOp?.[index];
  // Archetype id: the dry-run's stamped value wins; else derive from the op kind.
  const archetype = row?.archetype || archetypeForOp(op.op);
  const meta = archetype ? typeMeta?.[archetype] : undefined;
  return {
    archetype,
    category: row?.category || meta?.category,
    // Prefer the backend-stamped label, then the editable SoT label from /archetypes.
    categoryLabel: row?.category_label || meta?.categoryLabel,
  };
}
