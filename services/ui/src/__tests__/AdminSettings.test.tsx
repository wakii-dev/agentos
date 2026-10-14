import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    adminListTenants: vi.fn(),
    listTenantFlags: vi.fn(),
    setTenantFlag: vi.fn(),
  },
}));

vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import { api } from '@/lib/api';
import AdminSettings from '@/pages-next/admin/Settings';
import type { TenantFlag, TenantMeta } from '@/types/api';

const TENANTS: TenantMeta[] = [
  { slug: 'frt', display_name: 'FRT', sub_label: 'FRT · Hội sở', logo: 'F', brand_color: '#8b5cf6', status: 'active' },
  { slug: 'fptshop', display_name: 'FPT Shop', sub_label: 'FRT · FPT Shop', logo: 'FS', brand_color: '#f97316', status: 'active' },
];

const FLAGS_DEFAULT: TenantFlag[] = [
  {
    key: 'validation.strict_output_schema',
    label: 'admin.flags.strict_output_schema',
    description: 'admin.flags.strict_output_schema.desc',
    enabled: false,
    source: 'default',
    risk: null,
    security_sensitive: false,
  },
];

// config-sot P3: a live-action flag (frtai) carries risk=live_action so the FE
// renders a warning + requires a confirm before enabling.
const FLAGS_WITH_LIVE_ACTION: TenantFlag[] = [
  ...FLAGS_DEFAULT,
  {
    key: 'frtai.resubmit_live',
    label: 'admin.flags.frtai_resubmit_live',
    description: 'admin.flags.frtai_resubmit_live.desc',
    enabled: false,
    source: 'default',
    risk: 'live_action',
    security_sensitive: false,
  },
];

// config-sot P3: a security-sensitive flag whose SAFE state is ON (e.g. PII
// redaction). The dangerous direction is DISABLING it, so the confirm gate must
// fire when toggling OFF (not on enable).
const FLAGS_WITH_SECURITY_ON: TenantFlag[] = [
  ...FLAGS_DEFAULT,
  {
    key: 'redaction.enabled',
    label: 'admin.flags.redaction_enabled',
    description: 'admin.flags.redaction_enabled.desc',
    enabled: true,
    source: 'default',
    risk: null,
    security_sensitive: true,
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

describe('Admin Settings (per-tenant feature flags) page', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('renders flags for the default-selected tenant with a source badge', async () => {
    (api.adminListTenants as ReturnType<typeof vi.fn>).mockResolvedValue(TENANTS);
    (api.listTenantFlags as ReturnType<typeof vi.fn>).mockResolvedValue(FLAGS_DEFAULT);

    withProviders(<AdminSettings />);

    // Flags load for the first tenant (frt) once the selector defaults to it.
    await waitFor(() =>
      expect(screen.getByTestId('flag-row-validation.strict_output_schema')).toBeInTheDocument(),
    );
    expect(api.listTenantFlags).toHaveBeenCalledWith('frt');
    // Label + description from i18n + source badge.
    expect(screen.getByText('Strict output schema')).toBeInTheDocument();
    expect(screen.getByTestId('flag-source-validation.strict_output_schema')).toHaveTextContent('Default');
  });

  it('toggling the Switch calls setTenantFlag with the selected tenant + flag key + value', async () => {
    (api.adminListTenants as ReturnType<typeof vi.fn>).mockResolvedValue(TENANTS);
    (api.listTenantFlags as ReturnType<typeof vi.fn>).mockResolvedValue(FLAGS_DEFAULT);
    (api.setTenantFlag as ReturnType<typeof vi.fn>).mockResolvedValue({
      ...FLAGS_DEFAULT[0], enabled: true, source: 'tenant',
    });
    const user = userEvent.setup();

    withProviders(<AdminSettings />);

    await waitFor(() =>
      expect(screen.getByTestId('flag-toggle-validation.strict_output_schema')).toBeInTheDocument(),
    );
    await user.click(screen.getByTestId('flag-toggle-validation.strict_output_schema'));

    await waitFor(() =>
      expect(api.setTenantFlag).toHaveBeenCalledWith('frt', 'validation.strict_output_schema', true),
    );
  });

  it('switching the target tenant re-queries flags for that tenant', async () => {
    (api.adminListTenants as ReturnType<typeof vi.fn>).mockResolvedValue(TENANTS);
    (api.listTenantFlags as ReturnType<typeof vi.fn>).mockResolvedValue(FLAGS_DEFAULT);
    const user = userEvent.setup();

    withProviders(<AdminSettings />);

    await waitFor(() => expect(api.listTenantFlags).toHaveBeenCalledWith('frt'));
    // The tenant picker is a Radix Select (a combobox button + portal listbox),
    // not a native <select> — open it then click the option.
    await user.click(screen.getByTestId('flag-tenant-select'));
    await user.click(await screen.findByRole('option', { name: /FPT Shop/ }));

    await waitFor(() => expect(api.listTenantFlags).toHaveBeenCalledWith('fptshop'));
  });

  it('renders a live-action warning badge + text for a risk=live_action flag', async () => {
    (api.adminListTenants as ReturnType<typeof vi.fn>).mockResolvedValue(TENANTS);
    (api.listTenantFlags as ReturnType<typeof vi.fn>).mockResolvedValue(FLAGS_WITH_LIVE_ACTION);

    withProviders(<AdminSettings />);

    await waitFor(() =>
      expect(screen.getByTestId('flag-risk-frtai.resubmit_live')).toBeInTheDocument(),
    );
    expect(screen.getByTestId('flag-warning-frtai.resubmit_live')).toBeInTheDocument();
    // A non-live flag has no warning badge.
    expect(screen.queryByTestId('flag-risk-validation.strict_output_schema')).toBeNull();
  });

  it('enabling a live-action flag requires confirmation; cancel does not call the API', async () => {
    (api.adminListTenants as ReturnType<typeof vi.fn>).mockResolvedValue(TENANTS);
    (api.listTenantFlags as ReturnType<typeof vi.fn>).mockResolvedValue(FLAGS_WITH_LIVE_ACTION);
    const user = userEvent.setup();

    withProviders(<AdminSettings />);

    await waitFor(() =>
      expect(screen.getByTestId('flag-toggle-frtai.resubmit_live')).toBeInTheDocument(),
    );
    // The toggle opens an inline confirm panel (not a window.confirm) — the API
    // is only called once the user confirms in that panel.
    await user.click(screen.getByTestId('flag-toggle-frtai.resubmit_live'));
    expect(await screen.findByText(enMessages['admin.settings.confirm.liveAction'].replace('{flag}', enMessages['admin.flags.frtai_resubmit_live']))).toBeInTheDocument();

    // Cancel the inline panel → no API call.
    await user.click(screen.getByRole('button', { name: enMessages['common.cancel'] }));
    expect(api.setTenantFlag).not.toHaveBeenCalled();
  });

  it('confirming a live-action toggle calls setTenantFlag', async () => {
    (api.adminListTenants as ReturnType<typeof vi.fn>).mockResolvedValue(TENANTS);
    (api.listTenantFlags as ReturnType<typeof vi.fn>).mockResolvedValue(FLAGS_WITH_LIVE_ACTION);
    (api.setTenantFlag as ReturnType<typeof vi.fn>).mockResolvedValue({
      ...FLAGS_WITH_LIVE_ACTION[1], enabled: true, source: 'tenant',
    });
    const user = userEvent.setup();

    withProviders(<AdminSettings />);

    await waitFor(() =>
      expect(screen.getByTestId('flag-toggle-frtai.resubmit_live')).toBeInTheDocument(),
    );
    await user.click(screen.getByTestId('flag-toggle-frtai.resubmit_live'));
    // Confirm in the inline panel.
    await user.click(await screen.findByRole('button', { name: enMessages['common.confirm'] }));

    await waitFor(() =>
      expect(api.setTenantFlag).toHaveBeenCalledWith('frt', 'frtai.resubmit_live', true),
    );
  });

  it('DISABLING a security-sensitive (on-by-default) flag requires confirmation', async () => {
    (api.adminListTenants as ReturnType<typeof vi.fn>).mockResolvedValue(TENANTS);
    (api.listTenantFlags as ReturnType<typeof vi.fn>).mockResolvedValue(FLAGS_WITH_SECURITY_ON);
    const user = userEvent.setup();

    withProviders(<AdminSettings />);

    await waitFor(() =>
      expect(screen.getByTestId('flag-toggle-redaction.enabled')).toBeInTheDocument(),
    );
    // The flag is ON; clicking toggles it OFF — the weakening direction → confirm.
    await user.click(screen.getByTestId('flag-toggle-redaction.enabled'));
    await user.click(await screen.findByRole('button', { name: enMessages['common.cancel'] }));

    expect(api.setTenantFlag).not.toHaveBeenCalled();
  });

  it('confirming the disable of a security-sensitive flag calls setTenantFlag with false', async () => {
    (api.adminListTenants as ReturnType<typeof vi.fn>).mockResolvedValue(TENANTS);
    (api.listTenantFlags as ReturnType<typeof vi.fn>).mockResolvedValue(FLAGS_WITH_SECURITY_ON);
    (api.setTenantFlag as ReturnType<typeof vi.fn>).mockResolvedValue({
      ...FLAGS_WITH_SECURITY_ON[1], enabled: false, source: 'tenant',
    });
    const user = userEvent.setup();

    withProviders(<AdminSettings />);

    await waitFor(() =>
      expect(screen.getByTestId('flag-toggle-redaction.enabled')).toBeInTheDocument(),
    );
    await user.click(screen.getByTestId('flag-toggle-redaction.enabled'));
    await user.click(await screen.findByRole('button', { name: enMessages['common.confirm'] }));

    await waitFor(() =>
      expect(api.setTenantFlag).toHaveBeenCalledWith('frt', 'redaction.enabled', false),
    );
  });
});
