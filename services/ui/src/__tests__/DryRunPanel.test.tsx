import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';
import { api } from '@/lib/api';
import type { SourceSample } from '@/lib/api';
import type { IntakeSourceContract } from '@/pages-next/teamCreation/IntakeOpChainContainerDerivations';
import { DryRunPanel } from '@/pages-next/teamCreation/DryRunPanel';

vi.mock('@/lib/api', () => ({ api: { intakeDryRun: vi.fn() } }));

const contracts: IntakeSourceContract[] = [
  { sourceName: 'Bank', inputMode: 'upload', contentKind: 'table' },
  { sourceName: 'Ledger', inputMode: 'upload', contentKind: 'table' },
];
const bank: SourceSample = {
  kind: 'upload', content_kind: 'table', revision: 1,
  files: [{ sample_id: 'bank-1', filename: 'bank.csv', sha256: 'a', size_bytes: 10 }],
};
const ledger: SourceSample = {
  kind: 'upload', content_kind: 'table', revision: 1,
  files: [{ sample_id: 'ledger-1', filename: 'ledger.csv', sha256: 'b', size_bytes: 10 }],
};

function renderPanel(samples: Record<string, SourceSample>, onResult = vi.fn()) {
  const wrapper = ({ children }: { children: React.ReactNode }) => (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>{children}</IntlProvider>
  );
  const view = render(
    <DryRunPanel sessionId="s1" contracts={contracts} sourceSamples={samples} onResult={onResult} />,
    { wrapper },
  );
  return { ...view, onResult };
}

describe('DryRunPanel persisted source samples', () => {
  beforeEach(() => vi.clearAllMocks());

  it('shows each source and disables run while one sample is missing', () => {
    renderPanel({ Bank: bank });
    expect(screen.getByTestId('dry-run-source-Bank')).toHaveTextContent('bank.csv');
    expect(screen.getByTestId('dry-run-source-Ledger')).toHaveTextContent('No durable sample yet');
    expect(screen.getByTestId('dry-run-run')).toBeDisabled();
    expect(screen.queryByTestId('dry-run-file-input')).not.toBeInTheDocument();
    expect(screen.getByTestId('golden-expected-input')).toBeInTheDocument();
  });

  it('runs with persisted source identities and optional golden output', async () => {
    vi.mocked(api.intakeDryRun).mockResolvedValue({ ok: true, overall_status: 'pass' });
    renderPanel({ Bank: bank, Ledger: ledger });
    const user = userEvent.setup();
    const expected = new File(['id,total\n1,10'], 'expected.csv', { type: 'text/csv' });
    await user.upload(screen.getByTestId('golden-expected-input'), expected);
    await user.click(screen.getByTestId('dry-run-run'));
    await waitFor(() => expect(api.intakeDryRun).toHaveBeenCalledWith('s1', {
      expected, goldenKeys: '', goldenTolerance: '',
    }));
    expect(screen.getByTestId('golden-expected-name')).toHaveTextContent('expected.csv');
  });

  it('clears a previous result when a source sample is replaced or deleted', async () => {
    vi.mocked(api.intakeDryRun).mockResolvedValue({ ok: true, overall_status: 'pass' });
    const onResult = vi.fn();
    const view = renderPanel({ Bank: bank, Ledger: ledger }, onResult);
    await userEvent.setup().click(screen.getByTestId('dry-run-run'));
    await waitFor(() => expect(onResult).toHaveBeenCalledWith(expect.objectContaining({ ok: true })));
    view.rerender(<DryRunPanel sessionId="s1" contracts={contracts}
      sourceSamples={{ Bank: { ...bank, revision: 2 }, Ledger: ledger }} onResult={onResult} />);
    await waitFor(() => expect(onResult).toHaveBeenLastCalledWith(null));
    view.rerender(<DryRunPanel sessionId="s1" contracts={contracts}
      sourceSamples={{ Bank: { ...bank, revision: 2 } }} onResult={onResult} />);
    expect(screen.getByTestId('dry-run-run')).toBeDisabled();
  });
});
