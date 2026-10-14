// AdminDomains — the admin domain-catalog management page (config-sot P1). Lists DB-backed domains
// in a table with per-row status toggle + Edit/NIST/Redaction actions, a Create dialog, and an Edit
// dialog. These tests mock the whole api so the page tree (the table + the embedded
// TenantDomainMatrix / NistEditor / RedactionEditor) is deterministic; they exercise the list
// render, the loading/error/empty states, the status toggle mutation, the create-dialog flow
// (validation + submit), and the edit-dialog flow (open → save mutation).
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    adminListDomains: vi.fn(),
    adminCreateDomain: vi.fn(),
    adminUpdateDomain: vi.fn(),
    // Drawer + matrix children of the page — never reached in these flows but mocked safe.
    adminGetNistProfile: vi.fn().mockResolvedValue({ mandatory_controls: [], delegation_max: '', extra: {} }),
    adminUpdateNistProfile: vi.fn(),
    adminGetRedaction: vi.fn().mockResolvedValue([]),
    adminUpdateRedaction: vi.fn(),
    adminListTenants: vi.fn().mockResolvedValue([]),
    adminListTenantDomains: vi.fn().mockResolvedValue([]),
    adminSetTenantDomain: vi.fn(),
  },
}));

const toastSuccess = vi.fn();
const toastError = vi.fn();
vi.mock('sonner', () => ({ toast: { success: (m: string) => toastSuccess(m), error: (m: string) => toastError(m) } }));

import { api } from '@/lib/api';
import AdminDomains from '@/pages-next/admin/Domains';
import type { DomainMeta } from '@/types/api';

const DOMAINS: DomainMeta[] = [
  { slug: 'finance', name: 'Finance', vertical: 'finance', owner_role: 'finance.manager', default_approver_role: 'finance.director', status: 'active', template_ids: [], keywords: [] },
  { slug: 'hr', name: 'HR', vertical: 'hr', owner_role: 'hr.manager', default_approver_role: 'hr.lead', status: 'inactive', template_ids: [], keywords: [] },
];

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter>{children}</MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

describe('AdminDomains', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    (api.adminListDomains as ReturnType<typeof vi.fn>).mockResolvedValue(DOMAINS);
    (api.adminCreateDomain as ReturnType<typeof vi.fn>).mockResolvedValue(DOMAINS[0]);
    (api.adminUpdateDomain as ReturnType<typeof vi.fn>).mockResolvedValue(DOMAINS[0]);
  });

  it('renders the domain rows from adminListDomains', async () => {
    render(<AdminDomains />, { wrapper });
    expect(await screen.findByTestId('domain-row-finance')).toBeInTheDocument();
    const row = screen.getByTestId('domain-row-finance');
    expect(within(row).getByText('Finance')).toBeInTheDocument();
    expect(within(row).getByText('finance.manager')).toBeInTheDocument();
    expect(screen.getByTestId('domain-row-hr')).toBeInTheDocument();
    // The active/inactive switch reflects each row's status.
    expect(screen.getByTestId('domain-toggle-finance')).toBeChecked();
    expect(screen.getByTestId('domain-toggle-hr')).not.toBeChecked();
  });

  it('shows an error state with a retry when the list fails', async () => {
    (api.adminListDomains as ReturnType<typeof vi.fn>).mockRejectedValue(new Error('boom'));
    render(<AdminDomains />, { wrapper });
    expect(await screen.findByRole('button', { name: /retry|try again|thử lại/i })).toBeInTheDocument();
  });

  it('shows the empty state when there are no domains', async () => {
    (api.adminListDomains as ReturnType<typeof vi.fn>).mockResolvedValue([]);
    render(<AdminDomains />, { wrapper });
    expect(await screen.findByText('No domains yet')).toBeInTheDocument();
  });

  it('toggling a row status calls adminUpdateDomain with the flipped status', async () => {
    render(<AdminDomains />, { wrapper });
    const user = userEvent.setup();
    await screen.findByTestId('domain-row-finance');

    await user.click(screen.getByTestId('domain-toggle-finance'));
    await waitFor(() => expect(api.adminUpdateDomain).toHaveBeenCalledWith('finance', { status: 'inactive' }));
    await waitFor(() => expect(toastSuccess).toHaveBeenCalled());
  });

  it('handleCreate short-circuits with a validation toast when slug/name are empty', async () => {
    render(<AdminDomains />, { wrapper });
    const user = userEvent.setup();
    await screen.findByTestId('domain-row-finance');

    await user.click(screen.getByTestId('domain-create-open'));
    // Submit the form directly (the inputs carry `required`, which jsdom doesn't enforce, so the
    // component's OWN guard `if (!slug.trim() || !name.trim())` is what we exercise here).
    const form = (await screen.findByTestId('domain-create-submit')).closest('form')!;
    fireEvent.submit(form);
    await waitFor(() => expect(toastError).toHaveBeenCalledWith('Slug and name are required.'));
    expect(api.adminCreateDomain).not.toHaveBeenCalled();
  });

  it('the create dialog submits a trimmed body and toasts success', async () => {
    render(<AdminDomains />, { wrapper });
    const user = userEvent.setup();
    await screen.findByTestId('domain-row-finance');

    await user.click(screen.getByTestId('domain-create-open'));
    await user.type(await screen.findByTestId('domain-slug-input'), '  tax_recon  ');
    await user.type(screen.getByTestId('domain-name-input'), '  Tax Recon  ');
    await user.click(screen.getByTestId('domain-create-submit'));

    await waitFor(() => expect(api.adminCreateDomain).toHaveBeenCalledTimes(1));
    const body = (api.adminCreateDomain as ReturnType<typeof vi.fn>).mock.calls[0][0];
    expect(body.slug).toBe('tax_recon');
    expect(body.name).toBe('Tax Recon');
    // Optional empty fields collapse to undefined (not '').
    expect(body.vertical).toBeUndefined();
    expect(body.owner_role).toBeUndefined();
    await waitFor(() => expect(toastSuccess).toHaveBeenCalledWith('Domain created.'));
  });

  it('a create failure surfaces the error toast', async () => {
    (api.adminCreateDomain as ReturnType<typeof vi.fn>).mockRejectedValue(new Error('dup'));
    render(<AdminDomains />, { wrapper });
    const user = userEvent.setup();
    await screen.findByTestId('domain-row-finance');

    await user.click(screen.getByTestId('domain-create-open'));
    await user.type(await screen.findByTestId('domain-slug-input'), 'x');
    await user.type(screen.getByTestId('domain-name-input'), 'X');
    await user.click(screen.getByTestId('domain-create-submit'));

    await waitFor(() => expect(toastError).toHaveBeenCalledWith('Could not create domain.'));
  });

  it('the edit dialog opens prefilled and saves the patched fields', async () => {
    render(<AdminDomains />, { wrapper });
    const user = userEvent.setup();
    await screen.findByTestId('domain-row-finance');

    await user.click(screen.getByTestId('domain-edit-finance'));
    const nameInput = await screen.findByTestId('domain-edit-name-input') as HTMLInputElement;
    expect(nameInput.value).toBe('Finance');

    await user.clear(nameInput);
    await user.type(nameInput, 'Finance & Tax');
    await user.click(screen.getByTestId('domain-edit-submit'));

    await waitFor(() => expect(api.adminUpdateDomain).toHaveBeenCalledTimes(1));
    const [slug, body] = (api.adminUpdateDomain as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(slug).toBe('finance');
    expect(body.name).toBe('Finance & Tax');
    expect(body.vertical).toBe('finance');
    await waitFor(() => expect(toastSuccess).toHaveBeenCalledWith('Domain updated.'));
    // On success the edit dialog closes.
    await waitFor(() => expect(screen.queryByTestId('domain-edit-name-input')).not.toBeInTheDocument());
  });

  it('opening the NIST drawer for a row mounts the NistEditor sheet', async () => {
    render(<AdminDomains />, { wrapper });
    const user = userEvent.setup();
    await screen.findByTestId('domain-row-finance');

    await user.click(screen.getByTestId('domain-nist-finance'));
    // The drawer fetches + renders the NIST sheet for that domain.
    expect(await screen.findByTestId('domain-nist-sheet')).toBeInTheDocument();
    await waitFor(() => expect(api.adminGetNistProfile).toHaveBeenCalledWith('finance'));
  });

  it('opening the Redaction drawer for a row mounts the RedactionEditor sheet', async () => {
    render(<AdminDomains />, { wrapper });
    const user = userEvent.setup();
    await screen.findByTestId('domain-row-finance');

    await user.click(screen.getByTestId('domain-redaction-finance'));
    expect(await screen.findByTestId('domain-redaction-sheet')).toBeInTheDocument();
    await waitFor(() => expect(api.adminGetRedaction).toHaveBeenCalledWith('finance'));
  });
});
