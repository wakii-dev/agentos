import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    adminListUsers: vi.fn(),
    adminListRoles: vi.fn(),
    adminSetUserRoles: vi.fn(),
    adminSetUserEnabled: vi.fn(),
    adminCreateUser: vi.fn(),
  },
}));

vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import { api } from '@/lib/api';
import { toast } from 'sonner';
import Users from '@/pages-next/admin/Users';
import type { User } from '@/types/api';

const ROLES = ['platform.admin', 'finance.operator', 'finance.approver'];

const USERS: User[] = [
  {
    id: 'u1',
    username: 'alice',
    email: 'alice@example.com',
    name: 'Alice A',
    chain: 'fptshop',
    department: 'Finance',
    roles: ['finance.operator'],
    enabled: true,
  },
  {
    id: 'u2',
    username: 'bob',
    email: 'bob@example.com',
    name: 'Bob B',
    chain: 'long_chau',
    department: 'Tax',
    roles: [],
    enabled: false,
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

const mock = (fn: unknown) => fn as ReturnType<typeof vi.fn>;

describe('Admin Users page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mock(api.adminListUsers).mockResolvedValue(USERS);
    mock(api.adminListRoles).mockResolvedValue(ROLES);
  });

  it('renders the user rows with name + email + chain', async () => {
    withProviders(<Users />);
    await waitFor(() => expect(screen.getByText('Alice A')).toBeInTheDocument());
    expect(screen.getByText('alice@example.com')).toBeInTheDocument();
    expect(screen.getByText('Bob B')).toBeInTheDocument();
    // chain rendered
    expect(screen.getByText('fptshop')).toBeInTheDocument();
    expect(screen.getByText('long_chau')).toBeInTheDocument();
    // department rendered
    expect(screen.getByText('Finance')).toBeInTheDocument();
  });

  it('filters the table by the search box (name / email / department)', async () => {
    const user = userEvent.setup();
    withProviders(<Users />);
    await waitFor(() => expect(screen.getByText('Alice A')).toBeInTheDocument());

    const search = screen.getByLabelText(enMessages['admin.users.v2.searchPlaceholder']);
    await user.type(search, 'bob');

    await waitFor(() => expect(screen.queryByText('Alice A')).toBeNull());
    expect(screen.getByText('Bob B')).toBeInTheDocument();

    // search by department
    await user.clear(search);
    await user.type(search, 'finance');
    await waitFor(() => expect(screen.getByText('Alice A')).toBeInTheDocument());
    expect(screen.queryByText('Bob B')).toBeNull();
  });

  it('toggling a user role checkbox calls adminSetUserRoles with the new full set', async () => {
    mock(api.adminSetUserRoles).mockResolvedValue({});
    const user = userEvent.setup();
    withProviders(<Users />);
    await waitFor(() => expect(screen.getByText('Alice A')).toBeInTheDocument());

    // open Alice's role popover (button shows her current role badge)
    const editBtn = screen.getByRole('button', { name: /Edit role for Alice A/i });
    await user.click(editBtn);

    // add platform.admin (not currently held)
    const adminCb = await screen.findByLabelText('platform.admin');
    await user.click(adminCb);

    await waitFor(() =>
      expect(api.adminSetUserRoles).toHaveBeenCalledWith(
        'u1',
        expect.arrayContaining(['finance.operator', 'platform.admin']),
      ),
    );
    expect(toast.success).toHaveBeenCalled();
  });

  it('un-checking an existing role removes it from the set', async () => {
    mock(api.adminSetUserRoles).mockResolvedValue({});
    const user = userEvent.setup();
    withProviders(<Users />);
    await waitFor(() => expect(screen.getByText('Alice A')).toBeInTheDocument());

    await user.click(screen.getByRole('button', { name: /Edit role for Alice A/i }));
    const operatorCb = await screen.findByLabelText('finance.operator');
    await user.click(operatorCb);

    await waitFor(() =>
      expect(api.adminSetUserRoles).toHaveBeenCalledWith('u1', []),
    );
  });

  it('toggling the enabled switch calls adminSetUserEnabled with the flipped value', async () => {
    mock(api.adminSetUserEnabled).mockResolvedValue({});
    const user = userEvent.setup();
    withProviders(<Users />);
    await waitFor(() => expect(screen.getByText('Alice A')).toBeInTheDocument());

    // Alice is enabled → toggling disables her
    const aliceSwitch = screen.getByRole('switch', { name: /Alice A/i });
    await user.click(aliceSwitch);
    await waitFor(() =>
      expect(api.adminSetUserEnabled).toHaveBeenCalledWith('u1', false),
    );

    // Bob is disabled → toggling enables him
    const bobSwitch = screen.getByRole('switch', { name: /Bob B/i });
    await user.click(bobSwitch);
    await waitFor(() =>
      expect(api.adminSetUserEnabled).toHaveBeenCalledWith('u2', true),
    );
  });

  it('create form: blocks submit when required fields are empty (no API call)', async () => {
    const user = userEvent.setup();
    withProviders(<Users />);
    await waitFor(() => expect(screen.getByTestId('user-create-open')).toBeInTheDocument());

    await user.click(screen.getByTestId('user-create-open'));
    // submit without filling username/email — handleCreate guards client-side.
    // The native `required` is bypassed by directly invoking submit via the button
    // inside a form; assert the guard toast + no API call.
    const dialog = await screen.findByRole('dialog');
    const submit = within(dialog).getByTestId('user-create-submit');
    // remove required attrs so the click reaches handleCreate (exercises the guard)
    within(dialog).getByTestId('user-username-input').removeAttribute('required');
    within(dialog).getByTestId('user-email-input').removeAttribute('required');
    await user.click(submit);

    expect(api.adminCreateUser).not.toHaveBeenCalled();
    expect(toast.error).toHaveBeenCalled();
  });

  it('create form: fills fields, toggles a role, and submits adminCreateUser with trimmed body', async () => {
    mock(api.adminCreateUser).mockResolvedValue({ id: 'u3', username: 'carol' });
    const user = userEvent.setup();
    withProviders(<Users />);
    await waitFor(() => expect(screen.getByTestId('user-create-open')).toBeInTheDocument());

    await user.click(screen.getByTestId('user-create-open'));
    const dialog = await screen.findByRole('dialog');

    await user.type(within(dialog).getByTestId('user-username-input'), '  carol  ');
    await user.type(within(dialog).getByTestId('user-email-input'), '  carol@example.com  ');
    await user.type(within(dialog).getByLabelText(enMessages['admin.users.field.name']), 'Carol C');

    // toggle a create-role checkbox
    await user.click(within(dialog).getByLabelText('finance.approver'));

    await user.click(within(dialog).getByTestId('user-create-submit'));

    await waitFor(() =>
      expect(api.adminCreateUser).toHaveBeenCalledWith(
        expect.objectContaining({
          username: 'carol',
          email: 'carol@example.com',
          name: 'Carol C',
          chain: 'fptshop',
          roles: ['finance.approver'],
        }),
      ),
    );
    expect(toast.success).toHaveBeenCalled();
  });

  it('shows an error state with retry when the users query rejects', async () => {
    mock(api.adminListUsers).mockRejectedValue(new Error('boom'));
    withProviders(<Users />);
    await waitFor(() => expect(screen.getByRole('button', { name: /retry|try again|thử lại/i })).toBeInTheDocument());
  });

  it('falls back to the legacy role catalog when adminListRoles returns empty', async () => {
    mock(api.adminListRoles).mockResolvedValue([]);
    const user = userEvent.setup();
    withProviders(<Users />);
    await waitFor(() => expect(screen.getByText('Alice A')).toBeInTheDocument());

    await user.click(screen.getByRole('button', { name: /Edit role for Alice A/i }));
    // FALLBACK_ROLES = Admin/Approver/Operator/Viewer
    expect(await screen.findByLabelText('Admin')).toBeInTheDocument();
    expect(screen.getByLabelText('Viewer')).toBeInTheDocument();
  });
});
