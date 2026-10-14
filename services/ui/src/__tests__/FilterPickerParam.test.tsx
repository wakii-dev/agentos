import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import viMessages from '@/i18n/vi.json';
import { FilterPicker } from '@/pages-next/teamCreation/OpChainPickers';
import type { IntakeTransform } from '@/lib/api';

function renderPicker(op: IntakeTransform, onPatch = vi.fn()) {
  render(
    <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
      <FilterPicker index={0} op={op} columns={['Năm sinh']} onPatch={onPatch} />
    </IntlProvider>,
  );
  return onPatch;
}

const keepOp = (value: string): IntakeTransform => ({
  kind: 'transform',
  params: { mode: 'keep', match: 'all', conditions: [{ column: 'Năm sinh', op: '>=', value }] },
} as unknown as IntakeTransform);

describe('FilterPicker — "Hỏi lúc chạy" run-time parameter toggle (B0)', () => {
  it('toggling ON swaps the literal for ${slug(column)}', async () => {
    const user = userEvent.setup();
    const onPatch = renderPicker(keepOp('1990'));
    // A plain value input is shown (not a param yet).
    expect(screen.getByTestId('op-filter-value-0-0')).toBeInTheDocument();
    await user.click(screen.getByTestId('op-filter-runtime-0-0'));
    const call = onPatch.mock.calls.at(-1)![0];
    expect(call.conditions[0].value).toBe('${nam_sinh}');
  });

  it('renders the param chip (not a text input) when the value is a ${param}', () => {
    renderPicker(keepOp('${nam_sinh}'));
    const chip = screen.getByTestId('op-filter-param-0-0');
    expect(chip.textContent).toContain('${nam_sinh}');
    // The free-text value input is hidden while it is a run-time param.
    expect(screen.queryByTestId('op-filter-value-0-0')).not.toBeInTheDocument();
    // The toggle is checked.
    expect(screen.getByTestId('op-filter-runtime-0-0')).toBeChecked();
  });

  it('toggling OFF clears the value back to a literal input', async () => {
    const user = userEvent.setup();
    const onPatch = renderPicker(keepOp('${nam_sinh}'));
    await user.click(screen.getByTestId('op-filter-runtime-0-0'));
    const call = onPatch.mock.calls.at(-1)![0];
    expect(call.conditions[0].value).toBe('');
  });
});
