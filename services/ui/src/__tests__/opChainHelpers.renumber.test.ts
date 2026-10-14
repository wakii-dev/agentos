// Positional step-ref renumbering on remove/move (opChainHelpers). Guards the silent-wrong
// a user hit on the đối-soát chain: deleting a mid-chain step shifted every later step up one,
// but a join's `left_ref: "T4"` was NOT renumbered → it drifted onto the wrong step / itself
// ("'T4' không tồn tại"). These assert the ref tracks the step's NEW index after an edit.
import { describe, it, expect } from 'vitest';
import type { IntakeTransform } from '@/lib/api';
import {
  renumberStepRefs, removalRemap, moveRemap, moveOp,
} from '@/pages-next/teamCreation/opChainHelpers';

const chain = (): IntakeTransform[] => [
  { op: 'derive', params: {}, from_ref: 'File A' },          // T1 (idx0) — source ref
  { op: 'derive', params: {}, from_ref: 'File B' },          // T2 (idx1) — source ref
  { op: 'group', params: { by: ['K'] }, from_ref: 'File A' },// T3 (idx2) — the dedup group
  { op: 'join', params: {}, left_ref: 'T3', right_ref: 'File B' }, // T4 (idx3) — joins the group
];

describe('renumberStepRefs — removal', () => {
  it('shifts a later T{n} ref down when an EARLIER step is removed (the user bug)', () => {
    // Insert a stray step at the front so the dedup group sits at T4 and the join refs it as T4,
    // then remove the stray: the group becomes T3 and the join ref MUST follow 'T4' → 'T3'.
    const withStray: IntakeTransform[] = [
      { op: 'group', params: { by: [] } },                     // stray T1 (idx0)
      ...chain().map((t) => (t.left_ref === 'T3' ? { ...t, left_ref: 'T4' } : t)),
    ];
    const removed = withStray.filter((_, i) => i !== 0);
    const out = renumberStepRefs(removed, removalRemap(0));
    const join = out.find((t) => t.op === 'join')!;
    expect(join.left_ref).toBe('T3');       // drifted ref corrected
    expect(join.right_ref).toBe('File B');  // source ref untouched
  });

  it('DROPS a ref whose target step was the one removed', () => {
    const ops: IntakeTransform[] = [
      { op: 'group', params: {}, from_ref: 'File A' },  // idx0 = T1
      { op: 'derive', params: {}, from_ref: 'T1' },     // idx1 → reads T1
    ];
    const out = renumberStepRefs(ops.filter((_, i) => i !== 0), removalRemap(0));
    expect(out[0].from_ref).toBeUndefined();  // target gone → ref dropped (falls back to default)
  });

  it('leaves an EARLIER-than-removed ref unchanged', () => {
    const ops: IntakeTransform[] = [
      { op: 'derive', params: {}, from_ref: 'File A' }, // T1 idx0
      { op: 'derive', params: {}, from_ref: 'T1' },     // T2 idx1 → reads T1
      { op: 'filter', params: {} },                     // T3 idx2 (to be removed)
    ];
    const out = renumberStepRefs(ops.filter((_, i) => i !== 2), removalRemap(2));
    expect(out[1].from_ref).toBe('T1');  // unaffected by a later removal
  });
});

describe('renumberStepRefs — move', () => {
  it('remaps a consumer ref to its producer NEW index after a reorder', () => {
    const ops = chain();                       // join(idx3).left_ref = 'T3' (the group at idx2)
    const moved = moveOp(ops, 2, 0);           // move the group to the front → it is now T1 (idx0)
    const out = renumberStepRefs(moved, moveRemap(2, 0));
    const join = out.find((t) => t.op === 'join')!;
    expect(join.left_ref).toBe('T1');          // ref follows the group to its new position
  });
});

describe('renumberStepRefs — legacy params refs', () => {
  it('renumbers a ref carried inside params (legacy shape)', () => {
    const ops: IntakeTransform[] = [
      { op: 'group', params: {} },                       // idx0 stray (removed)
      { op: 'group', params: {} },                       // idx1 → T2 (becomes T1)
      { op: 'join', params: { left_ref: 'T2' } },        // idx2 refs T2 via params
    ];
    const out = renumberStepRefs(ops.filter((_, i) => i !== 0), removalRemap(0));
    const join = out.find((t) => t.op === 'join')!;
    expect((join.params as Record<string, unknown>).left_ref).toBe('T1');
  });
});
