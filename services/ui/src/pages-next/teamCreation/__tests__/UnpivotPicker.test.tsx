// UnpivotPicker (TD-0022): friendly picker for the pandas-melt `unpivot` op. Verifies
// the round-trip surface — user actions produce the exact param shapes the shared
// `agentOpAdapter` re-lowers into the BE op — plus the disabled-in-other-role guard and
// the dropna toggle. NOT an integration test (no builder / no api mock): only the picker
// component + its onPatch protocol, matching the OpChainPickers2 test convention.

import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import { UnpivotPicker } from '@/pages-next/teamCreation/OpChainPickers2';
import type { IntakeTransform } from '@/lib/api';

const messages = {
  'team_creation.intake.opChain.unpivotIdVars': 'Cột định danh (giữ nguyên)',
  'team_creation.intake.opChain.unpivotValueVars': 'Cột cần bung',
  'team_creation.intake.opChain.unpivotVarName': 'Tên cột chứa tên cột gốc',
  'team_creation.intake.opChain.unpivotValueName': 'Tên cột chứa giá trị',
  'team_creation.intake.opChain.unpivotDropna': 'Bỏ dòng có ô rỗng (NaN)',
};

function renderPicker({
  params,
  columns = ['Mã NV', 'Thứ 2 06/07/2026', 'Thứ 3 07/07/2026'],
  onPatch = vi.fn(),
}: {
  params: Record<string, unknown>;
  columns?: string[];
  onPatch?: (p: Record<string, unknown>) => void;
}): { onPatch: ReturnType<typeof vi.fn>; op: IntakeTransform } {
  const op: IntakeTransform = { op: 'unpivot', params };
  render(
    <IntlProvider locale="vi" messages={messages}>
      <UnpivotPicker index={0} op={op} columns={columns} onPatch={onPatch} />
    </IntlProvider>,
  );
  return { onPatch: onPatch as ReturnType<typeof vi.fn>, op };
}


describe('UnpivotPicker', () => {
  it('renders id_vars + value_vars groups + var/value name + dropna controls', () => {
    renderPicker({ params: { id_vars: [] } });
    expect(screen.getByTestId('op-unpivot-id_vars-0')).toBeTruthy();
    expect(screen.getByTestId('op-unpivot-value_vars-0')).toBeTruthy();
    expect(screen.getByTestId('op-unpivot-var-name-0')).toBeTruthy();
    expect(screen.getByTestId('op-unpivot-value-name-0')).toBeTruthy();
    expect(screen.getByTestId('op-unpivot-dropna-0')).toBeTruthy();
  });

  it('renders sampled columns as checkable chips in both groups', () => {
    renderPicker({ params: { id_vars: [] } });
    expect(screen.getByTestId('op-unpivot-id_vars-0-Mã NV')).toBeTruthy();
    expect(screen.getByTestId('op-unpivot-id_vars-0-Thứ 2 06/07/2026')).toBeTruthy();
    expect(screen.getByTestId('op-unpivot-value_vars-0-Mã NV')).toBeTruthy();
    expect(screen.getByTestId('op-unpivot-value_vars-0-Thứ 2 06/07/2026')).toBeTruthy();
  });

  it('checking an id_vars chip emits the exact op-param shape the BE builder expects', () => {
    const { onPatch } = renderPicker({ params: { id_vars: [] } });
    const chk = screen.getByTestId('op-unpivot-id_vars-0-Mã NV') as HTMLInputElement;
    fireEvent.click(chk);
    // The last emit is a params object with id_vars widened by exactly the clicked column.
    // Other keys the picker didn't surface are absent → the FE adapter's re-lower keeps
    // the op minimal (mirrors _intake_build_transforms.unpivot).
    expect(onPatch).toHaveBeenLastCalledWith({ id_vars: ['Mã NV'] });
  });

  it('checking a value_vars chip emits value_vars with the picked column', () => {
    const { onPatch } = renderPicker({ params: { id_vars: ['Mã NV'] } });
    const chk = screen.getByTestId('op-unpivot-value_vars-0-Thứ 2 06/07/2026') as HTMLInputElement;
    fireEvent.click(chk);
    expect(onPatch).toHaveBeenLastCalledWith({
      id_vars: ['Mã NV'],
      value_vars: ['Thứ 2 06/07/2026'],
    });
  });

  it('a column already chosen as an id_var is DISABLED under value_vars (no double-role)', () => {
    renderPicker({ params: { id_vars: ['Mã NV'] } });
    const valueChip = screen.getByTestId('op-unpivot-value_vars-0-Mã NV') as HTMLInputElement;
    // The overlap-role guard mirrors PivotPicker's role check: a column may hold ONE role.
    // The chip is disabled instead of silently allowed (the op fail-closes on overlap).
    expect(valueChip.disabled).toBe(true);
  });

  it('editing var_name emits var_name into params', () => {
    const { onPatch } = renderPicker({ params: { id_vars: ['Mã NV'] } });
    const input = screen.getByTestId('op-unpivot-var-name-0') as HTMLInputElement;
    fireEvent.change(input, { target: { value: 'Ngày' } });
    expect(onPatch).toHaveBeenLastCalledWith({ id_vars: ['Mã NV'], var_name: 'Ngày' });
  });

  it('editing value_name emits value_name into params', () => {
    const { onPatch } = renderPicker({ params: { id_vars: ['Mã NV'] } });
    const input = screen.getByTestId('op-unpivot-value-name-0') as HTMLInputElement;
    fireEvent.change(input, { target: { value: 'Ca' } });
    expect(onPatch).toHaveBeenLastCalledWith({ id_vars: ['Mã NV'], value_name: 'Ca' });
  });

  it('toggling dropna off emits {dropna: false}', () => {
    const { onPatch } = renderPicker({ params: { id_vars: ['Mã NV'] } });
    const toggle = screen.getByTestId('op-unpivot-dropna-0') as HTMLInputElement;
    // Default rendering: dropna checked (op default true) → the click TURNS IT OFF.
    fireEvent.click(toggle);
    expect(onPatch).toHaveBeenLastCalledWith({ id_vars: ['Mã NV'], dropna: false });
  });

  it('renders an em-dash placeholder when no columns are sampled yet', () => {
    renderPicker({ params: { id_vars: [] }, columns: [] });
    // Two "—" placeholders: one per role group. testing-library's getAllByText matches both.
    const dashes = screen.getAllByText('—');
    expect(dashes.length).toBeGreaterThanOrEqual(2);
  });
});
