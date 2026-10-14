// CommandPalette — deeper coverage of the ⌘K/Ctrl+K command launcher (complements the small
// existing CommandPalette.test.tsx). Exercises: the open/close keyboard chord + the custom
// `agentops:open-palette` event listener, the RBAC filter (admin commands hidden unless the user
// has platform.admin), the null-user path, the group de-dup, and that selecting a command both
// navigates AND closes. The api module + useNavigate are mocked so behaviour is deterministic.
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';

const navigateMock = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return { ...actual, useNavigate: () => navigateMock };
});

vi.mock('@/lib/api', () => ({
  api: { user: vi.fn() },
}));

import { api } from '@/lib/api';
import { CommandPalette } from '@/components/composite/CommandPalette';

function renderPalette() {
  return render(
    <MemoryRouter>
      <CommandPalette />
    </MemoryRouter>,
  );
}

describe('CommandPalette (RBAC + navigation)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    (api.user as ReturnType<typeof vi.fn>).mockReturnValue({ roles: [] });
  });

  it('is closed initially (no dialog rendered)', () => {
    renderPalette();
    expect(screen.queryByPlaceholderText('Tìm kiếm lệnh...')).not.toBeInTheDocument();
  });

  it('opens on Ctrl+K and toggles closed again', async () => {
    const user = userEvent.setup();
    renderPalette();

    await user.keyboard('{Control>}k{/Control}');
    expect(await screen.findByPlaceholderText('Tìm kiếm lệnh...')).toBeInTheDocument();

    // Pressing the chord again toggles it shut.
    await user.keyboard('{Control>}k{/Control}');
    await waitFor(() => expect(screen.queryByPlaceholderText('Tìm kiếm lệnh...')).not.toBeInTheDocument());
  });

  it('opens via the custom agentops:open-palette event', async () => {
    renderPalette();
    act(() => { window.dispatchEvent(new Event('agentops:open-palette')); });
    expect(await screen.findByPlaceholderText('Tìm kiếm lệnh...')).toBeInTheDocument();
  });

  it('hides the admin group for a non-admin user (RBAC filter)', async () => {
    (api.user as ReturnType<typeof vi.fn>).mockReturnValue({ roles: ['member'] });
    const user = userEvent.setup();
    renderPalette();
    await user.keyboard('{Control>}k{/Control}');

    // Navigation commands always render…
    expect(await screen.findByText('Tổng quan')).toBeInTheDocument();
    expect(screen.getByText('Điều hướng')).toBeInTheDocument();
    // …but every admin-only entry (and its group heading) is filtered out.
    expect(screen.queryByText('Quản lý người dùng')).not.toBeInTheDocument();
    expect(screen.queryByText('Quản trị')).not.toBeInTheDocument();
  });

  it('shows the admin group for a platform.admin user', async () => {
    (api.user as ReturnType<typeof vi.fn>).mockReturnValue({ roles: ['platform.admin'] });
    const user = userEvent.setup();
    renderPalette();
    await user.keyboard('{Control>}k{/Control}');

    expect(await screen.findByText('Quản lý người dùng')).toBeInTheDocument();
    expect(screen.getByText('Chính sách phê duyệt')).toBeInTheDocument();
    expect(screen.getByText('Phòng ban')).toBeInTheDocument();
    expect(screen.getByText('Quản trị')).toBeInTheDocument();
  });

  it('tolerates a null user (no roles → only navigation commands)', async () => {
    (api.user as ReturnType<typeof vi.fn>).mockReturnValue(null);
    const user = userEvent.setup();
    renderPalette();
    await user.keyboard('{Control>}k{/Control}');

    expect(await screen.findByText('Lịch sử')).toBeInTheDocument();
    expect(screen.queryByText('Quản trị')).not.toBeInTheDocument();
  });

  it('selecting a command navigates and closes the palette', async () => {
    const user = userEvent.setup();
    renderPalette();
    await user.keyboard('{Control>}k{/Control}');

    const item = await screen.findByText('Quy trình');
    await user.click(item);

    expect(navigateMock).toHaveBeenCalledWith('/workflows');
    // The action also closes the dialog.
    await waitFor(() => expect(screen.queryByPlaceholderText('Tìm kiếm lệnh...')).not.toBeInTheDocument());
  });

  it('typing in the search box filters to the matching command + shows empty state for no match', async () => {
    const user = userEvent.setup();
    renderPalette();
    await user.keyboard('{Control>}k{/Control}');

    const input = await screen.findByPlaceholderText('Tìm kiếm lệnh...');
    await user.type(input, 'Phê duyệt');
    // The matching nav command stays visible…
    expect(await screen.findByText('Phê duyệt')).toBeInTheDocument();
    // …an unrelated one is filtered out by cmdk's fuzzy matcher.
    await waitFor(() => expect(screen.queryByText('Tổng quan')).not.toBeInTheDocument());

    await user.clear(input);
    await user.type(input, 'zzz-no-such-command');
    expect(await screen.findByText('Không tìm thấy kết quả.')).toBeInTheDocument();
  });
});
