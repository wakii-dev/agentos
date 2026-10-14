import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    listTenants: vi.fn(),
    adminListTenants: vi.fn(),
    adminCreateTenant: vi.fn(),
    adminUpdateTenant: vi.fn(),
  },
}));

vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import { api } from '@/lib/api';
import { TenantProvider, useTenant } from '@/lib/tenant';
import AdminTenants from '@/pages-next/admin/Tenants';
import type { TenantMeta } from '@/types/api';

const TENANTS: TenantMeta[] = [
  { slug: 'frt', display_name: 'FRT', sub_label: 'FRT · Hội sở', logo: 'F', brand_color: '#8b5cf6', status: 'active' },
  { slug: 'fptshop', display_name: 'FPT Shop', sub_label: 'FRT · FPT Shop', logo: 'FS', brand_color: '#f97316', status: 'active' },
  { slug: 'long_chau', display_name: 'Long Châu', sub_label: 'FRT · Long Châu', logo: 'LC', brand_color: '#3b82f6', status: 'inactive' },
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

describe('Admin Tenants page', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('lists ALL tenants including inactive from adminListTenants', async () => {
    (api.adminListTenants as ReturnType<typeof vi.fn>).mockResolvedValue(TENANTS);
    withProviders(<AdminTenants />);

    await waitFor(() => expect(screen.getByTestId('tenant-row-frt')).toBeInTheDocument());
    expect(screen.getByTestId('tenant-row-fptshop')).toBeInTheDocument();
    // inactive tenant still listed in the admin table
    expect(screen.getByTestId('tenant-row-long_chau')).toBeInTheDocument();
    expect(screen.getByText('Long Châu')).toBeInTheDocument();
  });

  it('toggling the Switch calls adminUpdateTenant with the flipped status', async () => {
    (api.adminListTenants as ReturnType<typeof vi.fn>).mockResolvedValue(TENANTS);
    (api.adminUpdateTenant as ReturnType<typeof vi.fn>).mockResolvedValue({ ...TENANTS[2], status: 'active' });
    const user = userEvent.setup();
    withProviders(<AdminTenants />);

    await waitFor(() => expect(screen.getByTestId('tenant-toggle-long_chau')).toBeInTheDocument());
    // long_chau is inactive → toggling should activate it
    await user.click(screen.getByTestId('tenant-toggle-long_chau'));
    await waitFor(() =>
      expect(api.adminUpdateTenant).toHaveBeenCalledWith('long_chau', { status: 'active' }),
    );

    // an active tenant toggles the other way
    await user.click(screen.getByTestId('tenant-toggle-frt'));
    await waitFor(() =>
      expect(api.adminUpdateTenant).toHaveBeenCalledWith('frt', { status: 'inactive' }),
    );
  });

  it('creating a tenant calls adminCreateTenant with the form body', async () => {
    (api.adminListTenants as ReturnType<typeof vi.fn>).mockResolvedValue(TENANTS);
    (api.adminCreateTenant as ReturnType<typeof vi.fn>).mockResolvedValue({
      slug: 'fpt_telecom', display_name: 'FPT Telecom', sub_label: '', logo: '', brand_color: '', status: 'active',
    });
    const user = userEvent.setup();
    withProviders(<AdminTenants />);

    await waitFor(() => expect(screen.getByTestId('tenant-create-open')).toBeInTheDocument());
    await user.click(screen.getByTestId('tenant-create-open'));

    await user.type(screen.getByTestId('tenant-slug-input'), 'fpt_telecom');
    await user.type(screen.getByTestId('tenant-name-input'), 'FPT Telecom');
    await user.click(screen.getByTestId('tenant-create-submit'));

    await waitFor(() =>
      expect(api.adminCreateTenant).toHaveBeenCalledWith(
        expect.objectContaining({ slug: 'fpt_telecom', display_name: 'FPT Telecom' }),
      ),
    );
  });
});

describe('TenantProvider — DB-driven switcher list', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
  });

  function Probe() {
    const { tenants, tenant, metaFor } = useTenant();
    return (
      <div>
        <div data-testid="active">{tenant}</div>
        <ul>
          {tenants.map((t) => (
            <li key={t.slug} data-testid={`opt-${t.slug}`}>{metaFor(t.slug).display_name}</li>
          ))}
        </ul>
      </div>
    );
  }

  it('fetches GET /tenants and exposes the list + meta to consumers', async () => {
    // Only active tenants are returned by GET /tenants (switcher list).
    const active = TENANTS.filter((t) => t.status === 'active');
    (api.listTenants as ReturnType<typeof vi.fn>).mockResolvedValue(active);

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <TenantProvider>
          <Probe />
        </TenantProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => expect(screen.getByTestId('opt-frt')).toBeInTheDocument());
    expect(screen.getByTestId('opt-fptshop')).toBeInTheDocument();
    // inactive tenant is NOT offered in the switcher
    expect(screen.queryByTestId('opt-long_chau')).toBeNull();
    // with no JWT/URL/storage hint, the active tenant defaults to the first slug
    await waitFor(() => expect(screen.getByTestId('active').textContent).toBe('frt'));
  });

  it('resolves the active tenant from the JWT chain claim, validated against the list', async () => {
    // JWT with chain=fptshop (header.payload.sig — payload base64url of {"chain":"fptshop"}).
    const payload = btoa(JSON.stringify({ chain: 'fptshop' })).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    localStorage.setItem('agentops.token', `h.${payload}.s`);
    (api.listTenants as ReturnType<typeof vi.fn>).mockResolvedValue(TENANTS.filter((t) => t.status === 'active'));

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <TenantProvider>
          <Probe />
        </TenantProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => expect(screen.getByTestId('active').textContent).toBe('fptshop'));
  });
});
