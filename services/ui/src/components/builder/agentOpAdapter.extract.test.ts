import { describe, expect, it } from 'vitest';
import { applyPickerEditToLowered, canEditAsPicker, raiseOp } from './agentOpAdapter';
import type { SpecOperation } from '@/types/agent-spec';

describe('agent op adapter extract', () => {
  const op: SpecOperation = {
    id: 'op_extract', kind: 'extract', input_ref: 'document',
    params: { fields: [{ name: 'invoice_number', type: 'string', instruction: 'Số hóa đơn' }] },
  };

  it('round-trips the backend extraction shape without loss', () => {
    expect(canEditAsPicker(op)).toBe(true);
    const raised = raiseOp(op)[0];
    expect(raised.verb).toBe('extract');
    expect(applyPickerEditToLowered(op, 'extract', raised.intake.params)).toEqual(op);
  });
});
