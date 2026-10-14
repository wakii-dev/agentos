// NistEditor — the NIST compliance profile drawer for a domain (audited + versioned). Opens as a
// Radix Sheet when `domain` is set; hydrates a local draft from the fetched profile, lets the user
// edit delegation level (Select), confidence/amount thresholds (number), mandatory controls + extra
// (textareas), and SAVES through api.adminUpdateNistProfile, parsing the text fields. These tests
// exercise: closed state, hydration, the audit notice, the version line, the loading skeleton, the
// error state, the save mapping (numbers + parsed lists/extra), cancel, and the save-failure toast.
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: { adminGetNistProfile: vi.fn(), adminUpdateNistProfile: vi.fn() },
}));

const toastSuccess = vi.fn();
const toastError = vi.fn();
vi.mock('sonner', () => ({ toast: { success: (m: string) => toastSuccess(m), error: (m: string) => toastError(m) } }));

import { api } from '@/lib/api';
import { NistEditor } from '@/pages-next/admin/domains/NistEditor';
import type { DomainMeta, NistProfile } from '@/types/api';

const DOMAIN: DomainMeta = {
  slug: 'finance', name: 'Finance', vertical: 'finance', owner_role: 'finance.manager',
  default_approver_role: 'finance.director', status: 'active', template_ids: [], keywords: [],
};

const PROFILE: NistProfile = {
  vertical: 'finance', name: 'Finance NIST',
  mandatory_controls: ['PR.AC-1', 'PR.AC-4'],
  delegation_max: 'L3',
  confidence_threshold: 0.85,
  amount_threshold_vnd: 5000000,
  extra: { max_ai_turns: 5, bias_check_required: true },
  version: 7,
  updated_by: 'admin@x',
};

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        {children}
      </IntlProvider>
    </QueryClientProvider>
  );
}

describe('NistEditor', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    (api.adminGetNistProfile as ReturnType<typeof vi.fn>).mockResolvedValue(PROFILE);
    (api.adminUpdateNistProfile as ReturnType<typeof vi.fn>).mockResolvedValue(PROFILE);
  });

  it('renders nothing (closed sheet) when domain is null and does not fetch', () => {
    render(<NistEditor domain={null} onClose={vi.fn()} />, { wrapper });
    expect(screen.queryByTestId('domain-nist-sheet')).not.toBeInTheDocument();
    expect(api.adminGetNistProfile).not.toHaveBeenCalled();
  });

  it('opens for a domain, shows the audit notice, and hydrates the form from the profile', async () => {
    render(<NistEditor domain={DOMAIN} onClose={vi.fn()} />, { wrapper });
    await waitFor(() => expect(api.adminGetNistProfile).toHaveBeenCalledWith('finance'));

    expect(await screen.findByTestId('domain-nist-audit-notice')).toBeInTheDocument();
    // Hydrated values from the profile.
    expect((await screen.findByTestId('nist-confidence-input') as HTMLInputElement).value).toBe('0.85');
    expect((screen.getByTestId('nist-amount-input') as HTMLInputElement).value).toBe('5000000');
    expect((screen.getByTestId('nist-controls-input') as HTMLTextAreaElement).value).toBe('PR.AC-1\nPR.AC-4');
    // The extra object round-trips to a key=value block (JSON-encoded values).
    const extra = (screen.getByTestId('nist-extra-input') as HTMLTextAreaElement).value;
    expect(extra).toContain('max_ai_turns=5');
    expect(extra).toContain('bias_check_required=true');
  });

  it('shows the version line from the loaded profile', async () => {
    render(<NistEditor domain={DOMAIN} onClose={vi.fn()} />, { wrapper });
    const ver = await screen.findByTestId('nist-version');
    expect(ver).toHaveTextContent('7');
    expect(ver).toHaveTextContent('admin@x');
  });

  it('shows a loading skeleton while the profile is in flight', async () => {
    let resolve!: (p: NistProfile) => void;
    (api.adminGetNistProfile as ReturnType<typeof vi.fn>).mockReturnValue(new Promise<NistProfile>((r) => { resolve = r; }));
    render(<NistEditor domain={DOMAIN} onClose={vi.fn()} />, { wrapper });
    // While pending, the form is not yet rendered.
    await waitFor(() => expect(screen.queryByTestId('nist-save')).not.toBeInTheDocument());
    expect(screen.getByLabelText('Loading...')).toBeInTheDocument();
    resolve(PROFILE);
    expect(await screen.findByTestId('nist-save')).toBeInTheDocument();
  });

  it('shows an error state when the profile fails to load', async () => {
    (api.adminGetNistProfile as ReturnType<typeof vi.fn>).mockRejectedValue(new Error('forbidden'));
    render(<NistEditor domain={DOMAIN} onClose={vi.fn()} />, { wrapper });
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    // No form when errored.
    expect(screen.queryByTestId('nist-save')).not.toBeInTheDocument();
  });

  it('saving maps the edited fields to a NistUpdate (numbers parsed, lists/extra parsed) + closes', async () => {
    const onClose = vi.fn();
    render(<NistEditor domain={DOMAIN} onClose={onClose} />, { wrapper });
    const user = userEvent.setup();

    const conf = await screen.findByTestId('nist-confidence-input');
    fireEvent.change(conf, { target: { value: '0.9' } });
    fireEvent.change(screen.getByTestId('nist-amount-input'), { target: { value: '10000000' } });
    fireEvent.change(screen.getByTestId('nist-controls-input'), { target: { value: 'PR.AC-1\nPR.AC-7' } });
    fireEvent.change(screen.getByTestId('nist-extra-input'), { target: { value: 'max_ai_turns=3\nnote=hi' } });

    await user.click(screen.getByTestId('nist-save'));

    await waitFor(() => expect(api.adminUpdateNistProfile).toHaveBeenCalledTimes(1));
    const [slug, body] = (api.adminUpdateNistProfile as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(slug).toBe('finance');
    expect(body.delegation_max).toBe('L3');
    expect(body.confidence_threshold).toBe(0.9);
    expect(body.amount_threshold_vnd).toBe(10000000);
    expect(body.mandatory_controls).toEqual(['PR.AC-1', 'PR.AC-7']);
    // parseExtra JSON-parses values where possible (3 → number, hi → string).
    expect(body.extra).toEqual({ max_ai_turns: 3, note: 'hi' });

    // Success path: toast + close.
    await waitFor(() => expect(toastSuccess).toHaveBeenCalled());
    expect(onClose).toHaveBeenCalled();
  });

  it('an empty confidence/amount field saves as undefined (not 0/NaN)', async () => {
    render(<NistEditor domain={DOMAIN} onClose={vi.fn()} />, { wrapper });
    const user = userEvent.setup();
    const conf = await screen.findByTestId('nist-confidence-input');
    fireEvent.change(conf, { target: { value: '' } });
    fireEvent.change(screen.getByTestId('nist-amount-input'), { target: { value: '' } });

    await user.click(screen.getByTestId('nist-save'));
    await waitFor(() => expect(api.adminUpdateNistProfile).toHaveBeenCalled());
    const [, body] = (api.adminUpdateNistProfile as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(body.confidence_threshold).toBeUndefined();
    expect(body.amount_threshold_vnd).toBeUndefined();
  });

  it('cancel closes without saving', async () => {
    const onClose = vi.fn();
    render(<NistEditor domain={DOMAIN} onClose={onClose} />, { wrapper });
    const user = userEvent.setup();
    await screen.findByTestId('nist-save');

    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(onClose).toHaveBeenCalled();
    expect(api.adminUpdateNistProfile).not.toHaveBeenCalled();
  });

  it('a save failure shows the error toast and does not close', async () => {
    (api.adminUpdateNistProfile as ReturnType<typeof vi.fn>).mockRejectedValue(new Error('nope'));
    const onClose = vi.fn();
    render(<NistEditor domain={DOMAIN} onClose={onClose} />, { wrapper });
    const user = userEvent.setup();
    await screen.findByTestId('nist-save');

    await user.click(screen.getByTestId('nist-save'));
    await waitFor(() => expect(toastError).toHaveBeenCalled());
    expect(onClose).not.toHaveBeenCalled();
  });
});
