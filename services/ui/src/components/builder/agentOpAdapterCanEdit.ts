// canEdit CHEAP pre-filters (per verb/rule) for the ONE shared op-chain adapter.
//
// Split out of agentOpAdapterShapes.ts purely for the 500-LOC code-health guardrail
// (rules.md §6); NOT a second edit surface (rules.md §3.5).
// These are NOT the final authority — the deepEqual round-trip in agentOpAdapter.ts is.
// They short-circuit the obvious read-only cases and document the per-kind editable intent.
// Re-exported by agentOpAdapterShapes.ts so every existing importer stays unchanged.
//
// Pure TS: no I/O, no React, no api.
import { NORMALIZE_TOKENS, type Verb } from './agentOpAdapterShapes';

export function canEditNormalizeRule(rule: Record<string, unknown> | null): boolean {
  if (!rule || rule.type !== 'normalize') return false;
  if (typeof rule.field !== 'string' || !rule.field.trim()) return false;
  const ops = rule.ops;
  if (!Array.isArray(ops) || ops.length === 0) return false;
  return ops.every((o) => typeof o === 'string' && NORMALIZE_TOKENS.has(o));
}

/** A ``dedupe`` rule is picker-editable when ``key`` (if present) is a string array and
 *  ``strategy`` (if present) is a known enum. A bare {type:dedupe} is editable (round-trips). */
export function canEditDedupeRule(rule: Record<string, unknown> | null): boolean {
  if (!rule || rule.type !== 'dedupe') return false;
  if (rule.key !== undefined && !(Array.isArray(rule.key) && rule.key.every((k) => typeof k === 'string'))) return false;
  if (rule.strategy !== undefined && rule.strategy !== 'keep_first' && rule.strategy !== 'keep_last') return false;
  return true;
}

/** A ``rename`` rule is picker-editable when ``map`` is a plain object. A non-string value
 *  survives this cheap check but is dropped by lowerRenameRule -> the round-trip catches it. */
export function canEditRenameRule(rule: Record<string, unknown> | null): boolean {
  if (!rule || rule.type !== 'rename') return false;
  const map = rule.map;
  return map !== null && typeof map === 'object' && !Array.isArray(map);
}

/** A ``cast`` rule is picker-editable when ``field``/``to_type`` are strings (possibly
 *  empty — a fresh cast opens editable and is refined before save) and ``format`` (if
 *  present) is a string. An extra sibling is dropped by lowerCastRule -> read-only. */
export function canEditCastRule(rule: Record<string, unknown> | null): boolean {
  if (!rule || rule.type !== 'cast') return false;
  if (typeof rule.field !== 'string') return false;
  if (typeof rule.to_type !== 'string') return false;
  if (rule.format !== undefined && typeof rule.format !== 'string') return false;
  return true;
}

/** A row-filter rule is picker-editable ONLY in the STRUCTURED ``conditions`` form: a
 *  keep_rows/drop_rows with a non-empty object-only ``conditions`` array and NO ``predicate``
 *  (the predicate/raw form stays read-only). The round-trip then proves byte-identity. */
export function canEditFilterRule(rule: Record<string, unknown> | null): boolean {
  if (!rule || (rule.type !== 'keep_rows' && rule.type !== 'drop_rows')) return false;
  if (rule.predicate !== undefined) return false;
  const conditions = rule.conditions;
  if (!Array.isArray(conditions) || conditions.length === 0) return false;
  return conditions.every((c) => c !== null && typeof c === 'object' && !Array.isArray(c));
}

/** Dispatch the cheap pre-filter for a transform RULE by its verb. */
export function canEditTransformRule(rule: Record<string, unknown>, verb: Verb): boolean {
  switch (verb) {
    case 'normalize': return canEditNormalizeRule(rule);
    case 'dedupe': return canEditDedupeRule(rule);
    case 'rename': return canEditRenameRule(rule);
    case 'cast': return canEditCastRule(rule);
    case 'filter': return canEditFilterRule(rule);
    default: return false;
  }
}
