// The đối-soát COMPARISON RULE (compare_fields + tolerance) is now a picker-editable,
// round-trip-safe form. This proves — via the EXPORTED adapter surface (canEditAsPicker +
// raiseOp + applyPickerEditToLowered) — that the synthesizer reconcile `recon` shape:
//   1. is editable (canEditAsPicker === true),
//   2. NO-OP round-trips to IDENTITY (open → Save-with-no-change reproduces it byte-for-byte,
//      incl. compare_fields / tolerance / on_mismatch / key),
//   3. a REAL edit (tolerance 100→50, drop a compare_field) lowers to the BE shape with
//      left_ref / right_ref / key / on_mismatch preserved,
//   4. a reconcile with key_normalize stays EDITABLE (the picker carries it round-trip);
//      only ASYMMETRIC keys (left_on / right_on / right_key) stay read-only (advanced editor).
// The `recon` fixture is the generic đối-soát comparison-rule shape the operation synthesizer
// emits for a reconcile op (left_ref / right_ref / key / compare_fields / tolerance).
import { describe, it, expect } from 'vitest';
import {
  raiseOp,
  canEditAsPicker,
  applyPickerEditToLowered,
} from '@/components/builder/agentOpAdapter';
import type { SpecOperation } from '@/types/agent-spec';

// The lowered reconcile op the operation synthesizer emits (the đối-soát comparison
// rule). 6 keys — the editable set the ReconcilePicker reads/writes 1:1.
const recon: SpecOperation = {
  id: 'recon',
  kind: 'reconcile',
  params: {
    left_ref: 'bi_agg',
    right_ref: 'cqt_agg',
    key: ['MAP'],
    compare_fields: ['NetAmount', 'VatAmount', 'TotalAmount'],
    tolerance: 100,
    on_mismatch: 'flag',
  },
};

describe('agentOpAdapter — đối-soát reconcile (compare_fields + tolerance) is EDITABLE', () => {
  it('canEditAsPicker(recon) === true for the synthesizer reconcile shape', () => {
    expect(canEditAsPicker(recon)).toBe(true);
    // The raised row is the reconcile verb and carries the comparison rule the picker reads.
    const row = raiseOp(recon).find((r) => r.editable);
    expect(row, 'recon raises an editable row').toBeTruthy();
    expect(row!.verb).toBe('reconcile');
    expect(row!.intake.params.compare_fields).toEqual(['NetAmount', 'VatAmount', 'TotalAmount']);
    expect(row!.intake.params.tolerance).toBe(100);
    // left_ref/right_ref are RAISED to the picker's left/right field spelling.
    expect(row!.intake.params.left).toBe('bi_agg');
    expect(row!.intake.params.right).toBe('cqt_agg');
    expect(row!.intake.params.on_mismatch).toBe('flag');
  });

  it('NO-OP round-trip is IDENTITY (open → Save-with-no-change reproduces the op params)', () => {
    const raisedParams = raiseOp(recon)[0].intake.params;
    const next = applyPickerEditToLowered(recon, 'reconcile', raisedParams);
    // Params unchanged — incl. compare_fields / tolerance / on_mismatch / key, byte-for-byte.
    expect(next.params).toEqual(recon.params);
    expect(next.id).toBe('recon');
    expect(next.kind).toBe('reconcile');
  });

  it('an EDIT (tolerance 100→50, drop a compare_field) round-trips to the BE shape', () => {
    // Simulate the picker: it spreads the RAISED params and patches the edited field(s).
    const raisedParams = raiseOp(recon)[0].intake.params;
    const edited = { ...raisedParams, tolerance: 50, compare_fields: ['NetAmount', 'VatAmount'] };
    const next = applyPickerEditToLowered(recon, 'reconcile', edited);
    const p = next.params!;

    expect(p.tolerance).toBe(50);
    expect(p.compare_fields).toEqual(['NetAmount', 'VatAmount']);
    // The keys the picker did NOT edit ride along untouched (left_ref/right_ref/key/on_mismatch).
    expect(p.left_ref).toBe('bi_agg');
    expect(p.right_ref).toBe('cqt_agg');
    expect(p.key).toEqual(['MAP']);
    expect(p.on_mismatch).toBe('flag');
  });

  it('a match-only reconcile (no compare_fields/tolerance) stays IDENTITY-editable', () => {
    // The picker must NOT inject compare_fields/tolerance when absent — the no-op round-trip
    // of a bare left/right/key reconcile is still identity.
    const bare: SpecOperation = {
      id: 'recon_bare', kind: 'reconcile',
      params: { left_ref: 'T1', right_ref: 'T2', key: ['k'] },
    };
    expect(canEditAsPicker(bare)).toBe(true);
    const next = applyPickerEditToLowered(bare, 'reconcile', raiseOp(bare)[0].intake.params);
    expect(next.params).toEqual({ left_ref: 'T1', right_ref: 'T2', key: ['k'] });
    const p = next.params!;
    expect(p.compare_fields).toBeUndefined();
    expect(p.tolerance).toBeUndefined();
  });

  it('a reconcile with key_normalize stays EDITABLE (the picker carries it round-trip)', () => {
    // The synthesizer emits key_normalize on EVERY reconcile (canonicalise the join key:
    // trim/upper/strip_leading_zeros). It must NOT force the đối-soát op to the advanced
    // editor — the picker carries it via its {...op.params} spread and re-lowers it identically.
    const withKeyNormalize: SpecOperation = {
      id: 'r_kn', kind: 'reconcile',
      params: { ...recon.params, key_normalize: ['trim', 'upper', 'strip_leading_zeros'] },
    };
    expect(canEditAsPicker(withKeyNormalize)).toBe(true);
    const row = raiseOp(withKeyNormalize).find((r) => r.editable);
    expect(row, 'reconcile with key_normalize raises an editable row').toBeTruthy();
    // A no-op picker edit reproduces the op byte-for-byte (key_normalize preserved).
    const back = applyPickerEditToLowered(withKeyNormalize, 'reconcile', row!.intake.params);
    expect(back.params).toEqual(withKeyNormalize.params);
  });

  it('a reconcile with ASYMMETRIC keys (left_on/right_on/right_key) stays READ-ONLY', () => {
    const withLeftOn: SpecOperation = {
      id: 'r_lo', kind: 'reconcile',
      params: { left_ref: 'T1', right_ref: 'T2', key: ['k'], left_on: ['a'], right_on: ['b'] },
    };
    const withRightKey: SpecOperation = {
      id: 'r_rk', kind: 'reconcile',
      params: { left_ref: 'T1', right_ref: 'T2', key: ['k'], right_key: ['rk'] },
    };
    expect(canEditAsPicker(withLeftOn)).toBe(false);
    expect(canEditAsPicker(withRightKey)).toBe(false);
    // …and these raise to read-only rows (the advanced raw editor handles them).
    expect(raiseOp(withLeftOn).every((r) => !r.editable)).toBe(true);
  });
});
