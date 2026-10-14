import { describe, it, expect, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({ api: { postIntakeConfirm: vi.fn(), intakeSampleColumns: vi.fn(), getArchetypes: vi.fn().mockResolvedValue([]) } }));
import { api } from '@/lib/api';
import { OpChainEditor } from '@/pages-next/teamCreation/OpChainEditor';
import type { IntakeTransform } from '@/lib/api';

function wrapper({ children }: { children: React.ReactNode }) {
  return <QueryClientProvider client={new QueryClient()}><IntlProvider locale="en" messages={enMessages as Record<string, string>}>{children}</IntlProvider></QueryClientProvider>;
}

describe('OpChainEditor extract', () => {
  it('renders the structured field editor, never a derive/raw fallback', () => {
    render(<OpChainEditor sessionId="s1" transforms={[{ op: 'extract', params: { fields: [{ name: 'effective_date', type: 'date', instruction: 'Ngày có hiệu lực' }] } }]} />, { wrapper });
    expect(screen.getByTestId('extract-fields-0')).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Information name (e.g. Effective date)' })).toHaveValue('effective_date');
    expect(screen.getByRole('combobox', { name: 'Information type' })).toHaveValue('date');
    expect(screen.queryByTestId('op-derive-field-0')).not.toBeInTheDocument();
    expect(screen.queryByTestId('op-raw-params-0')).not.toBeInTheDocument();
  });

  it('preserves the label and commits its shared slug as name', async () => {
    const user = userEvent.setup();
    render(<OpChainEditor sessionId="s1" transforms={[{ op: 'extract', params: { fields: [{ name: 'old_name', type: 'string', instruction: '' }] } }]} />, { wrapper });
    const input = screen.getByRole('textbox', { name: 'Information name (e.g. Effective date)' });
    await user.clear(input);
    await user.type(input, 'Ngày có hiệu lực!');
    await waitFor(() => expect(api.postIntakeConfirm).toHaveBeenCalled());
    const calls = (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mock.calls;
    const body = calls.at(-1)?.[1] as { intake: { transforms: IntakeTransform[] } };
    expect(body.intake.transforms[0].params.fields).toEqual([expect.objectContaining({ label: 'Ngày có hiệu lực!', name: 'ngay_co_hieu_luc' })]);
  });
});
