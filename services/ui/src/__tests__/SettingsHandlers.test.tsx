import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

// ── API mock ────────────────────────────────────────────────────────────────
vi.mock('@/lib/api', () => ({
  api: {
    user: vi.fn(),
    getNotificationChannels: vi.fn(),
    updateNotificationChannels: vi.fn(),
    getIdentity: vi.fn(),
  },
}));

vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));

// Theme module: the page calls useTheme().set(...) on theme change. A module-
// scoped spy lets us assert the resolved theme value across both branches.
const setThemeSpy = vi.fn();
vi.mock('@/lib/theme', () => ({
  useTheme: () => ({ theme: 'dark', toggle: vi.fn(), set: setThemeSpy }),
}));

import { api } from '@/lib/api';
import { toast } from 'sonner';
import { PrefsProvider } from '@/lib/prefs';
import Settings from '@/pages-next/Settings';
import type { NotificationChannelsResponse, IdentityInfo, User } from '@/types/api';

const CHANNELS: NotificationChannelsResponse = {
  in_app: true,
  email: false,
  fptchat: { enabled: true, configured: true },
};

const ADMIN_USER = {
  name: 'Khoi Pham', email: 'khoi@example.com', roles: ['platform.admin', 'finance.operator'],
} as unknown as User;

const PLAIN_USER = {
  name: 'Lan Tran', email: 'lan@example.com', roles: ['finance.operator'],
} as unknown as User;

// `usePrefs` requires the real PrefsProvider (it throws otherwise) — using the
// real provider also means the density/reduce-motion handlers actually mutate
// state, which is what we want to exercise here.
function withProviders(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
          <PrefsProvider>{ui}</PrefsProvider>
        </IntlProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const m = (k: string) => (api[k as keyof typeof api] as ReturnType<typeof vi.fn>);

describe('Settings — handlers exercised', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    setThemeSpy.mockClear();
    m('user').mockReturnValue(PLAIN_USER);
    m('getNotificationChannels').mockResolvedValue(CHANNELS);
    m('getIdentity').mockResolvedValue({ provider: 'dev', account_url: null } as IdentityInfo);
    m('updateNotificationChannels').mockResolvedValue({});
  });
  afterEach(() => localStorage.clear());

  it('renders the cards and the profile block with derived initials', async () => {
    withProviders(<Settings />);
    expect(await screen.findByText('Language & Region')).toBeInTheDocument();
    expect(screen.getByText('Appearance')).toBeInTheDocument();
    expect(screen.getByText('Lan Tran')).toBeInTheDocument();
    expect(screen.getByText('finance.operator')).toBeInTheDocument();
    // initials = last-2 first-letters of "Lan Tran" → "LT"
    expect(screen.getByText('LT')).toBeInTheDocument();
  });

  it('onLocale persists the locale and warns to reload', async () => {
    const user = userEvent.setup();
    withProviders(<Settings />);
    await screen.findByText('Language & Region');

    await user.click(screen.getByLabelText('Language'));
    await user.click(await screen.findByRole('option', { name: 'English' }));

    expect(localStorage.getItem('aops.locale')).toBe('en');
    expect(toast.info).toHaveBeenCalled();
  });

  it('onDateFormat persists the chosen format', async () => {
    const user = userEvent.setup();
    withProviders(<Settings />);
    await screen.findByText('Language & Region');

    await user.click(screen.getByLabelText('Date format'));
    await user.click(await screen.findByRole('option', { name: 'yyyy-MM-dd' }));

    expect(localStorage.getItem('aops.dateFormat')).toBe('yyyy-MM-dd');
  });

  it('onTimezone persists the chosen timezone', async () => {
    const user = userEvent.setup();
    withProviders(<Settings />);
    await screen.findByText('Language & Region');

    await user.click(screen.getByLabelText('Timezone'));
    await user.click(await screen.findByRole('option', { name: /Asia\/Tokyo/ }));

    expect(localStorage.getItem('aops.timezone')).toBe('Asia/Tokyo');
  });

  it('onThemePref (explicit) persists the pref and calls setTheme with it', async () => {
    const user = userEvent.setup();
    withProviders(<Settings />);
    await screen.findByText('Appearance');

    await user.click(screen.getByLabelText('Theme'));
    await user.click(await screen.findByRole('option', { name: 'Light' }));

    expect(localStorage.getItem('aops.themePref')).toBe('light');
    expect(setThemeSpy).toHaveBeenCalledWith('light');
  });

  it('onThemePref (auto) clears the explicit theme key and resolves system theme', async () => {
    const user = userEvent.setup();
    localStorage.setItem('aops.themePref', 'dark');
    localStorage.setItem('aops.theme', 'dark');
    withProviders(<Settings />);
    await screen.findByText('Appearance');

    await user.click(screen.getByLabelText('Theme'));
    await user.click(await screen.findByRole('option', { name: 'System (auto)' }));

    expect(localStorage.getItem('aops.themePref')).toBe('auto');
    expect(localStorage.getItem('aops.theme')).toBeNull();
    // jsdom matchMedia returns matches:false → system resolves to 'light'
    expect(setThemeSpy).toHaveBeenCalledWith('light');
  });

  it('onDensity sets the active density (aria-pressed + persisted)', async () => {
    const user = userEvent.setup();
    withProviders(<Settings />);
    await screen.findByText('Appearance');

    const compactBtn = screen.getByText('Compact (power users)').closest('button')!;
    await user.click(compactBtn);

    await waitFor(() => expect(compactBtn).toHaveAttribute('aria-pressed', 'true'));
    expect(localStorage.getItem('aops.density')).toBe('compact');
  });

  it('onReduceMotion toggles the reduce-motion pref', async () => {
    const user = userEvent.setup();
    withProviders(<Settings />);
    await screen.findByText('Appearance');

    const rmRow = screen.getByText('Reduce motion').closest('label')!;
    const rmCb = rmRow.querySelector('button[role="checkbox"]')!;
    await user.click(rmCb);

    await waitFor(() => expect(localStorage.getItem('aops.reduceMotion')).toBe('1'));
  });

  it('onNotifToggle(email) PUTs the new prefs and toasts success', async () => {
    const user = userEvent.setup();
    withProviders(<Settings />);
    await screen.findByText('Language & Region');

    const emailRow = screen.getByText('Email').closest('label')!;
    const emailCb = emailRow.querySelector('button[role="checkbox"]')!;
    await user.click(emailCb); // off → on

    await waitFor(() =>
      expect(api.updateNotificationChannels).toHaveBeenCalledWith(
        expect.objectContaining({ in_app: true, email: true, teams: false, zalo: false }),
      ),
    );
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
  });

  it('onNotifToggle(inApp) PUTs via the in-app branch', async () => {
    const user = userEvent.setup();
    withProviders(<Settings />);
    await screen.findByText('Language & Region');

    const inAppRow = screen.getByText('In-app').closest('label')!;
    const inAppCb = inAppRow.querySelector('button[role="checkbox"]')!;
    await user.click(inAppCb); // on → off

    await waitFor(() =>
      expect(api.updateNotificationChannels).toHaveBeenCalledWith(
        expect.objectContaining({ in_app: false, email: false }),
      ),
    );
  });

  it('a failed channel save surfaces an error toast', async () => {
    m('updateNotificationChannels').mockRejectedValue(new Error('boom'));
    const user = userEvent.setup();
    withProviders(<Settings />);
    await screen.findByText('Language & Region');

    const emailRow = screen.getByText('Email').closest('label')!;
    const emailCb = emailRow.querySelector('button[role="checkbox"]')!;
    await user.click(emailCb);

    await waitFor(() => expect(toast.error).toHaveBeenCalled());
  });

  it('admin cross-links render for platform.admin', async () => {
    m('user').mockReturnValue(ADMIN_USER);
    withProviders(<Settings />);
    expect(await screen.findByTestId('settings-admin-section')).toBeInTheDocument();
    expect(screen.getByTestId('settings-admin-link-/admin/rbac')).toBeInTheDocument();
  });

  it('"?" avatar fallback when the user has no name', async () => {
    m('user').mockReturnValue({ roles: [] } as unknown as User);
    withProviders(<Settings />);
    await screen.findByText('Language & Region');
    expect(screen.getAllByText('?').length).toBeGreaterThan(0);
  });
});
