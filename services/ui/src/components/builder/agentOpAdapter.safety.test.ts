import { describe, it, expect } from 'vitest';
import { raiseOp, canEditAsPicker, applyPickerEditToLowered, lowerVerbBack, agentSpecColumns, freshSpecOp, type Verb } from '@/components/builder/agentOpAdapter';
import type { AgentSpec, SpecOperation } from '@/types/agent-spec';

// ── The !248-class SILENT-CORRUPTION cases. Each op carries a key the friendly picker
// does NOT edit; the lower* fns rebuild params from the picker's KNOWN keys, so a NO-OP
// save (open → Save, no change) would DROP / REORDER / RESHAPE that key = silent data
// corruption. The deepEqual round-trip gate MUST mark every one of these read-only.
// (Adversarial-tester recommendation — these are PERMANENT assertions.) ──────────────────
describe('agentOpAdapter — !248-class silent-corruption ops are READ-ONLY', () => {
  it('C1: aggregate agg entry with an extra `dropna:false` is read-only (key dropped)', () => {
    // lowerGroup rebuilds each agg as {field,func,as} only → dropna silently dropped.
    const op: SpecOperation = {
      id: 'C1', kind: 'aggregate',
      params: { group_by: ['k'], aggregations: [{ field: 'amount', func: 'sum', as: 'sum_amount', dropna: false }] },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C2: aggregate with top-level `having` + `sort` is read-only (both dropped)', () => {
    const op: SpecOperation = {
      id: 'C2', kind: 'aggregate',
      params: {
        group_by: ['k'],
        aggregations: [{ field: 'amount', func: 'sum', as: 'sum_amount' }],
        having: 'sum_amount>0',
        sort: ['sum_amount'],
      },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C3: aggregate with TWO aggs on the SAME field (sum + mean) is read-only (map collapse DELETES a column)', () => {
    // raiseGroup builds an {field:func} MAP → the second amount-key overwrites the first
    // (last-wins) → re-lower emits ONE agg → a whole output column silently vanishes. WORST.
    const op: SpecOperation = {
      id: 'C3', kind: 'aggregate',
      params: {
        group_by: ['k'],
        aggregations: [
          { field: 'amount', func: 'sum', as: 'sum_amount' },
          { field: 'amount', func: 'mean', as: 'mean_amount' },
        ],
      },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C4: aggregate list REORDER (z before a) is read-only (round-trip re-sorts)', () => {
    // lowerGroup sorts agg by field; a stored non-sorted list would be silently reordered.
    const op: SpecOperation = {
      id: 'C4', kind: 'aggregate',
      params: {
        group_by: ['k'],
        aggregations: [
          { field: 'z_col', func: 'count', as: 'count_z_col' },
          { field: 'a_col', func: 'sum', as: 'sum_a_col' },
        ],
      },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C5: pivot with fill_value/dropna/margins is read-only (all three dropped)', () => {
    const op: SpecOperation = {
      id: 'C5', kind: 'pivot',
      params: {
        index: ['a'], columns: ['b'], values: ['c'], aggfunc: 'sum',
        fill_value: 0, dropna: false, margins: true,
      },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C6: pivot with a SCALAR index (not array) is read-only (shape coercion str→[str])', () => {
    const op: SpecOperation = {
      id: 'C6', kind: 'pivot',
      params: { index: 'a', columns: ['b'], values: ['c'], aggfunc: 'sum' },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C7: derive_column with on_error/dtype siblings is read-only (siblings dropped)', () => {
    const op: SpecOperation = {
      id: 'C7', kind: 'derive_column',
      params: { derivations: [{ as: 'CL', expr: 'a - b' }], on_error: 'null', dtype: 'decimal' },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C8: derive_column with a top-level `note` is read-only (note dropped)', () => {
    const op: SpecOperation = {
      id: 'C8', kind: 'derive_column',
      params: { derivations: [{ as: 'CL', expr: 'a - b' }], note: 'business rule BR-07' },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C9: join with suffixes + validate:1:1 is read-only (both dropped)', () => {
    const op: SpecOperation = {
      id: 'C9', kind: 'merge',
      params: { mode: 'join', join_how: 'left', join_key: ['k'], suffixes: ['_x', '_y'], validate: '1:1' },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C10: reconcile with output_ref + mode:anti is read-only (both dropped)', () => {
    const op: SpecOperation = {
      id: 'C10', kind: 'reconcile',
      params: { left_ref: 'T1', right_ref: 'T2', key: ['k'], output_ref: 'diff', mode: 'anti' },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C11: normalize rule with an on_error sibling is read-only (rule key dropped)', () => {
    const op: SpecOperation = {
      id: 'C11', kind: 'transform',
      params: { rules: [{ type: 'normalize', field: 'E', ops: ['trim'], on_error: 'skip' }] },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C12: normalize with a date_format but NO `date` op is read-only (date_format dropped)', () => {
    // lowerNormalizeRule only carries date_format when ops includes 'date' → it would vanish.
    const op: SpecOperation = {
      id: 'C12', kind: 'transform',
      params: { rules: [{ type: 'normalize', field: 'E', ops: ['trim'], date_format: 'dd/MM/yyyy' }] },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C13: normalize with `as` === field is read-only (lower drops the equal-to-field as)', () => {
    // lowerNormalizeRule only re-emits `as` when as!==field → a stored as===field would vanish.
    const op: SpecOperation = {
      id: 'C13', kind: 'transform',
      params: { rules: [{ type: 'normalize', field: 'E', ops: ['trim'], as: 'E' }] },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C15: pivot with a NON-STRING aggfunc (123) is read-only (retyped to "sum")', () => {
    const op: SpecOperation = {
      id: 'C15', kind: 'pivot',
      params: { index: ['a'], columns: ['b'], values: ['c'], aggfunc: 123 },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C19: pivot with a SCALAR values (not array) is read-only (shape coercion)', () => {
    const op: SpecOperation = {
      id: 'C19', kind: 'pivot',
      params: { index: ['a'], columns: ['b'], values: 'c', aggfunc: 'sum' },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C23: an EMPTY pivot {} is read-only (round-trip would FABRICATE index/columns/values/aggfunc)', () => {
    const op: SpecOperation = { id: 'C23', kind: 'pivot', params: {} };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C24: unpivot with an EMPTY value_vars: [] is read-only (round-trip DROPS the empty list)', () => {
    // lowerUnpivot only emits value_vars when non-empty (mirroring the BE op's
    // "empty value_vars = auto" convention). An explicit ``value_vars: []`` therefore
    // fails the round-trip → read-only, so the advanced editor can preserve it.
    const op: SpecOperation = {
      id: 'C24', kind: 'unpivot',
      params: { id_vars: ['k'], value_vars: [] },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C25: unpivot with an UNKNOWN sibling key is read-only (round-trip drops it)', () => {
    const op: SpecOperation = {
      id: 'C25', kind: 'unpivot',
      params: { id_vars: ['k'], value_vars: ['a'], suffix: '_x' },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C26: unpivot with EMPTY id_vars: [] IS editable (round-trip preserves the empty list — the picker draft state)', () => {
    // A freshly-inserted unpivot opens with id_vars=[] so the picker asks the user to
    // fill it. The empty-list draft MUST round-trip so the picker stays editable while
    // the user picks the identifier column.
    const op: SpecOperation = { id: 'C26', kind: 'unpivot', params: { id_vars: [] } };
    expect(canEditAsPicker(op)).toBe(true);
  });

  it('C27: unpivot with a non-list id_vars is read-only (round-trip would coerce to list)', () => {
    const op: SpecOperation = {
      id: 'C27', kind: 'unpivot',
      params: { id_vars: 'k', value_vars: ['a'] },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });
});

// ── The 7 cases that ALREADY behaved safely and MUST KEEP behaving — 4 read-only
// (correctly), 3 identity-editable. Locked so the gate change doesn't regress them. ──────
describe('agentOpAdapter — safe cases that MUST stay (3 editable identity, 4 read-only)', () => {
  it('C14: derive free-expr col[..]-col[..] is IDENTITY → editable', () => {
    const op: SpecOperation = {
      id: 'C14', kind: 'derive_column',
      params: { derivations: [{ as: 'Chênh lệch', expr: "col['Số tiền A'] - col['Số tiền B']" }] },
    };
    expect(canEditAsPicker(op)).toBe(true);
  });

  it('C16: multi-KEY same-name join is IDENTITY → editable', () => {
    const op: SpecOperation = {
      id: 'C16', kind: 'merge', input_ref: ['a', 'b'],
      params: { mode: 'join', join_how: 'inner', join_key: ['k1', 'k2'] },
    };
    expect(canEditAsPicker(op)).toBe(true);
  });

  it('C17: multi-KEY reconcile is IDENTITY → editable', () => {
    const op: SpecOperation = {
      id: 'C17', kind: 'reconcile',
      params: { left_ref: 'T1', right_ref: 'T2', key: ['k1', 'k2'] },
    };
    expect(canEditAsPicker(op)).toBe(true);
  });

  it('C18: mixed-as aggregate (one func_field, one custom) is read-only', () => {
    const op: SpecOperation = {
      id: 'C18', kind: 'aggregate',
      params: {
        group_by: ['k'],
        aggregations: [
          { field: 'amount', func: 'sum', as: 'sum_amount' },
          { field: 'qty', func: 'count', as: 'so_dong' },
        ],
      },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C20: free-expr predicate (filter) is read-only', () => {
    const op: SpecOperation = {
      id: 'C20', kind: 'transform',
      params: { rules: [{ type: 'drop_rows', predicate: 'expr: amount == null' }] },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C21: unknown rule type is read-only', () => {
    const op: SpecOperation = {
      id: 'C21', kind: 'transform', params: { rules: [{ type: 'frobnicate', field: 'x' }] },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('C22: nested fetch op is read-only', () => {
    const op: SpecOperation = {
      id: 'C22', kind: 'fetch',
      params: { source: 'api', auth: { mode: 'oauth2', client_id: 'x' }, retries: 3 },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });
});

describe('agentSpecColumns — per-agent column suggestions (no fetch)', () => {
  const spec: AgentSpec = {
    agent_id: 'a', name: 'An X', archetype: 'transform', mission: 'm',
    inputs: [{ name: 'src', type: 'table', schema: { col_a: 'string', col_b: 'number' } }],
    outputs: [{ name: 'out', type: 'table', schema: { col_c: 'string' } }],
    operations: [
      { id: 'op1', kind: 'aggregate', params: { group_by: ['col_a'], aggregations: [{ field: 'col_b', func: 'sum', as: 'sum_col_b' }] } },
      { id: 'op2', kind: 'transform', params: { rules: [{ type: 'normalize', field: 'col_d', ops: ['trim'] }] } },
    ],
    acceptance_criteria: [], version: 1,
  };

  it('unions inputs/outputs schema keys + referenced op columns, deduped + order-stable', () => {
    const cols = agentSpecColumns(spec);
    expect(cols).toContain('col_a');
    expect(cols).toContain('col_b');
    expect(cols).toContain('col_c');
    expect(cols).toContain('col_d'); // referenced inside an op's normalize rule
    // deduped (col_a appears in both schema + group_by)
    expect(cols.filter((c) => c === 'col_a')).toHaveLength(1);
  });

  it('returns [] for a spec with no schemas and no op columns (sparse, never crashes)', () => {
    const sparse: AgentSpec = {
      agent_id: 'b', name: 'An Y', archetype: 'fetch', mission: 'm',
      inputs: [{ name: 'src', type: 'table' }], outputs: [{ name: 'out', type: 'table' }],
      operations: [{ id: 'f', kind: 'fetch', params: { source: 'api' } }],
      acceptance_criteria: [], version: 1,
    };
    expect(agentSpecColumns(sparse)).toEqual([]);
  });
});

describe('freshSpecOp — fresh minimal op factory (shared add-op shape)', () => {
  it('produces a fresh unique id and the correct lowered kind per verb', () => {
    expect(freshSpecOp('join').kind).toBe('merge');
    expect(freshSpecOp('group').kind).toBe('aggregate');
    expect(freshSpecOp('derive').kind).toBe('derive_column');
    expect(freshSpecOp('normalize').kind).toBe('transform');
    expect(freshSpecOp('reconcile').kind).toBe('reconcile');
    expect(freshSpecOp('pivot').kind).toBe('pivot');
    expect(freshSpecOp('unpivot').kind).toBe('unpivot');
    expect((freshSpecOp('unpivot').params as { id_vars: string[] }).id_vars).toEqual([]);
    expect(freshSpecOp('filter').kind).toBe('transform');
    expect(freshSpecOp('merge').kind).toBe('merge');
    expect(freshSpecOp('dedupe').kind).toBe('transform');
    expect(freshSpecOp('rename').kind).toBe('transform');
    expect(freshSpecOp('cast').kind).toBe('transform');
    const a = freshSpecOp('join');
    const b = freshSpecOp('join');
    expect(a.id).toMatch(/^op_/);
    expect(a.id).not.toBe(b.id); // fresh + unique on every call
  });

  it('a seeded editable kind (join / reconcile / pivot / merge / dedupe / rename / cast / filter) round-trips', () => {
    // Each empty lowered seed IS a provable round-trip identity → opens picker-editable
    // (refined by the user, validated on save).
    for (const verb of ['join', 'reconcile', 'pivot', 'unpivot', 'merge', 'dedupe', 'rename', 'cast', 'filter']) {
      expect(canEditAsPicker(freshSpecOp(verb)), `fresh ${verb}`).toBe(true);
    }
  });
});

// ── P3 (teams-wizard-coherence) — every NEW common op is friendly-editable AND round-trips
// byte-for-byte: merge-concat, dedupe, rename, cast, filter(conditions). Open + no-op save
// reproduces op.params exactly; a non-round-trippable variant stays read-only. ───────────
describe('agentOpAdapter — P3 picker coverage: round-trip IDENTITY (new editable set)', () => {
  const rule0 = (op: SpecOperation) => (op.params!.rules as Record<string, unknown>[])[0];
  const P3: Array<{ name: string; op: SpecOperation; verb: Verb; perRule: boolean }> = [
    { name: 'merge-concat (full)', verb: 'merge', perRule: false,
      op: { id: 'm1', kind: 'merge', input_ref: ['a', 'b'], params: { mode: 'concat', expected_parts: 6, on_missing_part: 'warn', dedupe_key: ['txn_id'], dedupe_strategy: 'keep_first' } } },
    { name: 'merge-concat (bare)', verb: 'merge', perRule: false,
      op: { id: 'm2', kind: 'merge', input_ref: ['a', 'b'], params: { mode: 'concat' } } },
    { name: 'merge-concat (expected_parts + dedupe_key only)', verb: 'merge', perRule: false,
      op: { id: 'm3', kind: 'merge', input_ref: ['a', 'b'], params: { mode: 'concat', expected_parts: 2, dedupe_key: ['k'] } } },
    { name: 'dedupe (key + strategy)', verb: 'dedupe', perRule: true,
      op: { id: 'd1', kind: 'transform', input_ref: 'in', params: { rules: [{ type: 'dedupe', key: ['sku'], strategy: 'keep_first' }] } } },
    { name: 'dedupe (bare)', verb: 'dedupe', perRule: true,
      op: { id: 'd2', kind: 'transform', params: { rules: [{ type: 'dedupe' }] } } },
    { name: 'rename', verb: 'rename', perRule: true,
      op: { id: 'r1', kind: 'transform', params: { rules: [{ type: 'rename', map: { 'Mã GD': 'txn_id', 'Số tiền': 'amount' } }] } } },
    { name: 'cast (no format)', verb: 'cast', perRule: true,
      op: { id: 'c1', kind: 'transform', params: { rules: [{ type: 'cast', field: 'amount', to_type: 'decimal(18,2)' }] } } },
    { name: 'cast (with format)', verb: 'cast', perRule: true,
      op: { id: 'c2', kind: 'transform', params: { rules: [{ type: 'cast', field: 'txn_date', to_type: 'date', format: '%d/%m/%Y' }] } } },
    { name: 'filter conditions (drop, all)', verb: 'filter', perRule: true,
      op: { id: 'f1', kind: 'transform', params: { rules: [{ type: 'drop_rows', conditions: [{ column: 'amount', op: '==', value: 0 }], match: 'all' }] } } },
    { name: 'filter conditions (keep, any, multi, ci)', verb: 'filter', perRule: true,
      op: { id: 'f2', kind: 'transform', params: { rules: [{ type: 'keep_rows', conditions: [{ column: 'TenSP', op: 'contains', value: 'vật phẩm', ci: true }, { column: 'TenSP', op: 'contains', value: 'cục nóng', ci: true }], match: 'any' }] } } },
  ];

  for (const { name, op, verb, perRule } of P3) {
    it(`${name}: canEditAsPicker === true`, () => {
      expect(canEditAsPicker(op, perRule ? rule0(op) : undefined)).toBe(true);
    });

    it(`${name}: open + no-op save reproduces op.params byte-for-byte`, () => {
      const rows = raiseOp(op);
      const row = rows.find((r) => r.editable);
      expect(row, `${name} should raise an editable row`).toBeTruthy();
      expect(row!.verb).toBe(verb);
      const next = applyPickerEditToLowered(op, verb, row!.intake.params, row!.ruleIndex);
      expect(next.params).toEqual(op.params); // byte-identical round-trip
      expect(next.id).toBe(op.id);
      expect(next.input_ref).toEqual(op.input_ref);
    });
  }

  it('a REAL merge edit re-lowers in canonical order (expected_parts change)', () => {
    const op = P3[0].op;
    const next = applyPickerEditToLowered(op, 'merge', { ...(op.params as Record<string, unknown>), expected_parts: 3 });
    expect(next.params).toEqual({ mode: 'concat', expected_parts: 3, on_missing_part: 'warn', dedupe_key: ['txn_id'], dedupe_strategy: 'keep_first' });
  });

  it('a REAL cast edit re-lowers {type, field, to_type, format} (to_type change)', () => {
    const op = P3[7].op; // cast with format
    const next = applyPickerEditToLowered(op, 'cast', { field: 'txn_date', to_type: 'datetime', format: '%d/%m/%Y' }, 0);
    expect((next.params!.rules as Array<Record<string, unknown>>)[0]).toEqual({ type: 'cast', field: 'txn_date', to_type: 'datetime', format: '%d/%m/%Y' });
  });

  it('a REAL filter edit re-lowers {type, conditions, match} with NO predicate (drop→keep)', () => {
    const op = P3[8].op;
    const next = applyPickerEditToLowered(op, 'filter', { mode: 'keep', match: 'all', conditions: [{ column: 'amount', op: '==', value: 0 }] }, 0);
    expect((next.params!.rules as Array<Record<string, unknown>>)[0]).toEqual({ type: 'keep_rows', conditions: [{ column: 'amount', op: '==', value: 0 }], match: 'all' });
  });
});

describe('agentOpAdapter — P3 non-round-trippable variants stay READ-ONLY', () => {
  const ro = (op: SpecOperation) => expect(canEditAsPicker(op)).toBe(false);
  it('dedupe with an extra sibling key is read-only (sibling dropped on re-lower)', () =>
    ro({ id: 'x', kind: 'transform', params: { rules: [{ type: 'dedupe', key: ['k'], strategy: 'keep_first', dropna: true }] } }));
  it('dedupe with a non-string key is read-only', () =>
    ro({ id: 'x', kind: 'transform', params: { rules: [{ type: 'dedupe', key: [1, 2] }] } }));
  it('dedupe with an unknown strategy is read-only', () =>
    ro({ id: 'x', kind: 'transform', params: { rules: [{ type: 'dedupe', key: ['k'], strategy: 'keep_max' }] } }));
  it('rename with a non-string value is read-only (lower drops it)', () =>
    ro({ id: 'x', kind: 'transform', params: { rules: [{ type: 'rename', map: { a: 1 } }] } }));
  it('cast with an extra sibling (on_error) is read-only', () =>
    ro({ id: 'x', kind: 'transform', params: { rules: [{ type: 'cast', field: 'a', to_type: 'int', on_error: 'null' }] } }));
  it('cast MISSING to_type is read-only', () =>
    ro({ id: 'x', kind: 'transform', params: { rules: [{ type: 'cast', field: 'a' }] } }));
  it('filter predicate-only is read-only (raw escape-hatch)', () =>
    ro({ id: 'x', kind: 'transform', params: { rules: [{ type: 'drop_rows', predicate: 'expr: a == null' }] } }));
  it('filter conditions WITHOUT match is read-only (picker would inject match)', () =>
    ro({ id: 'x', kind: 'transform', params: { rules: [{ type: 'drop_rows', conditions: [{ column: 'a', op: '==', value: 0 }] }] } }));
  it('filter with an EMPTY conditions array is read-only', () =>
    ro({ id: 'x', kind: 'transform', params: { rules: [{ type: 'keep_rows', conditions: [], match: 'all' }] } }));
  it('filter with a NON-OBJECT condition is read-only', () =>
    ro({ id: 'x', kind: 'transform', params: { rules: [{ type: 'keep_rows', conditions: [null], match: 'all' }] } }));
  it('filter with BOTH conditions AND predicate is read-only', () =>
    ro({ id: 'x', kind: 'transform', params: { rules: [{ type: 'drop_rows', conditions: [{ column: 'a', op: '==', value: 0 }], match: 'all', predicate: 'expr: a == 0' }] } }));
  it('concat-merge with an unknown sibling key is read-only', () =>
    ro({ id: 'x', kind: 'merge', params: { mode: 'concat', custom: 1 } }));
  it('a multi-rule transform (dedupe + cast) stays read-only (1:1 op→card model)', () =>
    ro({ id: 'x', kind: 'transform', params: { rules: [{ type: 'dedupe', key: ['k'] }, { type: 'cast', field: 'a', to_type: 'int' }] } }));
});

// ── TD-0029: adapter must carry the extractor-emitted SIDECAR fields so an intake-built
// derive/join stays picker-editable (friendly-first, rules.md §3.5).
// Dropping `_vec` (derive vectorised-compute descriptor) or `expected_parts` (join ≥2-input
// fan-in guard) on the round-trip made the op wrongly read-only — the An Hương / An Khánh
// lock-out this batch closes. Fixtures mirror services/runtime/ai/_intake_build_transforms.py
// (the derive `_vec` shape is byte-verified in services/tests/test_intake_builder.py). ─────
describe('agentOpAdapter — TD-0029 extractor sidecar fields keep the op editable', () => {
  it('derive_column carrying `_vec` is EDITABLE and round-trips byte-for-byte', () => {
    const op: SpecOperation = {
      id: 'op_d_vec', kind: 'derive_column', input_ref: 'in',
      params: {
        derivations: [{
          as: 'CL',
          expr: 'num(col["sum_Tiền chưa VAT"]) - num(col["sum_Tiền VAT"])',
          _vec: { op: '-', left: 'sum_Tiền chưa VAT', right: 'sum_Tiền VAT' },
        }],
      },
    };
    expect(canEditAsPicker(op)).toBe(true);
    const rows = raiseOp(op);
    const row = rows.find((r) => r.editable);
    expect(row?.verb).toBe('derive');
    const next = applyPickerEditToLowered(op, 'derive', row!.intake.params, row!.ruleIndex);
    expect(next.params).toEqual(op.params); // _vec preserved on the no-op round-trip
  });

  it('a REAL derive expr edit DROPS `_vec` (no stale vectorised descriptor)', () => {
    // The DerivePicker free-mode write is {as, kind:'expr', expr} — no `_vec`. A changed
    // expr must NOT keep the old `_vec` (that would silently compute the wrong vectorised
    // result). lowerDerive re-adds `_vec` ONLY on the derivations-list identity branch.
    const edited = lowerVerbBack('derive', { as: 'CL', kind: 'expr', expr: 'num(a) + num(b)' });
    expect(edited).toEqual({ derivations: [{ as: 'CL', expr: 'num(a) + num(b)' }] });
    expect((edited.derivations as Array<Record<string, unknown>>)[0]._vec).toBeUndefined();
  });

  it('join carrying `expected_parts` (≥2-input fan-in guard) is EDITABLE and round-trips', () => {
    const op: SpecOperation = {
      id: 'op_j_parts', kind: 'merge', input_ref: ['a', 'b'],
      params: { mode: 'join', join_how: 'inner', join_key: ['MAP'], expected_parts: 2 },
    };
    expect(canEditAsPicker(op)).toBe(true);
    const rows = raiseOp(op);
    const row = rows.find((r) => r.editable);
    expect(row?.verb).toBe('join');
    const next = applyPickerEditToLowered(op, 'join', row!.intake.params, row!.ruleIndex);
    expect(next.params).toEqual(op.params); // expected_parts preserved
  });

  it('a REAL join-key edit KEEPS `expected_parts` (wiring count unchanged by a key edit)', () => {
    // The JoinPicker onPatch spreads op.params (the raised shape now includes
    // expected_parts) so a key change rides it through unchanged.
    const lowered = lowerVerbBack('join', { on: ['OrderCode'], how: 'left', expected_parts: 3 });
    expect(lowered).toEqual({ mode: 'join', join_how: 'left', join_key: ['OrderCode'], expected_parts: 3 });
  });

  it('join WITHOUT expected_parts still round-trips (no fabricated key)', () => {
    const op: SpecOperation = {
      id: 'op_j_plain', kind: 'merge', input_ref: ['a', 'b'],
      params: { mode: 'join', join_how: 'left', join_key: ['k'] },
    };
    expect(canEditAsPicker(op)).toBe(true);
    const lowered = lowerVerbBack('join', { on: ['k'], how: 'left' });
    expect(lowered).toEqual({ mode: 'join', join_how: 'left', join_key: ['k'] });
    expect((lowered as Record<string, unknown>).expected_parts).toBeUndefined();
  });

  it('derive with `_vec` PLUS an unknown sibling key stays read-only (honest)', () => {
    const op: SpecOperation = {
      id: 'op_d_x', kind: 'derive_column',
      params: {
        derivations: [{ as: 'CL', expr: 'a - b', _vec: { op: '-', left: 'a', right: 'b' } }],
        on_error: 'null',
      },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });
});
