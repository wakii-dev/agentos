import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { IntlProvider } from 'react-intl';
import { AdminGuard } from '@/components/AdminGuard';

const mockUser = vi.fn();

vi.mock('@/lib/api', () => ({
  api: {
    user: () => mockUser(),
    isAuthed: () => true,
  },
}));

vi.mock('sonner', () => ({
  toast: { error: vi.fn() },
}));

function Wrapper({ children }: { children: React.ReactNode }) {
  return (
    <IntlProvider locale="vi" messages={{ 'admin.guard.denied': 'Bạn không có quyền truy cập trang quản trị.' }}>
      <MemoryRouter initialEntries={['/admin/users']}>
        <Routes>
          <Route path="/admin/users" element={children} />
          <Route path="/dashboard" element={<div>Dashboard</div>} />
        </Routes>
      </MemoryRouter>
    </IntlProvider>
  );
}

describe('AdminGuard', () => {
  it('redirects non-admin to /dashboard', () => {
    mockUser.mockReturnValue({ username: 'operator', roles: ['workflow.run'] });
    render(
      <AdminGuard><div>Admin Content</div></AdminGuard>,
      { wrapper: Wrapper },
    );
    expect(screen.getByText('Dashboard')).toBeInTheDocument();
    expect(screen.queryByText('Admin Content')).not.toBeInTheDocument();
  });

  it('renders children for admin user', () => {
    mockUser.mockReturnValue({ username: 'admin', roles: ['platform.admin'] });
    render(
      <AdminGuard><div>Admin Content</div></AdminGuard>,
      { wrapper: Wrapper },
    );
    expect(screen.getByText('Admin Content')).toBeInTheDocument();
  });

  it('redirects when user has no roles', () => {
    mockUser.mockReturnValue({ username: 'noroles' });
    render(
      <AdminGuard><div>Admin Content</div></AdminGuard>,
      { wrapper: Wrapper },
    );
    expect(screen.getByText('Dashboard')).toBeInTheDocument();
  });
});
