import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    adminListDepartments: vi.fn(),
    adminCreateDepartment: vi.fn(),
  },
}));

vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import { api } from '@/lib/api';
import { toast } from 'sonner';
import Departments from '@/pages-next/admin/Departments';
import type { Department } from '@/types/api';

const DEPTS: Department[] = [
  { slug: 'finance', name: 'Finance', domain: 'finance', domain_filters: [], enabled: true },
  { slug: 'tax', name: 'Tax', domain: 'finance', domain_filters: [], enabled: true },
  { slug: 'legal', name: 'Legal', domain: 'legal', domain_filters: [], enabled: false },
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

describe('Admin Departments page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mock(api.adminListDepartments).mockResolvedValue(DEPTS);
  });

  it('lists ALL departments (including disabled) from adminListDepartments', async () => {
    withProviders(<Departments />);
    await waitFor(() => expect(screen.getByText('Finance')).toBeInTheDocument());
    expect(screen.getByText('Tax')).toBeInTheDocument();
    // disabled department still listed in the admin table
    expect(screen.getByText('Legal')).toBeInTheDocument();
    // slug column rendered (legal appears in both slug + domain cells for this row)
    expect(screen.getAllByText('legal').length).toBeGreaterThan(0);
  });

  it('filters by the search box across name / slug / domain', async () => {
    const user = userEvent.setup();
    withProviders(<Departments />);
    await waitFor(() => expect(screen.getByText('Finance')).toBeInTheDocument());

    const search = screen.getByPlaceholderText(enMessages['admin.departments.v2.searchPlaceholder']);
    await user.type(search, 'legal');
    await waitFor(() => expect(screen.queryByText('Finance')).toBeNull());
    expect(screen.getByText('Legal')).toBeInTheDocument();

    // domain match: 'finance' matches Finance + Tax (both domain=finance)
    await user.clear(search);
    await user.type(search, 'finance');
    await waitFor(() => expect(screen.getByText('Finance')).toBeInTheDocument());
    expect(screen.getByText('Tax')).toBeInTheDocument();
    expect(screen.queryByText('Legal')).toBeNull();
  });

  it('create dialog: blocks submit when name/slug are empty and shows error', async () => {
    const user = userEvent.setup();
    withProviders(<Departments />);
    await waitFor(() => expect(screen.getByText('Finance')).toBeInTheDocument());

    await user.click(screen.getByRole('button', { name: enMessages['admin.departments.create'] }));
    const dialog = await screen.findByRole('dialog');

    // strip native required so handleSubmit's own guard runs
    within(dialog).getByLabelText(enMessages['admin.departments.name']).removeAttribute('required');
    within(dialog).getByLabelText(enMessages['admin.departments.slug']).removeAttribute('required');

    await user.click(within(dialog).getByRole('button', { name: enMessages['admin.departments.create'] }));

    expect(api.adminCreateDepartment).not.toHaveBeenCalled();
    expect(toast.error).toHaveBeenCalled();
  });

  it('create dialog: fills fields and calls adminCreateDepartment with the body', async () => {
    mock(api.adminCreateDepartment).mockResolvedValue({ slug: 'ops', name: 'Operations', domain: 'general' });
    const user = userEvent.setup();
    withProviders(<Departments />);
    await waitFor(() => expect(screen.getByText('Finance')).toBeInTheDocument());

    await user.click(screen.getByRole('button', { name: enMessages['admin.departments.create'] }));
    const dialog = await screen.findByRole('dialog');

    await user.type(within(dialog).getByLabelText(enMessages['admin.departments.name']), 'Operations');
    await user.type(within(dialog).getByLabelText(enMessages['admin.departments.slug']), 'ops');
    await user.type(within(dialog).getByLabelText(enMessages['admin.departments.domain']), 'general');

    await user.click(within(dialog).getByRole('button', { name: enMessages['admin.departments.create'] }));

    await waitFor(() =>
      expect(api.adminCreateDepartment).toHaveBeenCalledWith(
        expect.objectContaining({ slug: 'ops', name: 'Operations', domain: 'general' }),
      ),
    );
    expect(toast.success).toHaveBeenCalled();
  });

  it('create dialog: omits domain when left blank', async () => {
    mock(api.adminCreateDepartment).mockResolvedValue({ slug: 'hr', name: 'HR', domain: '' });
    const user = userEvent.setup();
    withProviders(<Departments />);
    await waitFor(() => expect(screen.getByText('Finance')).toBeInTheDocument());

    await user.click(screen.getByRole('button', { name: enMessages['admin.departments.create'] }));
    const dialog = await screen.findByRole('dialog');
    await user.type(within(dialog).getByLabelText(enMessages['admin.departments.name']), 'HR');
    await user.type(within(dialog).getByLabelText(enMessages['admin.departments.slug']), 'hr');
    await user.click(within(dialog).getByRole('button', { name: enMessages['admin.departments.create'] }));

    await waitFor(() => expect(api.adminCreateDepartment).toHaveBeenCalled());
    const arg = mock(api.adminCreateDepartment).mock.calls[0][0];
    expect(arg.domain).toBeUndefined();
  });

  it('error state with retry is shown when the query rejects', async () => {
    mock(api.adminListDepartments).mockRejectedValue(new Error('dept-fail'));
    withProviders(<Departments />);
    await waitFor(() => expect(screen.getByRole('button', { name: /retry|try again|thử lại/i })).toBeInTheDocument());
  });

  it('shows the empty state when no departments exist', async () => {
    mock(api.adminListDepartments).mockResolvedValue([]);
    withProviders(<Departments />);
    await waitFor(() =>
      expect(screen.getByText(enMessages['admin.departments.v2.empty'])).toBeInTheDocument(),
    );
  });
});
