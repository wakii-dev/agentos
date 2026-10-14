// Internal shape-mappers for the ONE shared op-chain adapter (agentOpAdapter.ts).
//
// This is NOT a second edit surface (rules.md §3.5) — it is the
// pure verb<->run-time SHAPE layer of the SAME adapter, split out only to keep each file
// under the 500-LOC code-health guardrail (rules.md §6). The PUBLIC adapter
// (agentOpAdapter.ts) re-exports + orchestrates these; nothing imports the picker shape
// logic from anywhere else, and the deepEqual round-trip gate (the FINAL AUTHORITY) lives
// in agentOpAdapter.ts and drives editability off these mappers.
//
// raiseX: lowered SpecOperation/rule -> the IntakeTransform.params a picker reads/writes.
// lowerX: picker params -> the EXACT lowered shape the BE would emit (byte-mirrors
//   services/runtime/ai/_intake_build_transforms.py + _intake_filter_rules.py +
//   operations/{transform,merge}.py). The re-lower of a no-op edit MUST reproduce the op
//   byte-for-byte or canEditAsPicker keeps the op read-only — NEVER a lossy silent save.
//
// Pure TS: no I/O, no React, no api. Reuses the coercers from pickerShared.ts.
import type { SpecOperation } from '@/types/agent-spec';
import { asStringList, asAggMap, firstDerivation } from '@/pages-next/teamCreation/pickerShared';
import { lowerExtract, lowerReport, raiseExtract, raiseReport } from './agentOpTerminalShapes';

/** The friendly intake verbs a picker edits. Mirrors intake_schema TRANSFORM_OP_TO_PRIMITIVE
 *  inverted (whole-op verbs) PLUS the transform-RULE verbs (dedupe/rename/cast + filter),
 *  with the disambiguations resolved at raise time (see kindToVerb / transformRuleVerb). */
export type Verb =
  | 'normalize' | 'filter' | 'derive' | 'group' | 'join' | 'merge' | 'reconcile' | 'pivot'
  | 'unpivot' | 'report' | 'extract'
  | 'dedupe' | 'rename' | 'cast' | 'union';

export function paramsOf(op: SpecOperation): Record<string, unknown> {
  return (op.params ?? {}) as Record<string, unknown>;
}
export function asRecord(v: unknown): Record<string, unknown> | null {
  return v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}

// ── canonical normalize-op token set (mirrors _NORMALIZE_OP_ALIASES canonical values) ──
export const NORMALIZE_TOKENS = new Set([
  'strip_apostrophe', 'trim', 'upper', 'lower', 'lstrip_zeros', 'alnum', 'date',
]);

/** A transform RULE's type -> the picker verb that edits it (or null = no friendly picker:
 *  derive/fill/unknown rule types stay read-only). keep_rows/drop_rows map to 'filter'
 *  REGARDLESS of predicate-vs-conditions; canEditFilterRule gates the editable subset. */
export function transformRuleVerb(rule?: Record<string, unknown> | null): Verb | null {
  if (!rule) return null;
  switch (rule.type) {
    case 'normalize': return 'normalize';
    case 'dedupe': return 'dedupe';
    case 'rename': return 'rename';
    case 'cast': return 'cast';
    case 'keep_rows':
    case 'drop_rows': return 'filter';
    default: return null; // derive (rule) / fill / unknown -> no friendly verb
  }
}

/** kind -> verb RAISE map, with the disambiguations the BE collapse loses:
 *  merge: mode==='join' -> 'join' else 'merge' (concat); transform: the per-RULE verb
 *  (see transformRuleVerb), falling back to 'filter' (the read-only catch-all). Returns
 *  null for kinds with no friendly verb. */
export function kindToVerb(op: SpecOperation, rule?: Record<string, unknown>): Verb | null {
  switch (op.kind) {
    case 'merge': {
      // The BE collapse loses the merge sub-kind: mode==='join' (VLOOKUP) → JoinPicker;
      // mode==='union' (the reconciliation key-spine) → UnionPicker; else concat → MergePicker.
      const mode = paramsOf(op).mode;
      return mode === 'join' ? 'join' : mode === 'union' ? 'union' : 'merge';
    }
    case 'aggregate':
      return 'group';
    case 'derive_column':
      return 'derive';
    case 'reconcile':
      return 'reconcile';
    case 'pivot':
      return 'pivot';
    case 'unpivot':
      return 'unpivot';
    case 'report':
      return 'report';
    case 'extract':
      return 'extract';
    case 'transform':
      return transformRuleVerb(rule) ?? 'filter';
    default:
      return null; // fetch / detect / llm_generate / unknown -> no friendly verb
  }
}

// ── RAISE: lowered op/rule -> IntakeTransform.params (the verb/picker shape) ──────────

function raiseNormalizeRule(rule: Record<string, unknown>): Record<string, unknown> {
  // NormalizePicker reads {field, ops, date_format}; the lowered rule keeps the same keys.
  const out: Record<string, unknown> = {
    field: typeof rule.field === 'string' ? rule.field : '',
    ops: asStringList(rule.ops),
  };
  if (typeof rule.date_format === 'string') out.date_format = rule.date_format;
  return out;
}

function raiseDerive(op: SpecOperation): Record<string, unknown> {
  const p = paramsOf(op);
  const list = Array.isArray(p.derivations) ? p.derivations : null;
  if (list) return { derivations: list };
  const d = firstDerivation(p);
  return { derivations: [{ as: d.as, expr: d.expr }] };
}

function raiseGroup(op: SpecOperation): Record<string, unknown> {
  const p = paramsOf(op);
  const by = asStringList(p.group_by);
  const agg: Record<string, string> = {};
  if (Array.isArray(p.aggregations)) {
    for (const a of p.aggregations) {
      const rec = asRecord(a);
      if (rec && typeof rec.field === 'string' && typeof rec.func === 'string') agg[rec.field] = rec.func;
    }
  }
  return { by, agg };
}

/** RAISE a JOIN ``merge`` op -> the JoinPicker shape {on, how}. Carries the ≥2-input fan-in
 *  guard ``expected_parts`` present-only (TD-0029) — WIRING metadata (input count), not a join
 *  key, so the JoinPicker (edits on/how only) round-trips it unchanged; without it the deepEqual
 *  round-trip failed → op wrongly read-only. Any other sibling still fails → read-only. */
function raiseJoin(op: SpecOperation): Record<string, unknown> {
  const p = paramsOf(op);
  const on = asStringList(p.join_key);
  const how = typeof p.join_how === 'string' ? p.join_how : 'inner';
  const out: Record<string, unknown> = { on, how };
  if (p.expected_parts !== undefined) out.expected_parts = p.expected_parts;
  return out;
}

/** RAISE a concat ``merge`` op -> the MergePicker shape. Carries ONLY the fields actually
 *  present (so a {mode:concat} re-lowers byte-identical, and a fuller concat preserves
 *  expected_parts/on_missing_part/dedupe_key/dedupe_strategy). join is NOT raised here
 *  (kindToVerb sends join -> JoinPicker). */
function raiseMerge(op: SpecOperation): Record<string, unknown> {
  const p = paramsOf(op);
  const out: Record<string, unknown> = { mode: typeof p.mode === 'string' ? p.mode : 'concat' };
  if (p.expected_parts !== undefined) out.expected_parts = p.expected_parts;
  if (p.on_missing_part !== undefined) out.on_missing_part = p.on_missing_part;
  if (p.dedupe_key !== undefined) out.dedupe_key = asStringList(p.dedupe_key);
  if (p.dedupe_strategy !== undefined) out.dedupe_strategy = p.dedupe_strategy;
  return out;
}

/** RAISE a UNION ``merge`` op -> the UnionPicker shape {mode:'union', union_columns[], as?}.
 *  The reconciliation "key spine": ONE key column per input frame projected into a single
 *  DISTINCT column (union_columns ALIGNED to [left_ref,right_ref] input order; `as` = the
 *  common output name). Carries ONLY the columns + the optional output name (present-only),
 *  so a bare draft {mode:'union', union_columns:[]} re-lowers byte-identical and a union
 *  with any EXTRA sibling (key_normalize / dedupe_key) fails the round-trip -> read-only. */
function raiseUnion(op: SpecOperation): Record<string, unknown> {
  const p = paramsOf(op);
  const out: Record<string, unknown> = { mode: 'union', union_columns: asStringList(p.union_columns) };
  if (typeof p.as === 'string' && p.as !== '') out.as = p.as;
  return out;
}

function raiseReconcile(op: SpecOperation): Record<string, unknown> {
  const p = paramsOf(op);
  const out: Record<string, unknown> = {
    left: typeof p.left_ref === 'string' ? p.left_ref : '',
    right: typeof p.right_ref === 'string' ? p.right_ref : '',
    key: asStringList(p.key),
  };
  if (p.compare_fields !== undefined) out.compare_fields = asStringList(p.compare_fields);
  if (p.tolerance !== undefined) out.tolerance = p.tolerance;
  if (typeof p.on_mismatch === 'string') out.on_mismatch = p.on_mismatch;
  if (Array.isArray(p.key_normalize)) out.key_normalize = asStringList(p.key_normalize);
  return out;
}

function raisePivot(op: SpecOperation): Record<string, unknown> {
  const p = paramsOf(op);
  return {
    index: asStringList(p.index),
    columns: asStringList(p.columns),
    values: asStringList(p.values),
    aggfunc: typeof p.aggfunc === 'string' ? p.aggfunc : 'sum',
  };
}

/** RAISE an ``unpivot`` (pandas melt — wide-to-long) op -> the UnpivotPicker shape.
 *  id_vars/value_vars/var_name/value_name/dropna: emitted ONLY when present on the source
 *  op — so a bare ``{id_vars:[]}`` raises ``{id_vars:[]}`` and re-lowers byte-identical
 *  (the deepEqual gate keeps the user's minimal draft round-trip-safe). value_vars omitted
 *  = op default (every non-id column, in the frame's declared order). */
function raiseUnpivot(op: SpecOperation): Record<string, unknown> {
  const p = paramsOf(op);
  const out: Record<string, unknown> = { id_vars: asStringList(p.id_vars) };
  if (Array.isArray(p.value_vars)) out.value_vars = asStringList(p.value_vars);
  if (typeof p.var_name === 'string') out.var_name = p.var_name;
  if (typeof p.value_name === 'string') out.value_name = p.value_name;
  if (typeof p.dropna === 'boolean') out.dropna = p.dropna;
  return out;
}

/** RAISE a ``report`` op -> the ReportPicker shape (spec intake-naming-report-projection R-2).
 *  Only the present keys are carried so a report with EXACTLY {format, columns, filename}
 *  round-trips byte-identical (the deepEqual gate keeps it editable), while any extra sibling
 *  key fails the round-trip -> read-only (honest — advanced editor handles it). ``columns`` is
 *  the OUTPUT projection the user picks from the real upstream columns; ``format``/``filename``
 *  ride along unchanged. The report op runtime only PROJECTS columns (no rename) — a pretty
 *  output header is achieved with a rename step upstream, not here. */

/** RAISE a ``dedupe`` transform rule -> the DedupePicker shape {key?, strategy?}. Only
 *  the present fields are carried (a bare {type:dedupe} raises {} and re-lowers identical). */
function raiseDedupeRule(rule: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  if (rule.key !== undefined) out.key = asStringList(rule.key);
  if (rule.strategy !== undefined) out.strategy = rule.strategy;
  return out;
}

/** RAISE a ``rename`` transform rule -> the RenamePicker shape {map}. */
function raiseRenameRule(rule: Record<string, unknown>): Record<string, unknown> {
  return { map: asRecord(rule.map) ?? {} };
}

/** RAISE a ``cast`` transform rule -> the CastPicker shape {field, to_type, format?}. */
function raiseCastRule(rule: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {
    field: typeof rule.field === 'string' ? rule.field : '',
    to_type: typeof rule.to_type === 'string' ? rule.to_type : '',
  };
  if (typeof rule.format === 'string') out.format = rule.format;
  return out;
}

/** RAISE a ``keep_rows``/``drop_rows`` rule -> the FilterPicker shape {mode, match,
 *  conditions, predicate?}. type->mode (keep_rows->keep / drop_rows->drop); match is always
 *  surfaced (the picker defaults it, so a match-less rule fails the round-trip -> read-only,
 *  honestly). conditions ride through VERBATIM; predicate is carried for the picker's raw
 *  escape-hatch display (predicate-only rules are read-only via canEditFilterRule). */
function raiseFilterRule(rule: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {
    mode: rule.type === 'drop_rows' ? 'drop' : 'keep',
    match: rule.match === 'any' ? 'any' : 'all',
  };
  if (Array.isArray(rule.conditions)) out.conditions = rule.conditions;
  if (typeof rule.predicate === 'string') out.predicate = rule.predicate;
  return out;
}

/** RAISE one SpecOperation/rule into the verb params the matching picker edits. For a
 *  transform op, pass the single rule. Returns the params object only. */
export function raiseVerbParams(
  op: SpecOperation, verb: Verb, rule?: Record<string, unknown>,
): Record<string, unknown> {
  switch (verb) {
    case 'normalize': return rule ? raiseNormalizeRule(rule) : {};
    case 'dedupe': return rule ? raiseDedupeRule(rule) : {};
    case 'rename': return rule ? raiseRenameRule(rule) : {};
    case 'cast': return rule ? raiseCastRule(rule) : {};
    case 'filter': return rule ? raiseFilterRule(rule) : {};
    case 'derive': return raiseDerive(op);
    case 'group': return raiseGroup(op);
    case 'join': return raiseJoin(op);
    case 'merge': return raiseMerge(op);
    case 'reconcile': return raiseReconcile(op);
    case 'pivot': return raisePivot(op);
    case 'unpivot': return raiseUnpivot(op);
    case 'report': return raiseReport(op);
    case 'extract': return raiseExtract(op);
    case 'union': return raiseUnion(op);
    default: return {};
  }
}

// ── LOWER: verb params (picker output) -> the EXACT lowered SpecOperation/rule shape ──

function lowerNormalizeRule(
  params: Record<string, unknown>, original?: Record<string, unknown>,
): Record<string, unknown> {
  const field = typeof params.field === 'string' ? params.field.trim() : '';
  const ops = asStringList(params.ops).filter((o) => NORMALIZE_TOKENS.has(o));
  const rule: Record<string, unknown> = { type: 'normalize', field, ops };
  const fmt = params.date_format;
  if (ops.includes('date') && typeof fmt === 'string' && fmt.trim()) rule.date_format = fmt.trim();
  const asCol = original?.as;
  if (typeof asCol === 'string' && asCol.trim() && asCol !== field) rule.as = asCol;
  return rule;
}

function lowerDerive(params: Record<string, unknown>): Record<string, unknown> {
  const list = Array.isArray(params.derivations) ? params.derivations : null;
  const out: Array<Record<string, unknown>> = [];
  if (list) {
    for (const d of list) {
      const rec = asRecord(d);
      const asName = rec && (typeof rec.as === 'string' ? rec.as : typeof rec.field === 'string' ? rec.field : '');
      const expr = rec && typeof rec.expr === 'string' ? rec.expr : '';
      if (asName && expr && asName.trim() && expr.trim()) {
        const item: Record<string, unknown> = { as: asName.trim(), expr: expr.trim() };
        // Preserve the optional ``_vec`` vectorised-compute descriptor (TD-0029): dropping it
        // broke the raise->lower identity → op wrongly read-only. Rides through ONLY on this
        // no-op derivations-list branch; a REAL picker edit emits {as, expr} without `_vec`,
        // so a stale descriptor is never re-added (fresh expr → correct per-row path at run).
        if (rec && rec._vec !== undefined) item._vec = rec._vec;
        out.push(item);
      }
    }
  } else {
    const asName = typeof params.as === 'string' ? params.as : typeof params.field === 'string' ? params.field : '';
    const expr = typeof params.expr === 'string' ? params.expr : '';
    if (asName.trim() && expr.trim()) out.push({ as: asName.trim(), expr: expr.trim() });
  }
  return { derivations: out };
}

function lowerGroup(params: Record<string, unknown>): Record<string, unknown> {
  const by = asStringList(params.by);
  const aggMap = asAggMap(params.agg);
  const aggregations = Object.entries(aggMap)
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([field, func]) => ({ field, func, as: `${func}_${field}` }));
  return { group_by: by, aggregations };
}

function lowerJoin(params: Record<string, unknown>): Record<string, unknown> {
  const on = params.on;
  const joinKey = typeof on === 'string' ? [on] : Array.isArray(on) ? on.filter((x) => typeof x === 'string') : [];
  const out: Record<string, unknown> = {
    mode: 'join',
    join_how: typeof params.how === 'string' ? params.how : 'inner',
    join_key: joinKey,
  };
  // Pass through the ≥2-input fan-in guard (TD-0029), present-only, mirroring raiseJoin: a
  // key edit leaves the input count unchanged, so the run-time part-count guard stays intact.
  if (params.expected_parts !== undefined) out.expected_parts = params.expected_parts;
  return out;
}

/** LOWER the MergePicker shape -> a concat ``merge`` params block. Mirrors merge.py +
 *  params_merge (additionalProperties:false): emit ONLY the present fields, in the
 *  canonical order (mode, expected_parts, on_missing_part, dedupe_key, dedupe_strategy),
 *  so a no-op edit re-lowers byte-for-byte and an extra key forces read-only. */
function lowerMerge(params: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = { mode: typeof params.mode === 'string' ? params.mode : 'concat' };
  if (params.expected_parts !== undefined) out.expected_parts = params.expected_parts;
  if (params.on_missing_part !== undefined) out.on_missing_part = params.on_missing_part;
  if (params.dedupe_key !== undefined) out.dedupe_key = asStringList(params.dedupe_key);
  if (params.dedupe_strategy !== undefined) out.dedupe_strategy = params.dedupe_strategy;
  return out;
}

/** LOWER the UnionPicker shape -> a UNION ``merge`` params block. Mirrors merge.py mode==
 *  'union' + _intake_build_transforms (the builder emits mode, then union_columns, then a
 *  present-only `as`). Rebuild from the KNOWN keys only (mode / union_columns / as), so a
 *  no-op edit re-lowers byte-for-byte and any extra sibling on the source op forces
 *  read-only. `as` is emitted only when non-empty (matches the extractor/BE convention;
 *  an empty `as` means "reuse union_columns[0]" at run time). */
function lowerUnion(params: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = { mode: 'union', union_columns: asStringList(params.union_columns) };
  if (typeof params.as === 'string' && params.as.trim() !== '') out.as = params.as;
  return out;
}

function lowerReconcile(params: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {
    left_ref: typeof params.left === 'string' ? params.left : null,
    right_ref: typeof params.right === 'string' ? params.right : null,
    key: asStringList(params.key),
  };
  if (params.compare_fields !== undefined) out.compare_fields = asStringList(params.compare_fields);
  if (params.tolerance !== undefined) out.tolerance = params.tolerance;
  if (typeof params.on_mismatch === 'string') out.on_mismatch = params.on_mismatch;
  if (Array.isArray(params.key_normalize)) out.key_normalize = asStringList(params.key_normalize);
  return out;
}

function lowerPivot(params: Record<string, unknown>): Record<string, unknown> {
  return {
    index: asStringList(params.index),
    columns: asStringList(params.columns),
    values: asStringList(params.values),
    aggfunc: typeof params.aggfunc === 'string' ? params.aggfunc : 'sum',
  };
}

/** LOWER the UnpivotPicker shape -> the run-time ``unpivot`` op params. Emits keys ONLY
 *  when the picker actually surfaced them — so a picker returning ``{id_vars:['k']}``
 *  lowers to exactly that (matches the raise), and adding ``value_vars`` / ``var_name`` /
 *  ``value_name`` / ``dropna`` from the picker widens the op progressively without
 *  breaking the round-trip identity. Mirrors ``_intake_build_transforms.py`` unpivot
 *  branch: an empty ``value_vars`` is DROPPED (op default kicks in). */
function lowerUnpivot(params: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = { id_vars: asStringList(params.id_vars) };
  if (Array.isArray(params.value_vars)) {
    const vv = asStringList(params.value_vars);
    if (vv.length > 0) out.value_vars = vv;
  }
  if (typeof params.var_name === 'string' && params.var_name.trim()) {
    out.var_name = params.var_name.trim();
  }
  if (typeof params.value_name === 'string' && params.value_name.trim()) {
    out.value_name = params.value_name.trim();
  }
  if (typeof params.dropna === 'boolean') out.dropna = params.dropna;
  return out;
}

/** LOWER the ReportPicker shape -> the run-time ``report`` op params. Emits keys ONLY when
 *  present so the round-trip with :func:`raiseReport` is byte-identical for a report carrying
 *  exactly {format, columns, filename}. ``columns`` is the user-picked OUTPUT projection. */

/** LOWER the DedupePicker shape -> a ``dedupe`` transform rule. Canonical order
 *  (type, key, strategy); emit key/strategy only when present (a bare dedupe stays bare). */
function lowerDedupeRule(params: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = { type: 'dedupe' };
  if (params.key !== undefined) out.key = asStringList(params.key);
  if (params.strategy !== undefined) out.strategy = params.strategy;
  return out;
}

/** LOWER the RenamePicker shape -> a ``rename`` transform rule. The map is REBUILT from
 *  string-valued entries only (order-preserving) so a non-string value is dropped and the
 *  round-trip catches it -> read-only (the !248-class silent-corruption guard). */
function lowerRenameRule(params: Record<string, unknown>): Record<string, unknown> {
  const src = asRecord(params.map) ?? {};
  const map: Record<string, string> = {};
  for (const [k, v] of Object.entries(src)) {
    if (typeof v === 'string') map[k] = v;
  }
  return { type: 'rename', map };
}

/** LOWER the CastPicker shape -> a ``cast`` transform rule. Canonical order
 *  (type, field, to_type, format); format only when present. Rebuilding from the known
 *  keys means an extra sibling on the source rule fails the round-trip -> read-only. */
function lowerCastRule(params: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {
    type: 'cast',
    field: typeof params.field === 'string' ? params.field : '',
    to_type: typeof params.to_type === 'string' ? params.to_type : '',
  };
  if (typeof params.format === 'string') out.format = params.format;
  return out;
}

/** LOWER the FilterPicker shape -> a ``keep_rows``/``drop_rows`` rule. Mirrors
 *  _intake_filter_rules.filter_rules_or_issue: structured ``conditions`` take precedence
 *  (emit {type, conditions, match} — the P1 Depth-2 stored form, NO derived predicate);
 *  with no conditions, fall back to the raw {type, predicate} escape-hatch. */
function lowerFilterRule(params: Record<string, unknown>): Record<string, unknown> {
  const mode = params.mode === 'drop' ? 'drop' : 'keep';
  const type = mode === 'drop' ? 'drop_rows' : 'keep_rows';
  const conditions = Array.isArray(params.conditions) ? params.conditions : null;
  if (conditions && conditions.length > 0) {
    const match = params.match === 'any' ? 'any' : 'all';
    return { type, conditions, match };
  }
  const predicate = typeof params.predicate === 'string' ? params.predicate : '';
  return { type, predicate };
}

/** Re-lower a picker edit back into the EXACT lowered params/rule block for the verb. For
 *  a transform rule, ``original`` is the pre-edit rule (carries e.g. normalize ``as``). */
export function lowerVerbBack(
  verb: Verb,
  params: Record<string, unknown>,
  original?: Record<string, unknown>,
): Record<string, unknown> {
  switch (verb) {
    case 'normalize': return lowerNormalizeRule(params, original);
    case 'dedupe': return lowerDedupeRule(params);
    case 'rename': return lowerRenameRule(params);
    case 'cast': return lowerCastRule(params);
    case 'filter': return lowerFilterRule(params);
    case 'derive': return lowerDerive(params);
    case 'group': return lowerGroup(params);
    case 'join': return lowerJoin(params);
    case 'merge': return lowerMerge(params);
    case 'reconcile': return lowerReconcile(params);
    case 'pivot': return lowerPivot(params);
    case 'unpivot': return lowerUnpivot(params);
    case 'report': return lowerReport(params);
    case 'extract': return lowerExtract(params);
    case 'union': return lowerUnion(params);
    default: return params;
  }
}

// canEdit CHEAP pre-filters live in ./agentOpAdapterCanEdit (split for the 500-LOC guardrail);
// re-exported here so importers are unchanged. NOT the final authority — the round-trip is.
export { canEditNormalizeRule, canEditDedupeRule, canEditRenameRule, canEditCastRule, canEditFilterRule, canEditTransformRule } from './agentOpAdapterCanEdit';
