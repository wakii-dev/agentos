// intake-resolvable-inputs (T-5): the UNION merge (the reconciliation key-spine) is now a
// picker-editable, round-trip-safe op in the SHARED agentOpAdapter (INV-2 — NOT a per-step
// editor). Proves via the EXPORTED adapter surface (canEditAsPicker + raiseOp +
// applyPickerEditToLowered) that a `merge` op with mode==='union':
//   1. is EDITABLE even as a bare draft {mode:'union', union_columns:[]} (so the user can
//      FILL the empty columns the degraded build left open),
//   2. NO-OP round-trips to IDENTITY (open → Save-with-no-change reproduces it byte-for-byte,
//      incl. the optional `as`),
//   3. a REAL edit (fill both key columns + name the output) lowers to the BE union shape,
//   4. an EMPTY `as` is DROPPED on lower (present-only convention — matches lowerUnion),
//   5. a union carrying any EXTRA sibling (key_normalize) stays READ-ONLY (advanced editor).
import { describe, it, expect } from 'vitest';
import {
  raiseOp,
  canEditAsPicker,
  applyPickerEditToLowered,
} from '@/components/builder/agentOpAdapter';
import type { SpecOperation } from '@/types/agent-spec';

// The degraded-draft union the builder KEEPS with empty columns (Stage-1 op_param gap).
const bareUnion: SpecOperation = { id: 'u1', kind: 'merge', params: { mode: 'union', union_columns: [] } };
// A filled đối-soát key-spine: PaymentRequestCode ⋃ Mã đối soát → one distinct key column.
const filledUnion: SpecOperation = {
  id: 'u2', kind: 'merge',
  params: { mode: 'union', union_columns: ['PaymentRequestCode', 'Mã đối soát'], as: 'Mã đối soát' },
};
// A union carrying an extra sibling the picker does not know → must stay read-only.
const unionWithSibling: SpecOperation = {
  id: 'u3', kind: 'merge',
  params: { mode: 'union', union_columns: ['A', 'B'], key_normalize: { trim: true } },
};

describe('agentOpAdapter — union merge is picker-editable + round-trip-safe (INV-2)', () => {
  it('a BARE draft union {mode:union, union_columns:[]} is editable (so the user can FILL columns)', () => {
    expect(canEditAsPicker(bareUnion)).toBe(true);
    const row = raiseOp(bareUnion)[0];
    expect(row.verb).toBe('union');
    expect(row.editable).toBe(true);
    expect(row.intake.params.mode).toBe('union');
    expect(row.intake.params.union_columns).toEqual([]);
  });

  it('NO-OP round-trip is IDENTITY for a filled union (incl. `as`, byte-for-byte)', () => {
    expect(canEditAsPicker(filledUnion)).toBe(true);
    const raised = raiseOp(filledUnion)[0].intake.params;
    const next = applyPickerEditToLowered(filledUnion, 'union', raised);
    expect(next.params).toEqual(filledUnion.params);
    expect(next.id).toBe('u2');
    expect(next.kind).toBe('merge');
  });

  it('filling union_columns + `as` on the bare draft lowers to the BE union shape (id preserved)', () => {
    const edited = { mode: 'union', union_columns: ['PaymentRequestCode', 'Mã đối soát'], as: 'Mã đối soát' };
    const next = applyPickerEditToLowered(bareUnion, 'union', edited);
    expect(next.params).toEqual({ mode: 'union', union_columns: ['PaymentRequestCode', 'Mã đối soát'], as: 'Mã đối soát' });
    expect(next.id).toBe('u1');
  });

  it('an EMPTY `as` is DROPPED on lower (present-only convention)', () => {
    const next = applyPickerEditToLowered(bareUnion, 'union', { mode: 'union', union_columns: ['A', 'B'], as: '' });
    expect(next.params).toEqual({ mode: 'union', union_columns: ['A', 'B'] });
    expect('as' in (next.params as Record<string, unknown>)).toBe(false);
  });

  it('a union with an EXTRA sibling (key_normalize) stays READ-ONLY (advanced editor handles it)', () => {
    expect(canEditAsPicker(unionWithSibling)).toBe(false);
    expect(raiseOp(unionWithSibling)[0].editable).toBe(false);
  });
});
