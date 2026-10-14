import { type ReactNode } from 'react';
import { Navigate } from 'react-router-dom';
import { useIntl } from 'react-intl';
import { toast } from 'sonner';
import { api } from '@/lib/api';

export function AdminGuard({ children }: { children: ReactNode }) {
  const intl = useIntl();
  const user = api.user();
  const isAdmin = user?.roles?.includes('platform.admin') ?? false;

  if (!isAdmin) {
    toast.error(intl.formatMessage({ id: 'admin.guard.denied' }));
    return <Navigate to="/dashboard" replace />;
  }

  return <>{children}</>;
}
