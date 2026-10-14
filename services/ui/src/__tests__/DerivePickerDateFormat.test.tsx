// Spec docs/specs/derive-date-format.html — FE coverage for the derive date-format UI
// (R-1 guard · R-5 per-column format input · R-6 real-date auto/disabled · OQ-1 union) and
// the dateColumnsInExpr mirror of the backend AST rule. Deterministic; no network.
import type { ReactNode } from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';

import { DerivePicker } from '@/pages-next/teamCreation/OpChainPickers2';
import { dateColumnsInExpr } from '@/pages-next/teamCreation/pickerShared';
import type { IntakeTransform } from '@/lib/api';

function draw(ui: ReactNode) {
  return render(
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {ui}
    </IntlProvider>,
  );
}

const deriveOp = (params: Record<string, unknown>): IntakeTransform =>
  ({ op: 'derive', params } as unknown as IntakeTransform);

// ── dateColumnsInExpr — FE MIRROR of the backend `date_columns_in_expr` (boundary parity) ──
describe('dateColumnsInExpr (FE mirror of backend AST rule)', () => {
  it('flags exactly the columns a dt_* call reads (bare, col[...], nested)', () => {
    expect(dateColumnsInExpr("dt_hour(col['Thời gian vào'])")).toEqual(['Thời gian vào']);
    expect(dateColumnsInExpr('dt_minutes_between(a, b)')).toEqual(['a', 'b']);
    expect(dateColumnsInExpr("dt_at_time(dt_add_days(col['x'], 1), 10, 0, 0)")).toEqual(['x']);
  });

  it('does NOT flag a non-date expression or a non-string', () => {
    expect(dateColumnsInExpr("num(col['amount']) - num(col['fee'])")).toEqual([]);
    expect(dateColumnsInExpr('dt_hour(null)')).toEqual([]);
    expect(dateColumnsInExpr('not an expression ((')).toEqual([]);
    expect(dateColumnsInExpr(undefined)).toEqual([]);
  });
});

describe('DerivePicker date-format input', () => {
  it('R-1: the How dropdown offers exactly the six original options, no datetime verb', async () => {
    const user = userEvent.setup();
    draw(<DerivePicker index={0} op={deriveOp({})} columns={['a', 'b']} onPatch={vi.fn()} />);
    await user.click(screen.getByTestId('op-derive-kind-0'));
    const options = await screen.findAllByRole('option');
    expect(options).toHaveLength(6);
    expect(options.map((o) => o.textContent)).toEqual([
      'Concatenate (&)', 'Add (+)', 'Subtract (−)', 'Multiply (×)', 'Divide (÷)', 'Free expression',
    ]);
  });

  it('R-5: shows a format input for each date column the formula reads, editable for text', () => {
    draw(
      <DerivePicker
        index={0}
        op={deriveOp({ kind: 'expr', expr: "dt_hour(col['ts_start'])" })}
        columns={['ts_start', 'amount']}
        columnMeta={{}}
        onPatch={vi.fn()}
      />,
    );
    const input = screen.getByTestId('op-derive-date-format-0-ts_start') as HTMLInputElement;
    expect(input).toBeInTheDocument();
    expect(input.disabled).toBe(false);
    // Only the flagged column gets an input — not the numeric column.
    expect(screen.queryByTestId('op-derive-date-format-0-amount')).not.toBeInTheDocument();
  });

  it('R-6: a REAL Excel date column has its input auto/disabled (no format asked)', () => {
    draw(
      <DerivePicker
        index={0}
        op={deriveOp({ kind: 'expr', expr: "dt_hour(col['ts_start'])" })}
        columns={['ts_start']}
        columnMeta={{ ts_start: { is_datetime: true } }}
        onPatch={vi.fn()}
      />,
    );
    const input = screen.getByTestId('op-derive-date-format-0-ts_start') as HTMLInputElement;
    expect(input.disabled).toBe(true);
  });

  it('OQ-1: a backend-reported missing_date_formats column is flagged even without a dt_* call', () => {
    draw(
      <DerivePicker
        index={0}
        op={deriveOp({ kind: 'expr', expr: "num(col['amount']) + 1", missing_date_formats: ['ra'] })}
        columns={['amount']}
        columnMeta={{}}
        onPatch={vi.fn()}
      />,
    );
    expect(screen.getByTestId('op-derive-date-format-0-ra')).toBeInTheDocument();
  });

  it('R-5: editing a format writes column_formats keyed by column, keeping the expression', () => {
    const onPatch = vi.fn();
    draw(
      <DerivePicker
        index={0}
        op={deriveOp({ kind: 'expr', expr: "dt_hour(col['ts_start'])" })}
        columns={['ts_start']}
        columnMeta={{}}
        onPatch={onPatch}
      />,
    );
    const input = screen.getByTestId('op-derive-date-format-0-ts_start') as HTMLInputElement;
    fireEvent.change(input, { target: { value: 'dd/MM/yyyy HH:mm:ss' } });
    const patch = onPatch.mock.calls.at(-1)![0] as Record<string, unknown>;
    expect(patch.column_formats).toEqual({ ts_start: 'dd/MM/yyyy HH:mm:ss' });
    expect(patch.expr).toBe("dt_hour(col['ts_start'])");
  });
});
