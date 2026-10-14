import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    adminListRbacPermissions: vi.fn(),
    adminListRoles: vi.fn(),
    adminSetRbacPermission: vi.fn(),
  },
}));

vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import { api } from '@/lib/api';
import { toast } from 'sonner';
import Rbac from '@/pages-next/admin/Rbac';
import type { RbacPermission } from '@/types/api';

const ROLES = [
  'builder.finance', 'builder.tax', 'finance.approver', 'finance.auditor',
  'finance.operator', 'finance.tax_lead', 'platform.admin', 'workflow.publish',
];

const PERMISSIONS: RbacPermission[] = [
  {
    permission_key: 'metrics.read',
    label: 'Read value-metrics',
    roles: ['finance.tax_lead', 'finance.operator', 'finance.approver', 'finance.auditor', 'platform.admin'],
    default_roles: ['finance.tax_lead', 'finance.operator', 'finance.approver', 'finance.auditor', 'platform.admin'],
    admin_floor: false,
    source: 'default',
    version: 1,
  },
  {
    permission_key: 'tenants.admin',
    label: 'Tenant admin',
    roles: ['platform.admin'],
    default_roles: ['platform.admin'],
    admin_floor: true,
    source: 'default',
    version: 1,
  },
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

describe('Admin RBAC matrix page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    (api.adminListRbacPermissions as ReturnType<typeof vi.fn>).mockResolvedValue(PERMISSIONS);
    (api.adminListRoles as ReturnType<typeof vi.fn>).mockResolvedValue(ROLES);
  });

  it('lists permissions with their allowed roles', async () => {
    withProviders(<Rbac />);
    await waitFor(() => expect(screen.getByTestId('rbac-row-metrics.read')).toBeInTheDocument());
    expect(screen.getByTestId('rbac-row-tenants.admin')).toBeInTheDocument();
    // a role badge is rendered for an allowed role
    expect(screen.getAllByText('finance.auditor').length).toBeGreaterThan(0);
  });

  it('editing toggles a role and PUTs the new set', async () => {
    (api.adminSetRbacPermission as ReturnType<typeof vi.fn>).mockResolvedValue({
      ...PERMISSIONS[0], roles: [...PERMISSIONS[0].roles, 'builder.tax'], source: 'db',
    });
    const user = userEvent.setup();
    withProviders(<Rbac />);

    await waitFor(() => expect(screen.getByTestId('rbac-edit-metrics.read')).toBeInTheDocument());
    await user.click(screen.getByTestId('rbac-edit-metrics.read'));

    // add builder.tax (not currently in the set)
    await user.click(screen.getByTestId('rbac-role-cb-builder.tax'));
    await user.click(screen.getByTestId('rbac-save'));

    await waitFor(() =>
      expect(api.adminSetRbacPermission).toHaveBeenCalledWith(
        'metrics.read', expect.arrayContaining(['builder.tax', 'platform.admin']),
      ),
    );
  });

  it('admin-floor permission shows the floor note and locks platform.admin', async () => {
    const user = userEvent.setup();
    withProviders(<Rbac />);

    await waitFor(() => expect(screen.getByTestId('rbac-edit-tenants.admin')).toBeInTheDocument());
    await user.click(screen.getByTestId('rbac-edit-tenants.admin'));

    expect(screen.getByTestId('rbac-admin-floor-note')).toBeInTheDocument();
    // platform.admin checkbox is disabled (un-removable floor)
    expect(screen.getByTestId('rbac-role-cb-platform.admin')).toBeDisabled();
  });

  it('open-to-all permission is read-only: shows the open-all badge + hint, no Edit button', async () => {
    // spec rbac-open-to-all-drift (OQ-1 = Cách A): open-to-all perms resolve
    // dynamically to VALID_ROLES, the DB row is ignored and the server rejects a
    // matrix write (422) — so the UI must NOT offer an Edit button, it shows the
    // "open to any role" hint + an "Open to all" source badge instead.
    const openToAll: RbacPermission = {
      permission_key: 'teams.list',
      label: 'List AI team drafts (owner-scoped)',
      roles: [...ROLES],
      default_roles: [...ROLES],
      admin_floor: false,
      open_to_all: true,
      source: 'open_all',
      version: 1,
    };
    (api.adminListRbacPermissions as ReturnType<typeof vi.fn>).mockResolvedValue([
      openToAll, ...PERMISSIONS,
    ]);
    withProviders(<Rbac />);

    await waitFor(() => expect(screen.getByTestId('rbac-row-teams.list')).toBeInTheDocument());
    // read-only hint present, Edit button absent for the open-to-all row
    expect(screen.getByTestId('rbac-openall-teams.list')).toBeInTheDocument();
    expect(screen.queryByTestId('rbac-edit-teams.list')).not.toBeInTheDocument();
    // the hint text + the "Open to all" source badge are rendered
    expect(screen.getByText(enMessages['admin.rbac.openAllHint'])).toBeInTheDocument();
    expect(screen.getByText(enMessages['admin.rbac.source.openAll'])).toBeInTheDocument();
    // a normal permission still exposes its Edit button (regression guard)
    expect(screen.getByTestId('rbac-edit-metrics.read')).toBeInTheDocument();
  });

  it('blocks an empty role set client-side (does not PUT)', async () => {
    const user = userEvent.setup();
    withProviders(<Rbac />);

    await waitFor(() => expect(screen.getByTestId('rbac-edit-metrics.read')).toBeInTheDocument());
    await user.click(screen.getByTestId('rbac-edit-metrics.read'));

    // uncheck every currently-checked role
    for (const role of PERMISSIONS[0].roles) {
      const cb = screen.getByTestId(`rbac-role-cb-${role}`);
      if ((cb as HTMLInputElement).getAttribute('data-state') === 'checked' || (cb as HTMLInputElement).getAttribute('aria-checked') === 'true') {
        await user.click(cb);
      }
    }
    await user.click(screen.getByTestId('rbac-save'));

    expect(api.adminSetRbacPermission).not.toHaveBeenCalled();
    expect(toast.error).toHaveBeenCalled();
  });
});
