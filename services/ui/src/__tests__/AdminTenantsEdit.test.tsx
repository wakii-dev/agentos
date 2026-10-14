import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    adminListTenants: vi.fn(),
    adminCreateTenant: vi.fn(),
    adminUpdateTenant: vi.fn(),
  },
}));

vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import { api } from '@/lib/api';
import { toast } from 'sonner';
import Tenants from '@/pages-next/admin/Tenants';
import type { TenantMeta } from '@/types/api';

const TENANTS: TenantMeta[] = [
  { slug: 'frt', display_name: 'FRT', sub_label: 'FRT · Hội sở', logo: 'F', brand_color: '#8b5cf6', status: 'active' },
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

const mock = (fn: unknown) => fn as ReturnType<typeof vi.fn>;

describe('Admin Tenants — edit + validation flows', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mock(api.adminListTenants).mockResolvedValue(TENANTS);
  });

  it('create form blocks submit when slug/display_name are empty', async () => {
    const user = userEvent.setup();
    withProviders(<Tenants />);
    await waitFor(() => expect(screen.getByTestId('tenant-create-open')).toBeInTheDocument());

    await user.click(screen.getByTestId('tenant-create-open'));
    const dialog = await screen.findByRole('dialog');
    within(dialog).getByTestId('tenant-slug-input').removeAttribute('required');
    within(dialog).getByTestId('tenant-name-input').removeAttribute('required');

    await user.click(within(dialog).getByTestId('tenant-create-submit'));

    expect(api.adminCreateTenant).not.toHaveBeenCalled();
    expect(toast.error).toHaveBeenCalled();
  });

  it('opening Edit pre-fills the form and saving calls adminUpdateTenant with edited fields', async () => {
    mock(api.adminUpdateTenant).mockResolvedValue({ ...TENANTS[0], display_name: 'FRT HQ' });
    const user = userEvent.setup();
    withProviders(<Tenants />);

    await waitFor(() => expect(screen.getByTestId('tenant-edit-frt')).toBeInTheDocument());
    await user.click(screen.getByTestId('tenant-edit-frt'));

    const dialog = await screen.findByRole('dialog');
    const nameInput = within(dialog).getByTestId('tenant-edit-name-input') as HTMLInputElement;
    // pre-filled with the row's display name
    expect(nameInput.value).toBe('FRT');

    await user.clear(nameInput);
    await user.type(nameInput, 'FRT HQ');
    await user.click(within(dialog).getByTestId('tenant-edit-submit'));

    await waitFor(() =>
      expect(api.adminUpdateTenant).toHaveBeenCalledWith(
        'frt',
        expect.objectContaining({ display_name: 'FRT HQ' }),
      ),
    );
    expect(toast.success).toHaveBeenCalled();
    // dialog closes on success
    await waitFor(() => expect(screen.queryByTestId('tenant-edit-submit')).toBeNull());
  });

  it('toggling a tenant status calls adminUpdateTenant with the flipped status', async () => {
    mock(api.adminUpdateTenant).mockResolvedValue({ ...TENANTS[1], status: 'active' });
    const user = userEvent.setup();
    withProviders(<Tenants />);

    await waitFor(() => expect(screen.getByTestId('tenant-toggle-long_chau')).toBeInTheDocument());
    await user.click(screen.getByTestId('tenant-toggle-long_chau'));
    await waitFor(() =>
      expect(api.adminUpdateTenant).toHaveBeenCalledWith('long_chau', { status: 'active' }),
    );
  });

  it('shows the empty state when no tenants exist', async () => {
    mock(api.adminListTenants).mockResolvedValue([]);
    withProviders(<Tenants />);
    await waitFor(() =>
      expect(screen.getByText(enMessages['admin.tenants.empty'])).toBeInTheDocument(),
    );
  });

  it('shows an error state when the tenant query rejects', async () => {
    mock(api.adminListTenants).mockRejectedValue(new Error('tenant-fail'));
    withProviders(<Tenants />);
    await waitFor(() => expect(screen.getByRole('button', { name: /retry|try again|thử lại/i })).toBeInTheDocument());
  });
});
