import { describe, it, expect } from 'vitest';
import {
  raiseOp,
  canEditAsPicker,
  applyPickerEditToLowered,
  lowerVerbBack,
  type Verb,
} from '@/components/builder/agentOpAdapter';
import type { SpecOperation } from '@/types/agent-spec';

// ── The BE-produced lowered ops (byte-mirrored from services/runtime/ai/_intake_build_
// transforms.py — confirmed via a python dump of _build_transform_op). The round-trip
// identity test locks these so a future BE divergence fails CI. ─────────────────────────
const BE_OPS: Record<string, { op: SpecOperation; verb: Verb }> = {
  normalize: {
    verb: 'normalize',
    op: {
      id: 'op_n', kind: 'transform', input_ref: 'in',
      params: { rules: [{ type: 'normalize', field: 'E', ops: ['date'], date_format: 'dd/MM/yyyy' }] },
    },
  },
  derive: {
    verb: 'derive',
    op: { id: 'op_d', kind: 'derive_column', input_ref: 'in', params: { derivations: [{ as: 'CL', expr: 'a - b' }] } },
  },
  group: {
    verb: 'group',
    op: {
      id: 'op_g', kind: 'aggregate', input_ref: 'in',
      params: { group_by: ['Số HĐ'], aggregations: [{ field: 'amount', func: 'sum', as: 'sum_amount' }] },
    },
  },
  join: {
    verb: 'join',
    op: { id: 'op_j', kind: 'merge', input_ref: ['a', 'b'], params: { mode: 'join', join_how: 'left', join_key: ['k'] } },
  },
  reconcile: {
    verb: 'reconcile',
    op: { id: 'op_r', kind: 'reconcile', params: { left_ref: 'T1', right_ref: 'T2', key: ['k'] } },
  },
  pivot: {
    verb: 'pivot',
    op: { id: 'op_p', kind: 'pivot', input_ref: 'in', params: { index: ['a'], columns: ['b'], values: ['c'], aggfunc: 'sum' } },
  },
  // Full unpivot: id_vars + explicit value_vars + var/value names + dropna — every
  // field the picker surfaces. A no-op save must reproduce this byte-identically.
  unpivot_full: {
    verb: 'unpivot',
    op: {
      id: 'op_up_full', kind: 'unpivot', input_ref: 'in',
      params: {
        id_vars: ['Mã NV'],
        value_vars: ['Thứ 2 06/07/2026', 'Thứ 3 07/07/2026'],
        var_name: 'Ngày',
        value_name: 'Ca',
        dropna: true,
      },
    },
  },
  // Bare unpivot: id_vars only — the "auto value_vars" case (op default kicks in). The
  // deepEqual round-trip must accept this exact shape so a fresh op stays editable.
  unpivot_bare: {
    verb: 'unpivot',
    op: {
      id: 'op_up_bare', kind: 'unpivot', input_ref: 'in',
      params: { id_vars: ['k'] },
    },
  },
};

describe('agentOpAdapter — round-trip IDENTITY (editable set)', () => {
  for (const [name, { op, verb }] of Object.entries(BE_OPS)) {
    it(`${name}: lowered -> raise -> no-op edit -> lower === original lowered`, () => {
      const rows = raiseOp(op);
      // Exactly one editable row for each of these single-op fixtures.
      const editable = rows.find((r) => r.editable);
      expect(editable, `${name} should raise an editable row`).toBeTruthy();
      expect(editable!.verb).toBe(verb);
      // Re-lower the picker's CURRENT (un-edited) params: must equal the original op params.
      const next = applyPickerEditToLowered(op, verb, editable!.intake.params, editable!.ruleIndex);
      expect(next.params).toEqual(op.params);
      // id / input_ref preserved.
      expect(next.id).toBe(op.id);
      expect(next.input_ref).toEqual(op.input_ref);
    });

    it(`${name}: canEditAsPicker === true`, () => {
      expect(canEditAsPicker(op)).toBe(true);
    });
  }
});

describe('agentOpAdapter — non-editable ops fall to read-only', () => {
  it('keep_rows/drop_rows free-expr predicate is NOT editable (lossy reverse-map)', () => {
    const op: SpecOperation = {
      id: 'op_clean', kind: 'transform',
      params: { rules: [{ type: 'drop_rows', predicate: 'expr: txn_id == null or amount == null' }] },
    };
    expect(canEditAsPicker(op)).toBe(false);
    expect(raiseOp(op).every((r) => !r.editable)).toBe(true);
  });

  it('heterogeneous transform (rename+cast+cast — golden op_normalize) is read-only', () => {
    const op: SpecOperation = {
      id: 'op_normalize', kind: 'transform',
      params: {
        rules: [
          { type: 'rename', map: { 'Mã GD': 'txn_id' } },
          { type: 'cast', field: 'amount', to_type: 'decimal(18,2)' },
          { type: 'cast', field: 'txn_date', to_type: 'date', format: '%d/%m/%Y' },
        ],
      },
    };
    expect(canEditAsPicker(op)).toBe(false);
    // raiseOp explodes per-rule, but NONE are editable (multi-rule guard).
    const rows = raiseOp(op);
    expect(rows).toHaveLength(3);
    expect(rows.every((r) => !r.editable)).toBe(true);
  });

  it('a single normalize rule SHARING the op with siblings is NOT editable', () => {
    const op: SpecOperation = {
      id: 'op_mixed', kind: 'transform',
      params: {
        rules: [
          { type: 'normalize', field: 'E', ops: ['trim'] },
          { type: 'rename', map: { a: 'b' } },
        ],
      },
    };
    expect(canEditAsPicker(op)).toBe(false);
    expect(raiseOp(op).every((r) => !r.editable)).toBe(true);
  });

  it('aggregate with a CUSTOM `as` (not func_field) is read-only', () => {
    const op: SpecOperation = {
      id: 'op_g2', kind: 'aggregate',
      params: { group_by: ['k'], aggregations: [{ field: 'amount', func: 'sum', as: 'tong_tien' }] },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('aggregate MISSING `as` is read-only (re-lower would ADD as=func_field)', () => {
    const op: SpecOperation = {
      id: 'op_g3', kind: 'aggregate',
      params: { group_by: ['k'], aggregations: [{ field: 'amount', func: 'sum' }] },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('asymmetric join (left_on/right_on) is read-only (no JoinPicker field)', () => {
    const op: SpecOperation = {
      id: 'op_j2', kind: 'merge',
      params: { mode: 'join', join_how: 'inner', left_on: ['Số RSA'], right_on: ['OrderCode'] },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('join with key_normalize is read-only (would be dropped on re-lower)', () => {
    const op: SpecOperation = {
      id: 'op_j3', kind: 'merge',
      params: { mode: 'join', join_how: 'inner', join_key: ['k'], key_normalize: ['strip_apostrophe'] },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  it('concat-merge with an UNKNOWN sibling key is read-only (round-trip drops it)', () => {
    // P3 makes a clean concat editable (see the P3 suite); a concat carrying a key the
    // MergePicker does not edit still fails the round-trip → read-only (no lossy save).
    const op: SpecOperation = {
      id: 'op_m', kind: 'merge', input_ref: ['a', 'b'],
      params: { mode: 'concat', expected_parts: 6, dedupe_key: ['txn_id'], custom_flag: true },
    };
    expect(canEditAsPicker(op)).toBe(false);
    expect(raiseOp(op)[0].editable).toBe(false);
  });

  it('reconcile WITH compare_fields/tolerance is now EDITABLE (the đối-soát comparison rule)', () => {
    // The adapter raise/lower now carries compare_fields + tolerance + on_mismatch, so the
    // picker edits the đối-soát comparison rule and the no-op round-trip is IDENTITY.
    const base = { left_ref: 'T1', right_ref: 'T2', key: ['k'] };
    expect(canEditAsPicker({ id: 'r1', kind: 'reconcile', params: { ...base, compare_fields: ['amount'] } })).toBe(true);
    expect(canEditAsPicker({ id: 'r2', kind: 'reconcile', params: { ...base, tolerance: 0.01 } })).toBe(true);
    expect(canEditAsPicker({ id: 'r2b', kind: 'reconcile', params: { ...base, compare_fields: ['NetAmount', 'VatAmount'], tolerance: 100, on_mismatch: 'flag' } })).toBe(true);
  });

  it('reconcile with key_normalize stays EDITABLE (the picker carries it round-trip)', () => {
    // key_normalize is a SYMMETRIC inline key canonicalisation the synthesizer emits on every
    // reconcile; the picker carries it via {...op.params} and re-lowers it byte-for-byte, so it
    // must NOT force the đối-soát op to the advanced editor.
    const base = { left_ref: 'T1', right_ref: 'T2', key: ['k'] };
    expect(canEditAsPicker({ id: 'r3', kind: 'reconcile', params: { ...base, key_normalize: ['strip_apostrophe'] } })).toBe(true);
  });

  it('reconcile with ASYMMETRIC keys stays READ-ONLY (advanced editor)', () => {
    // left_on/right_on/right_key have no symmetric picker field — dropped on re-lower → read-only.
    const base = { left_ref: 'T1', right_ref: 'T2', key: ['k'] };
    expect(canEditAsPicker({ id: 'r4', kind: 'reconcile', params: { ...base, left_on: ['a'], right_on: ['b'] } })).toBe(false);
    expect(canEditAsPicker({ id: 'r5', kind: 'reconcile', params: { ...base, right_key: ['rk'] } })).toBe(false);
  });

  it('fetch / detect have no friendly verb and are read-only', () => {
    for (const kind of ['fetch', 'detect']) {
      const op: SpecOperation = { id: `op_${kind}`, kind, params: {} };
      expect(canEditAsPicker(op)).toBe(false);
      const rows = raiseOp(op);
      expect(rows).toHaveLength(1);
      expect(rows[0].editable).toBe(false);
      expect(rows[0].verb).toBeNull();
    }
  });

  // spec intake-naming-report-projection R-2: report is now picker-editable (verb='report').
  it('report {format,columns,filename} is editable via ReportPicker (verb=report)', () => {
    const op: SpecOperation = {
      id: 'op_report', kind: 'report',
      params: { format: 'xlsx', columns: ['A', 'B'], filename: 'out.xlsx' },
    };
    expect(canEditAsPicker(op)).toBe(true);
    const rows = raiseOp(op);
    expect(rows).toHaveLength(1);
    expect(rows[0].editable).toBe(true);
    expect(rows[0].verb).toBe('report');
    // lowerVerbBack of the raised report params is byte-identity (canEditAsPicker proved it).
    expect(lowerVerbBack('report', { format: 'xlsx', columns: ['A', 'B'], filename: 'out.xlsx' }))
      .toEqual(op.params);
  });

  it('report with an extra sibling key (sheet) is read-only (round-trip drops it)', () => {
    const op: SpecOperation = {
      id: 'op_report_x', kind: 'report',
      params: { format: 'xlsx', columns: ['A'], filename: 'o.xlsx', sheet: 'Data' },
    };
    expect(canEditAsPicker(op)).toBe(false);
  });

  // Hướng A: a report carrying a BE-emitted `column_map` (output rename/constant projection,
  // the MBB "CT_AMOUNT ← DebitAmount / Note check tay = ''" case) must be picker-editable —
  // column_map is carried through raise+lower so the round-trip stays byte-identical.
  it('report with column_map + deliverables + language is editable (round-trip identity)', () => {
    const params = {
      columns: ['KEY', 'CT_AMOUNT', 'SP_AMOUNT', 'Note check tay'],
      language: 'vi',
      column_map: [
        { as: 'CT_AMOUNT', from: 'DebitAmount' },
        { as: 'SP_AMOUNT', from: 'PHÁT SINH CÓ' },
        { as: 'Note check tay', value: '' },
      ],
      deliverables: [{ format: 'xlsx', channel: 'download', filename: 'kq.xlsx' }],
    };
    const op: SpecOperation = { id: 'op_report_cm', kind: 'report', params };
    expect(canEditAsPicker(op)).toBe(true);
    const rows = raiseOp(op);
    expect(rows[0].editable).toBe(true);
    expect(rows[0].verb).toBe('report');
    // No-op re-lower reproduces the op params byte-for-byte (column_map preserved).
    expect(applyPickerEditToLowered(op, 'report', rows[0].intake.params).params).toEqual(params);
  });

  it('transform-rule type derive/fill (no friendly verb) is read-only', () => {
    // The `derive` RULE type (vs the derive_column op) and `fill` have no friendly picker.
    // `dedupe` IS now editable (P3 suite) — it moved out of this read-only list.
    for (const type of ['derive', 'fill']) {
      const op: SpecOperation = { id: `op_${type}`, kind: 'transform', params: { rules: [{ type }] } };
      expect(canEditAsPicker(op)).toBe(false);
    }
  });
});

describe('agentOpAdapter — edge cases', () => {
  it('transform op with EMPTY rules raises one read-only row (no crash)', () => {
    const op: SpecOperation = { id: 'op_empty', kind: 'transform', params: { rules: [] } };
    const rows = raiseOp(op);
    expect(rows).toHaveLength(1);
    expect(rows[0].editable).toBe(false);
  });

  it('transform op with NO params raises one read-only row', () => {
    const op: SpecOperation = { id: 'op_np', kind: 'transform' };
    const rows = raiseOp(op);
    expect(rows).toHaveLength(1);
    expect(rows[0].editable).toBe(false);
  });

  it('unknown op kind is read-only with verb=null', () => {
    const op: SpecOperation = { id: 'op_x', kind: 'totally_unknown', params: { foo: 1 } };
    expect(canEditAsPicker(op)).toBe(false);
    expect(raiseOp(op)[0].verb).toBeNull();
  });

  it('a real picker edit re-lowers to the BE shape (normalize field change)', () => {
    const op = BE_OPS.normalize.op;
    // Simulate NormalizePicker writing {field:'Ngày', ops:['date','trim'], date_format:'dd/MM/yyyy'}.
    const edited = applyPickerEditToLowered(op, 'normalize',
      { field: 'Ngày', ops: ['date', 'trim'], date_format: 'dd/MM/yyyy' }, 0);
    expect(edited.params).toEqual({
      rules: [{ type: 'normalize', field: 'Ngày', ops: ['date', 'trim'], date_format: 'dd/MM/yyyy' }],
    });
  });

  it('normalize re-lower preserves an untouched `as` (carried from the original rule)', () => {
    const op: SpecOperation = {
      id: 'op_as', kind: 'transform',
      params: { rules: [{ type: 'normalize', field: 'E', ops: ['date'], as: 'E_clean' }] },
    };
    // NormalizePicker does not edit `as`; a no-op edit must keep it.
    const rows = raiseOp(op);
    const r = rows[0];
    const next = applyPickerEditToLowered(op, 'normalize', r.intake.params, 0);
    expect((next.params!.rules as Array<Record<string, unknown>>)[0].as).toBe('E_clean');
  });

  it('lowerVerbBack(group) sorts agg by field and uses the func_field as-convention', () => {
    const out = lowerVerbBack('group', { by: ['k'], agg: { z_col: 'count', a_col: 'sum' } });
    expect(out).toEqual({
      group_by: ['k'],
      aggregations: [
        { field: 'a_col', func: 'sum', as: 'sum_a_col' },
        { field: 'z_col', func: 'count', as: 'count_z_col' },
      ],
    });
  });
});
