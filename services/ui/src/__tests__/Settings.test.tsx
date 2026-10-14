import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

// ─── Mocks ───────────────────────────────────────────────────────────────────
// api.user() is the SAME auth source AppShell reads for the platform.admin gate;
// the admin cross-link section reuses that exact check.
vi.mock('@/lib/api', () => ({
  api: {
    user: vi.fn(),
    getNotificationChannels: vi.fn(() =>
      Promise.resolve({ in_app: true, email: false, teams: false, zalo: false, fptchat: { enabled: false, configured: false } }),
    ),
    updateNotificationChannels: vi.fn(() => Promise.resolve({})),
    getIdentity: vi.fn(() => Promise.resolve({ provider: 'keycloak', account_url: 'https://kc.example/account' })),
  },
}));
vi.mock('@/lib/theme', () => ({ useTheme: () => ({ set: vi.fn(), theme: 'light', toggle: vi.fn() }) }));
vi.mock('@/lib/prefs', () => ({
  usePrefs: () => ({ density: 'normal', reduceMotion: false, setDensity: vi.fn(), setReduceMotion: vi.fn() }),
}));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));

import { api } from '@/lib/api';
import Settings from '@/pages-next/Settings';

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter>{children}</MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

describe('Settings admin cross-link', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('shows the Administration section with links to /admin/tenants & /admin/domains for a platform admin', () => {
    (api.user as ReturnType<typeof vi.fn>).mockReturnValue({
      name: 'Admin User', email: 'a@frt.vn', roles: ['platform.admin'],
    });
    render(<Settings />, { wrapper });

    expect(screen.getByTestId('settings-admin-section')).toBeInTheDocument();
    expect(screen.getByText('Administration')).toBeInTheDocument();

    const tenantLink = screen.getByTestId('settings-admin-link-/admin/tenants');
    expect(tenantLink).toHaveAttribute('href', '/admin/tenants');
    const domainLink = screen.getByTestId('settings-admin-link-/admin/domains');
    expect(domainLink).toHaveAttribute('href', '/admin/domains');
    // The other real routes are linked too.
    expect(screen.getByTestId('settings-admin-link-/admin/rbac')).toHaveAttribute('href', '/admin/rbac');
    expect(screen.getByTestId('settings-admin-link-/admin/settings')).toHaveAttribute('href', '/admin/settings');
  });

  it('does NOT render the Administration section for a non-admin user', () => {
    (api.user as ReturnType<typeof vi.fn>).mockReturnValue({
      name: 'Regular User', email: 'u@frt.vn', roles: ['ops.member'],
    });
    render(<Settings />, { wrapper });

    expect(screen.queryByTestId('settings-admin-section')).not.toBeInTheDocument();
    expect(screen.queryByText('Administration')).not.toBeInTheDocument();
    expect(screen.queryByTestId('settings-admin-link-/admin/tenants')).not.toBeInTheDocument();
  });

  it('renders nothing for the admin section when user is null (no empty card)', () => {
    (api.user as ReturnType<typeof vi.fn>).mockReturnValue(null);
    render(<Settings />, { wrapper });
    expect(screen.queryByTestId('settings-admin-section')).not.toBeInTheDocument();
  });
});

describe('Settings honest truth-in-settings', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    (api.user as ReturnType<typeof vi.fn>).mockReturnValue({
      name: 'Regular User', email: 'u@frt.vn', roles: ['ops.member'],
    });
    (api.getNotificationChannels as ReturnType<typeof vi.fn>).mockResolvedValue({
      in_app: true, email: false, teams: false, zalo: false, fptchat: { enabled: false, configured: false },
    });
    (api.getIdentity as ReturnType<typeof vi.fn>).mockResolvedValue({
      provider: 'keycloak', account_url: 'https://kc.example/account',
    });
  });

  it('notifications: shows FPT Chat (the real channel) and NOT the fake Teams/Zalo placeholders', async () => {
    render(<Settings />, { wrapper });
    // FPT Chat row is the platform's real delivery channel.
    expect(await screen.findByTestId('settings-notif-fptchat')).toBeInTheDocument();
    expect(screen.getByText('FPT Chat')).toBeInTheDocument();
    // No aspirational "coming soon" Teams / Zalo rows.
    expect(screen.queryByText('Microsoft Teams')).not.toBeInTheDocument();
    expect(screen.queryByText('Zalo')).not.toBeInTheDocument();
    expect(screen.queryByText(/Sprint 15/)).not.toBeInTheDocument();
  });

  it('notifications: no non-functional "Email digest frequency" control; shows honest delivery note', async () => {
    render(<Settings />, { wrapper });
    await screen.findByTestId('settings-notif-fptchat');
    // The dummy, never-persisted "Email digest frequency" Select is removed.
    expect(screen.queryByText('Email digest frequency')).not.toBeInTheDocument();
    expect(screen.queryByText('Instant (default)')).not.toBeInTheDocument();
    expect(screen.queryByText('Daily 18:00')).not.toBeInTheDocument();
    // An honest note explains delivery is via FPT Chat.
    expect(screen.getByTestId('settings-notif-delivery-note')).toBeInTheDocument();
  });

  it('security: no fabricated MFA/SSO/device status — managed-in-Keycloak + real IdP link', async () => {
    render(<Settings />, { wrapper });
    // Real link to the account console (not a fake "3 devices" counter) — appears
    // once the identity query resolves.
    const link = await screen.findByTestId('settings-security-idp-link');
    expect(link).toHaveAttribute('href', 'https://kc.example/account');
    // Honest "managed in Keycloak" badge replaces the old hardcoded "Enabled/Active".
    expect(screen.getAllByText('Managed in Keycloak').length).toBeGreaterThan(0);
    // The fabricated device count is gone.
    expect(screen.queryByText(/3 devices/)).not.toBeInTheDocument();
  });

  it('security: dev-auth shows an honest "not available" note, no IdP link', async () => {
    (api.getIdentity as ReturnType<typeof vi.fn>).mockResolvedValue({ provider: 'dev', account_url: null });
    render(<Settings />, { wrapper });
    expect(await screen.findByTestId('settings-security-dev')).toBeInTheDocument();
    expect(screen.queryByTestId('settings-security-idp-link')).not.toBeInTheDocument();
  });

  it('appearance: all three density toggles render (overlap-fix sanity)', async () => {
    render(<Settings />, { wrapper });
    // Labels come from en.json density* keys; the group + 3 buttons must exist.
    expect(screen.getByText('Comfortable (default)')).toBeInTheDocument();
    expect(screen.getByText('Compact (power users)')).toBeInTheDocument();
    expect(screen.getByText('Roomy (accessible)')).toBeInTheDocument();
  });
});
