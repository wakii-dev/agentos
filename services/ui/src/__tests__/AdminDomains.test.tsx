import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    adminListDomains: vi.fn(),
    adminCreateDomain: vi.fn(),
    adminUpdateDomain: vi.fn(),
    adminGetNistProfile: vi.fn(),
    adminUpdateNistProfile: vi.fn(),
    adminGetRedaction: vi.fn(),
    adminUpdateRedaction: vi.fn(),
    adminListTenants: vi.fn(),
    adminListTenantDomains: vi.fn(),
    adminSetTenantDomain: vi.fn(),
  },
}));

vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import { api } from '@/lib/api';
import AdminDomains from '@/pages-next/admin/Domains';
import type { DomainMeta, NistProfile, RedactionPolicy, TenantMeta, TenantDomainBinding } from '@/types/api';

const DOMAINS: DomainMeta[] = [
  { slug: 'finance', name: 'Finance', vertical: 'finance', owner_role: 'finance.manager', default_approver_role: 'finance.director', status: 'active', template_ids: [], keywords: [] },
  { slug: 'hr', name: 'Human Resources', vertical: 'hr', owner_role: 'hr.manager', default_approver_role: 'hr.director', status: 'inactive', template_ids: [], keywords: [] },
];

const TENANTS: TenantMeta[] = [
  { slug: 'frt', display_name: 'FRT', sub_label: '', logo: 'F', brand_color: '#000', status: 'active' },
  { slug: 'long_chau', display_name: 'Long Châu', sub_label: '', logo: 'LC', brand_color: '#3b82f6', status: 'active' },
];

const NIST: NistProfile = {
  vertical: 'finance', name: 'finance', mandatory_controls: ['PR.AC-1'], delegation_max: 'L3',
  confidence_threshold: 0.8, amount_threshold_vnd: 50000000, extra: { max_ai_turns: 5 }, version: 2, updated_by: 'seed',
};

const REDACTION: RedactionPolicy[] = [
  { domain: 'finance', feature: 'tax_reconciliation', mask_identity: true, mask_sample_values: false, preserve_deidentified_amounts: true, extra: {}, version: 1, updated_by: 'seed' },
];

function withProviders(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
          {ui}
        </IntlProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('Admin Domains page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    (api.adminListDomains as ReturnType<typeof vi.fn>).mockResolvedValue(DOMAINS);
    (api.adminListTenants as ReturnType<typeof vi.fn>).mockResolvedValue(TENANTS);
    (api.adminGetNistProfile as ReturnType<typeof vi.fn>).mockResolvedValue(NIST);
    (api.adminGetRedaction as ReturnType<typeof vi.fn>).mockResolvedValue(REDACTION);
    (api.adminListTenantDomains as ReturnType<typeof vi.fn>).mockResolvedValue([] as TenantDomainBinding[]);
  });

  it('lists ALL domains including inactive from adminListDomains', async () => {
    withProviders(<AdminDomains />);
    await waitFor(() => expect(screen.getByTestId('domain-row-finance')).toBeInTheDocument());
    // inactive domain still listed in the admin table
    expect(screen.getByTestId('domain-row-hr')).toBeInTheDocument();
    expect(screen.getByText('Human Resources')).toBeInTheDocument();
  });

  it('creating a domain calls adminCreateDomain with the form body', async () => {
    (api.adminCreateDomain as ReturnType<typeof vi.fn>).mockResolvedValue({
      ...DOMAINS[0], slug: 'tax', name: 'Tax',
    });
    const user = userEvent.setup();
    withProviders(<AdminDomains />);

    await waitFor(() => expect(screen.getByTestId('domain-create-open')).toBeInTheDocument());
    await user.click(screen.getByTestId('domain-create-open'));
    await user.type(screen.getByTestId('domain-slug-input'), 'tax');
    await user.type(screen.getByTestId('domain-name-input'), 'Tax');
    await user.click(screen.getByTestId('domain-create-submit'));

    await waitFor(() =>
      expect(api.adminCreateDomain).toHaveBeenCalledWith(
        expect.objectContaining({ slug: 'tax', name: 'Tax' }),
      ),
    );
  });

  it('toggling the status Switch calls adminUpdateDomain with the flipped status', async () => {
    (api.adminUpdateDomain as ReturnType<typeof vi.fn>).mockResolvedValue({ ...DOMAINS[1], status: 'active' });
    const user = userEvent.setup();
    withProviders(<AdminDomains />);

    await waitFor(() => expect(screen.getByTestId('domain-toggle-hr')).toBeInTheDocument());
    await user.click(screen.getByTestId('domain-toggle-hr'));
    await waitFor(() =>
      expect(api.adminUpdateDomain).toHaveBeenCalledWith('hr', { status: 'active' }),
    );
  });

  it('NIST editor shows the audit notice and saving calls adminUpdateNistProfile', async () => {
    (api.adminUpdateNistProfile as ReturnType<typeof vi.fn>).mockResolvedValue(NIST);
    const user = userEvent.setup();
    withProviders(<AdminDomains />);

    await waitFor(() => expect(screen.getByTestId('domain-nist-finance')).toBeInTheDocument());
    await user.click(screen.getByTestId('domain-nist-finance'));

    // "compliance — edits are versioned & audited" framing is visible
    await waitFor(() => expect(screen.getByTestId('domain-nist-audit-notice')).toBeInTheDocument());
    expect(screen.getByTestId('domain-nist-audit-notice')).toHaveTextContent(/versioned and audited/i);

    await waitFor(() => expect(screen.getByTestId('nist-save')).toBeInTheDocument());
    await user.click(screen.getByTestId('nist-save'));

    await waitFor(() =>
      expect(api.adminUpdateNistProfile).toHaveBeenCalledWith(
        'finance',
        expect.objectContaining({ delegation_max: 'L3', mandatory_controls: ['PR.AC-1'] }),
      ),
    );
  });

  it('redaction editor toggles a mask flag via adminUpdateRedaction', async () => {
    (api.adminUpdateRedaction as ReturnType<typeof vi.fn>).mockResolvedValue({ ...REDACTION[0], mask_sample_values: true });
    const user = userEvent.setup();
    withProviders(<AdminDomains />);

    await waitFor(() => expect(screen.getByTestId('domain-redaction-finance')).toBeInTheDocument());
    await user.click(screen.getByTestId('domain-redaction-finance'));

    // PII audit framing is visible
    await waitFor(() => expect(screen.getByTestId('domain-redaction-audit-notice')).toBeInTheDocument());
    expect(screen.getByTestId('domain-redaction-audit-notice')).toHaveTextContent(/versioned and audited/i);

    await waitFor(() =>
      expect(screen.getByTestId('redaction-toggle-tax_reconciliation-mask_sample_values')).toBeInTheDocument(),
    );
    await user.click(screen.getByTestId('redaction-toggle-tax_reconciliation-mask_sample_values'));

    await waitFor(() =>
      expect(api.adminUpdateRedaction).toHaveBeenCalledWith(
        'finance',
        expect.objectContaining({ feature: 'tax_reconciliation', mask_sample_values: true }),
      ),
    );
  });

  it('tenant×domain matrix toggle calls adminSetTenantDomain', async () => {
    (api.adminSetTenantDomain as ReturnType<typeof vi.fn>).mockResolvedValue({
      tenant_id: 'frt', domain_id: 'finance', enabled: false, default_vertical: false,
    });
    const user = userEvent.setup();
    withProviders(<AdminDomains />);

    await waitFor(() => expect(screen.getByTestId('matrix-tenant-select')).toBeInTheDocument());
    // pick a tenant from the (reused) admin tenant list
    await user.click(screen.getByTestId('matrix-tenant-select'));
    await waitFor(() => expect(screen.getByText('Long Châu')).toBeInTheDocument());
    await user.click(screen.getByText('Long Châu'));

    await waitFor(() => expect(screen.getByTestId('matrix-toggle-finance')).toBeInTheDocument());
    // no bindings → all enabled; toggling off persists a disabled binding
    await user.click(screen.getByTestId('matrix-toggle-finance'));

    await waitFor(() =>
      expect(api.adminSetTenantDomain).toHaveBeenCalledWith('long_chau', 'finance', false),
    );
  });
});
