// Per-agent op-chain adapter: the lowered SpecOperation <-> friendly intake-verb bridge +
// the PROVABLE round-trip safety gate. The ONE shared shape-adapter (teams-wizard-
// architecture.md INV-2) — reused by the intake editor AND the per-agent "Đặc tả" tab via
// the shared OpChainEditorCore. The pure verb<->run-time SHAPE mappers live in the sibling
// agentOpAdapterShapes.ts (split only for the 500-LOC guardrail — NOT a second surface);
// this module owns the deepEqual round-trip GATE (the FINAL AUTHORITY for editability),
// the public raise/lower/canEdit API, and the fresh-op factory.
//
// Context (the !248-class mistake this AVOIDS): the reverted MR embedded the WHOLE-team
// intake chain into the per-agent tab via getIntake + POST /intake/confirm — a second,
// divergent editing surface that could force a LOSSY edit. This adapter instead operates
// STRICTLY on THIS agent's own spec.operations[] and persists ONLY via the existing
// PATCH /v1/teams/{session}/agents/{id}/spec. No api calls, no session scope.
//
// A picker is offered ONLY when raise->no-op-edit->lower reproduces the op BYTE-FOR-BYTE
// (canEditAsPicker, gated by deepEqual). Otherwise the op is read-only (describeOp summary)
// and full edit stays in the advanced raw editor. NEVER a lossy silent save.
import type { IntakeTransform } from '@/lib/api';
import type { SpecOperation, AgentSpec } from '@/types/agent-spec';
import { asStringList, firstDerivation } from '@/pages-next/teamCreation/pickerShared';
import {
  type Verb,
  paramsOf,
  asRecord,
  kindToVerb,
  transformRuleVerb,
  raiseVerbParams,
  lowerVerbBack,
  canEditTransformRule,
} from './agentOpAdapterShapes';

// Re-export the public shape API so existing importers (container + tests) are unchanged.
export { lowerVerbBack, raiseVerbParams };
export type { Verb };

/** One raised row from a SpecOperation. A transform op explodes into one row PER rule;
 *  every other kind yields a single row. `editable` is the canEditAsPicker verdict;
 *  `ruleIndex` is set for a transform-rule row so a picker edit splices back into
 *  params.rules[ruleIndex]. */
export interface RaisedOp {
  verb: Verb | null;
  intake: IntakeTransform;
  editable: boolean;
  /** Present only for transform-rule rows (filter/normalize/rename/cast/dedupe). */
  ruleIndex?: number;
}

// ── canEditAsPicker — the PROVABLE-identity gate (deepEqual round-trip is FINAL AUTHORITY) ──
// The !248-class corruption guard. A picker edits only the FIELDS it knows; every lower*
// fn REBUILDS params from those known keys, silently dropping/reordering/reshaping any
// other key. A field-whitelist check is too weak. So the gate is a STRICT, ORDER-SENSITIVE
// deep-equal ROUND-TRIP over the editable UNIT: open->Save-with-no-change MUST reproduce
// the original byte-for-byte, else the op is read-only. Any difference ⇒ read-only.
//
// The cheap pre-filters (in agentOpAdapterShapes.ts) short-circuit obvious read-only cases
// and document intent; the deepEqual round-trip that follows is the final authority.

/** A transform op is picker-editable ONLY when it has EXACTLY ONE rule that is an editable
 *  rule (normalize | dedupe | rename | cast | filter-conditions). The single-rule restriction
 *  preserves the 1:1 op→card model (the container maps each SpecOperation to ONE card; a
 *  multi-rule transform stays read-only — no per-rule splice-back ambiguity). FINAL
 *  AUTHORITY: a no-op edit of that rule must reproduce the ENTIRE op byte-for-byte. */
export function canEditTransformOp(op: SpecOperation): boolean {
  if (op.kind !== 'transform') return false;
  const rules = paramsOf(op).rules;
  if (!Array.isArray(rules) || rules.length !== 1) return false;
  const rule = asRecord(rules[0]);
  const verb = transformRuleVerb(rule);
  if (!verb || !rule || !canEditTransformRule(rule, verb)) return false;
  return roundTripsTransformRule(op, 0, verb);
}

function canEditDerive(op: SpecOperation): boolean {
  if (op.kind !== 'derive_column') return false;
  const d = firstDerivation(paramsOf(op));
  if (!d.as || !d.expr) return false;
  return roundTripsVerb(op, 'derive');
}

function canEditAggregate(op: SpecOperation): boolean {
  if (op.kind !== 'aggregate') return false;
  const p = paramsOf(op);
  const aggs = p.aggregations;
  if (!Array.isArray(aggs) || aggs.length === 0) return false;
  // Cheap pre-filter: identity holds ONLY for the BE's own as-naming convention
  // `${func}_${field}`. The round-trip below is the final authority — it ALSO catches
  // same-field double-agg map-collapse, an extra per-agg key, a list REORDER, a having/sort.
  if (!aggs.every((a) => {
    const rec = asRecord(a);
    if (!rec || typeof rec.field !== 'string' || typeof rec.func !== 'string') return false;
    return rec.as === `${rec.func}_${rec.field}`;
  })) return false;
  return roundTripsVerb(op, 'group');
}

function canEditJoin(op: SpecOperation): boolean {
  if (op.kind !== 'merge') return false;
  const p = paramsOf(op);
  if (p.mode !== 'join') return false;
  // Only the SAME-name join_key round-trips through the bare JoinPicker `on` field
  // (asymmetric left_on/right_on + inline key_normalize have no picker field).
  if (p.left_on || p.right_on || p.key_normalize) return false;
  if (p.join_key === undefined) return false;
  return roundTripsVerb(op, 'join');
}

/** A concat ``merge`` is picker-editable via the MergePicker. Only mode==='concat' (join is
 *  handled by canEditJoin); the round-trip catches an unknown sibling key → read-only. */
function canEditMerge(op: SpecOperation): boolean {
  if (op.kind !== 'merge') return false;
  if (paramsOf(op).mode !== 'concat') return false;
  return roundTripsVerb(op, 'merge');
}

/** A UNION ``merge`` (mode==='union', the reconciliation key-spine) is picker-editable via
 *  the UnionPicker (union_columns + optional `as`). The deepEqual round-trip is the final
 *  authority: a bare draft {mode:'union', union_columns:[]} round-trips (so the user can
 *  FILL the columns), while a union carrying any extra sibling (key_normalize / dedupe_key)
 *  fails it → read-only (honest — the advanced editor handles those). */
function canEditUnion(op: SpecOperation): boolean {
  if (op.kind !== 'merge') return false;
  if (paramsOf(op).mode !== 'union') return false;
  return roundTripsVerb(op, 'union');
}

function canEditReconcile(op: SpecOperation): boolean {
  if (op.kind !== 'reconcile') return false;
  const p = paramsOf(op);
  // ASYMMETRIC keys (left_on/right_on/right_key — no symmetric picker field) stay read-only;
  // compare_fields/tolerance/on_mismatch/key_normalize ride along round-trip-safe.
  if (p.left_on || p.right_on || p.right_key) return false;
  return roundTripsVerb(op, 'reconcile');
}

function canEditPivot(op: SpecOperation): boolean {
  if (op.kind !== 'pivot') return false;
  return roundTripsVerb(op, 'pivot');
}

/** An ``unpivot`` (pandas melt) op is picker-editable when raise→lower reproduces the op
 *  byte-for-byte. The picker exposes id_vars/value_vars/var_name/value_name/dropna; any
 *  sibling key on the source op that isn't one of those fails the round-trip → read-only
 *  (honest — the advanced editor handles it). Same guard as the pivot editor's. */
function canEditUnpivot(op: SpecOperation): boolean {
  if (op.kind !== 'unpivot') return false;
  return roundTripsVerb(op, 'unpivot');
}

/** A ``report`` op is picker-editable (spec intake-naming-report-projection R-2) when
 *  raise->lower reproduces the op byte-for-byte. The ReportPicker exposes the OUTPUT column
 *  projection (pick from the real upstream columns) + filename; format rides along. A report
 *  carrying any extra sibling key fails the round-trip -> read-only (advanced editor). This
 *  replaces the old blanket read-only that stranded the user on a phantom projection. */
function canEditReport(op: SpecOperation): boolean {
  if (op.kind !== 'report') return false;
  return roundTripsVerb(op, 'report');
}

function canEditExtract(op: SpecOperation): boolean {
  return op.kind === 'extract' && roundTripsVerb(op, 'extract');
}

/** Whole-op round-trip: lowerVerbBack(raise(op)) === op.params (strict, order-sensitive).
 *  FINAL AUTHORITY for the whole-op verbs (derive/group/join/merge/reconcile/pivot). */
function roundTripsVerb(op: SpecOperation, verb: Verb): boolean {
  const raised = raiseVerbParams(op, verb);
  const lowered = lowerVerbBack(verb, raised);
  return deepEqual(lowered, op.params ?? {});
}

/** Per-rule round-trip: a no-op edit of THAT transform rule must reproduce the ENTIRE op
 *  (siblings preserved, the target rule byte-identical incl. key order). FINAL AUTHORITY
 *  for the transform-rule verbs (normalize/dedupe/rename/cast/filter). */
function roundTripsTransformRule(op: SpecOperation, ruleIndex: number, verb: Verb): boolean {
  const rules = paramsOf(op).rules;
  if (!Array.isArray(rules)) return false;
  const rule = asRecord(rules[ruleIndex]);
  if (!rule) return false;
  const raised = raiseVerbParams(op, verb, rule);
  const next = applyPickerEditToLowered(op, verb, raised, ruleIndex);
  return deepEqual(next, op);
}

/** The PROVABLE-identity gate. The deepEqual round-trip (run inside each helper) is the
 *  FINAL AUTHORITY. For a transform op, pass `rule` to evaluate that single candidate rule. */
export function canEditAsPicker(op: SpecOperation, rule?: Record<string, unknown>): boolean {
  switch (op.kind) {
    case 'transform': {
      // A specific rule was passed (per-rule raise): the rule must be an editable rule type
      // AND the op must carry exactly that one rule (canEditTransformOp enforces single-rule).
      if (rule) {
        const verb = transformRuleVerb(rule);
        return canEditTransformOp(op) && verb !== null && canEditTransformRule(rule, verb);
      }
      return canEditTransformOp(op);
    }
    case 'derive_column': return canEditDerive(op);
    case 'aggregate': return canEditAggregate(op);
    case 'merge': {
      const mode = paramsOf(op).mode;
      if (mode === 'join') return canEditJoin(op);
      if (mode === 'union') return canEditUnion(op);
      if (mode === 'concat') return canEditMerge(op);
      return false;
    }
    case 'reconcile': return canEditReconcile(op);
    case 'pivot': return canEditPivot(op);
    case 'unpivot': return canEditUnpivot(op);
    case 'report': return canEditReport(op);
    case 'extract': return canEditExtract(op);
    default: return false; // fetch / detect / llm_generate / unknown
  }
}

// ── raiseOp: one SpecOperation -> zero-or-more RaisedOp rows ─────────────────────────
export function raiseOp(op: SpecOperation): RaisedOp[] {
  if (op.kind === 'transform') {
    const rules = paramsOf(op).rules;
    const list = Array.isArray(rules) ? rules : [];
    if (list.length === 0) {
      // A transform with no rules: a single read-only row (advanced editor handles it).
      return [{ verb: 'filter', intake: { op: 'filter', params: paramsOf(op) }, editable: false }];
    }
    return list.map((raw, ruleIndex) => {
      const rule = asRecord(raw) ?? {};
      const verb = kindToVerb(op, rule);
      const editable = canEditAsPicker(op, rule);
      return {
        verb,
        intake: { op: verb ?? 'filter', params: raiseVerbParams(op, verb ?? 'filter', rule) },
        editable,
        ruleIndex,
      };
    });
  }
  const verb = kindToVerb(op);
  const editable = canEditAsPicker(op);
  return [{
    verb,
    intake: { op: verb ?? op.kind, params: verb ? raiseVerbParams(op, verb) : paramsOf(op) },
    editable,
  }];
}

/** Apply a picker edit and return the new SpecOperation that ROUND-TRIPS to the BE shape.
 *  For a transform-rule row, splices the re-lowered rule into params.rules[ruleIndex];
 *  for any other editable kind, replaces the whole params block. id/input_ref/description/
 *  source_br/provenance are preserved (spread of `...op`). */
export function applyPickerEditToLowered(
  op: SpecOperation,
  verb: Verb,
  newParams: Record<string, unknown>,
  ruleIndex?: number,
): SpecOperation {
  if (op.kind === 'transform' && ruleIndex !== undefined) {
    const rules = Array.isArray(paramsOf(op).rules) ? [...(paramsOf(op).rules as unknown[])] : [];
    const original = asRecord(rules[ruleIndex]) ?? undefined;
    rules[ruleIndex] = lowerVerbBack(verb, newParams, original);
    return { ...op, params: { ...paramsOf(op), rules } };
  }
  return { ...op, params: lowerVerbBack(verb, newParams) };
}

// ── freshSpecOp: a minimal, round-trip-safe SpecOperation for a newly-added op ───────
// The factory lives HERE (the SHARED adapter) so the lowered-shape knowledge stays in one
// place. The seed is the MINIMAL lowered shape the BE would emit: join/merge/reconcile/
// pivot/dedupe/rename/cast/filter empty seeds round-trip through canEditAsPicker (so the
// fresh op opens picker-editable + is refined-then-validated on save); group/derive/
// normalize seed a valid op refined in the advanced editor (an empty group/derive/normalize
// is NOT a provable round-trip — the canEditAsPicker gate stays the final authority).
const FRESH_VERB_TO_KIND: Record<string, string> = {
  filter: 'transform',
  join: 'merge',
  merge: 'merge',
  group: 'aggregate',
  derive: 'derive_column',
  normalize: 'transform',
  reconcile: 'reconcile',
  pivot: 'pivot',
  unpivot: 'unpivot',
  dedupe: 'transform',
  rename: 'transform',
  cast: 'transform',
  extract: 'extract',
};

let _freshOpSeq = 0;
function freshOpId(verb: string): string {
  _freshOpSeq += 1;
  const rand = Math.random().toString(36).slice(2, 8);
  return `op_${verb}_${_freshOpSeq}_${rand}`;
}

/**
 * Build a fresh, minimal SpecOperation for a "+ Thêm bước" verb. `id` is unique; `kind`
 *  comes from FRESH_VERB_TO_KIND; `params` are the minimal LOWERED seed that opens the
 *  matching picker (round-trip-editable) — refined by the user, validated on save. */
export function freshSpecOp(verb: string): SpecOperation {
  const id = freshOpId(verb);
  switch (verb) {
    case 'join':
      return { id, kind: 'merge', params: { mode: 'join', join_how: 'inner', join_key: [] } };
    case 'merge':
      return { id, kind: 'merge', params: { mode: 'concat' } };
    case 'group':
      return { id, kind: 'aggregate', params: { group_by: [], aggregations: [] } };
    case 'derive':
      return { id, kind: 'derive_column', params: { derivations: [{ as: '', expr: '' }] } };
    case 'normalize':
      return { id, kind: 'transform', params: { rules: [{ type: 'normalize', field: '', ops: [] }] } };
    case 'reconcile':
      return { id, kind: 'reconcile', params: { left_ref: '', right_ref: '', key: [] } };
    case 'pivot':
      return { id, kind: 'pivot', params: { index: [], columns: [], values: [], aggfunc: 'sum' } };
    case 'unpivot':
      // Bare seed the UnpivotPicker refines: id_vars is REQUIRED downstream, so the empty
      // list opens the picker asking for at least one id column. value_vars omitted → the
      // op's "every non-id column" default kicks in (the natural weekly-schedule semantic).
      return { id, kind: 'unpivot', params: { id_vars: [] } };
    case 'dedupe':
      return { id, kind: 'transform', params: { rules: [{ type: 'dedupe', key: [], strategy: 'keep_first' }] } };
    case 'rename':
      return { id, kind: 'transform', params: { rules: [{ type: 'rename', map: {} }] } };
    case 'cast':
      return { id, kind: 'transform', params: { rules: [{ type: 'cast', field: '', to_type: '' }] } };
    case 'extract':
      return { id, kind: 'extract', params: { fields: [{ name: '', type: 'string', instruction: '' }] } };
    case 'filter':
    default:
      return {
        id, kind: FRESH_VERB_TO_KIND[verb] ?? 'transform',
        params: { rules: [{ type: 'drop_rows', conditions: [{ column: '', op: 'contains', value: '', ci: true }], match: 'all' }] },
      };
  }
}

// ── agentSpecColumns: per-agent column suggestions from THIS spec (no fetch) ─────────
/** Column suggestions for the per-agent pickers, derived from the agent's OWN spec:
 *  inputs[*].schema keys ∪ outputs[*].schema keys ∪ column names already referenced in the
 *  agent's own operations params. Deduped, order-stable. */
export function agentSpecColumns(spec: AgentSpec): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  const add = (c: unknown) => {
    if (typeof c === 'string' && c.trim() && !seen.has(c)) { seen.add(c); out.push(c); }
  };
  for (const inp of spec.inputs ?? []) if (inp.schema) Object.keys(inp.schema).forEach(add);
  for (const outp of spec.outputs ?? []) if (outp.schema) Object.keys(outp.schema).forEach(add);
  for (const op of spec.operations ?? []) collectOpColumns(op, add);
  return out;
}

function collectOpColumns(op: SpecOperation, add: (c: unknown) => void): void {
  const p = paramsOf(op);
  asStringList(p.group_by).forEach(add);
  asStringList(p.by).forEach(add);
  asStringList(p.join_key).forEach(add);
  asStringList(p.key).forEach(add);
  asStringList(p.index).forEach(add);
  asStringList(p.columns).forEach(add);
  asStringList(p.values).forEach(add);
  asStringList(p.dedupe_key).forEach(add); // concat-merge dedupe key
  asStringList(p.id_vars).forEach(add);     // unpivot id_vars (kept as identifiers)
  asStringList(p.value_vars).forEach(add);  // unpivot value_vars (columns to unfold)
  if (Array.isArray(p.aggregations)) {
    for (const a of p.aggregations) { const r = asRecord(a); if (r) add(r.field); }
  }
  if (Array.isArray(p.derivations)) {
    for (const d of p.derivations) { const r = asRecord(d); if (r) { add(r.as); add(r.field); } }
  }
  if (Array.isArray(p.rules)) {
    for (const raw of p.rules) {
      const r = asRecord(raw);
      if (!r) continue;
      add(r.field); add(r.column); add(r.as);
      asStringList(r.key).forEach(add); // dedupe rule key
      const m = asRecord(r.map); // rename rule map: old (keys) + new (values)
      if (m) for (const [k, v] of Object.entries(m)) { add(k); add(v); }
    }
  }
}

// ── roundTripCheck: dev-only invariant assert (the gate's logic IS the production guard) ──
/** DEV-only invariant: the production gate (`canEditAsPicker`) PROVES round-trip identity
 *  before returning true, so any row this fn raises as `editable` is, by construction, a
 *  byte-identical round-trip. This re-derives `editable` independently and warns if a
 *  supposedly-editable row fails the round-trip (a regression). Never throws; no-op outside DEV. */
export function roundTripCheck(op: SpecOperation): boolean {
  const isDev = typeof import.meta !== 'undefined' && !!(import.meta as { env?: { DEV?: boolean } }).env?.DEV;
  if (!isDev) return true;
  const raised = raiseOp(op);
  let ok = true;
  for (const r of raised) {
    if (!r.editable || !r.verb) continue;
    const next = applyPickerEditToLowered(op, r.verb, r.intake.params, r.ruleIndex);
    if (!deepEqual(next, op)) {
      ok = false;
      // Dev guard: canEditAsPicker said editable but the no-op round-trip is not identity — a regression.
      // eslint-disable-next-line no-console
      console.warn(
        `[agentOpAdapter] editable/identity DRIFT op=${op.id} verb=${r.verb}`,
        { before: op, after: next },
      );
    }
  }
  return ok;
}

function deepEqual(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (typeof a !== typeof b) return false;
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) return false;
    return a.every((x, i) => deepEqual(x, b[i]));
  }
  const ra = asRecord(a);
  const rb = asRecord(b);
  if (ra && rb) {
    const ka = Object.keys(ra);
    const kb = Object.keys(rb);
    if (ka.length !== kb.length) return false;
    return ka.every((k) => deepEqual(ra[k], rb[k]));
  }
  return false;
}
