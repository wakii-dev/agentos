import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { motion } from 'framer-motion';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '@/components/ui/dialog';
import { PageHeader } from '@/components/composite/PageHeader';
import { Breadcrumb } from '@/components/composite/Breadcrumb';
import { ErrorState } from '@/components/composite/ErrorState';
import { EmptyState } from '@/components/composite/EmptyState';
import { EmptyIllustration } from '@/components/foundation';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import { formatApiError, presentApiError } from '@/lib/api-errors';
import type { RbacPermission } from '@/types/api';
import { fadeInUp, stagger } from '@/lib/motion';

const ADMIN_FLOOR_ROLE = 'platform.admin';

interface EditState {
  perm: RbacPermission;
  roles: string[];
}

export default function Rbac() {
  const qc = useQueryClient();
  const intl = useIntl();
  const [edit, setEdit] = useState<EditState | null>(null);

  const { data: permissions, isLoading, error, refetch } = useQuery<RbacPermission[]>({
    queryKey: ['admin', 'rbac-permissions'],
    queryFn: () => api.adminListRbacPermissions(),
  });

  // The closed VALID_ROLES set drives the role picker — role identities are
  // code-defined (never editable here), only the permission→roles mapping is.
  const { data: roles } = useQuery<string[]>({
    queryKey: ['admin', 'roles'],
    queryFn: () => api.adminListRoles(),
  });

  const updateMutation = useMutation({
    mutationFn: ({ key, roles: r }: { key: string; roles: string[] }) =>
      api.adminSetRbacPermission(key, r),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'rbac-permissions'] });
      toast.success(intl.formatMessage({ id: 'admin.rbac.toast.updated' }));
      setEdit(null);
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'admin.rbac.toast.updateFailed')),
  });

  const toggleRole = (role: string) => {
    setEdit((s) => {
      if (!s) return s;
      const has = s.roles.includes(role);
      return { ...s, roles: has ? s.roles.filter((r) => r !== role) : [...s.roles, role] };
    });
  };

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    if (!edit) return;
    if (edit.roles.length === 0) {
      toast.error(intl.formatMessage({ id: 'admin.rbac.error.empty' }));
      return;
    }
    // Mirror the server admin-floor guard so the UI blocks the orphaning write
    // before it round-trips (server still enforces it authoritatively → 422).
    if (edit.perm.admin_floor && !edit.roles.includes(ADMIN_FLOOR_ROLE)) {
      toast.error(intl.formatMessage({ id: 'admin.rbac.error.adminFloor' }));
      return;
    }
    updateMutation.mutate({ key: edit.perm.permission_key, roles: edit.roles });
  };

  return (
    <motion.div
      className="space-y-6"
      variants={stagger()}
      initial="hidden"
      animate="visible"
      role="main"
      aria-label={intl.formatMessage({ id: 'admin.rbac.title' })}
    >
      <Breadcrumb items={[
        { label: intl.formatMessage({ id: 'common.breadcrumb.dashboard' }), to: '/dashboard' },
        { label: intl.formatMessage({ id: 'common.breadcrumb.admin' }), to: '/admin/users' },
        { label: intl.formatMessage({ id: 'shell.nav.admin.rbac' }) },
      ]} />
      <motion.div variants={fadeInUp}>
        <PageHeader
          title={intl.formatMessage({ id: 'admin.rbac.title' })}
          subtitle={intl.formatMessage({ id: 'admin.rbac.subtitle' })}
        />
      </motion.div>

      <motion.div variants={fadeInUp}>
        {isLoading && <Skeleton className="h-40 w-full" aria-label={intl.formatMessage({ id: 'common.loading' })} />}
        {error && <ErrorState message={presentApiError(error, intl).description} onRetry={refetch} />}
        {!isLoading && !error && (permissions ?? []).length === 0 && (
          <EmptyState
            icon={<EmptyIllustration variant="list" />}
            title={intl.formatMessage({ id: 'admin.rbac.empty' })}
          />
        )}
        {!isLoading && !error && (permissions ?? []).length > 0 && (
          <div className="rounded-lg border border-line-soft bg-paper overflow-x-auto" style={{ boxShadow: 'var(--depth-1)' }}>
            <table className="w-full text-sm" aria-label={intl.formatMessage({ id: 'admin.rbac.list' })}>
              <thead>
                <tr className="text-left text-[12px] uppercase tracking-wide text-muted-foreground border-b border-line-soft">
                  <th className="px-4 py-3 font-semibold">{intl.formatMessage({ id: 'admin.rbac.col.permission' })}</th>
                  <th className="px-4 py-3 font-semibold">{intl.formatMessage({ id: 'admin.rbac.col.roles' })}</th>
                  <th className="px-4 py-3 font-semibold">{intl.formatMessage({ id: 'admin.rbac.col.source' })}</th>
                  <th className="px-4 py-3 font-semibold text-right">{intl.formatMessage({ id: 'admin.rbac.col.actions' })}</th>
                </tr>
              </thead>
              <tbody>
                {(permissions ?? []).map((perm) => (
                  <tr key={perm.permission_key} className="border-b border-line-soft last:border-0" data-testid={`rbac-row-${perm.permission_key}`}>
                    <td className="px-4 py-3">
                      <div className="flex flex-col">
                        <span className="font-mono text-[13px]">{perm.permission_key}</span>
                        <span className="text-[12px] text-muted-foreground">{perm.label}</span>
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {perm.roles.map((r) => (
                          <Badge key={r} variant="secondary" className="font-mono text-[11px]">{r}</Badge>
                        ))}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <Badge
                        variant={perm.source === 'db' ? 'default' : 'outline'}
                        className="text-[11px]"
                      >
                        {intl.formatMessage({ id: `admin.rbac.source.${perm.source === 'db' ? 'db' : perm.source === 'open_all' ? 'openAll' : 'default'}` })}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-right">
                      {perm.open_to_all ? (
                        // Open-to-all permissions resolve dynamically to the current
                        // VALID_ROLES (DB row ignored) and are NOT editable here — the
                        // server rejects a matrix write (422). Narrowing one is a
                        // deliberate code change. Show a hint instead of an Edit button.
                        <span className="text-[12px] text-muted-foreground" data-testid={`rbac-openall-${perm.permission_key}`}>
                          {intl.formatMessage({ id: 'admin.rbac.openAllHint' })}
                        </span>
                      ) : (
                        <Button
                          variant="outline"
                          className="min-h-[36px]"
                          onClick={() => setEdit({ perm, roles: [...perm.roles] })}
                          data-testid={`rbac-edit-${perm.permission_key}`}
                        >
                          {intl.formatMessage({ id: 'admin.rbac.edit' })}
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </motion.div>

      {/* Edit dialog — checkboxes of VALID_ROLES */}
      <Dialog open={edit !== null} onOpenChange={(open) => { if (!open) setEdit(null); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{intl.formatMessage({ id: 'admin.rbac.editTitle' }, { key: edit?.perm.permission_key ?? '' })}</DialogTitle>
          </DialogHeader>
          {edit && (
            <form onSubmit={handleSave} className="space-y-4" aria-label={intl.formatMessage({ id: 'admin.rbac.editTitle' }, { key: edit.perm.permission_key })}>
              <p className="text-[13px] text-muted-foreground">{edit.perm.label}</p>
              <div className="text-[12px] text-muted-foreground">
                {intl.formatMessage({ id: 'admin.rbac.defaultRoles' })}:{' '}
                <span className="font-mono">{edit.perm.default_roles.join(', ')}</span>
              </div>
              {edit.perm.admin_floor && (
                <p className="text-[12px] text-status-warn" data-testid="rbac-admin-floor-note">
                  {intl.formatMessage({ id: 'admin.rbac.adminFloorNote' })}
                </p>
              )}
              <div className="grid gap-2 max-h-[320px] overflow-y-auto">
                {(roles ?? []).map((role) => {
                  const checked = edit.roles.includes(role);
                  const lockedFloor = edit.perm.admin_floor && role === ADMIN_FLOOR_ROLE;
                  return (
                    <label key={role} className="flex items-center gap-2.5 cursor-pointer" data-testid={`rbac-role-${role}`}>
                      <Checkbox
                        checked={checked}
                        disabled={lockedFloor}
                        onCheckedChange={() => { if (!lockedFloor) toggleRole(role); }}
                        aria-label={role}
                        data-testid={`rbac-role-cb-${role}`}
                      />
                      <span className="font-mono text-[13px]">{role}</span>
                      {lockedFloor && (
                        <span className="text-[11px] text-muted-foreground">{intl.formatMessage({ id: 'admin.rbac.floorLocked' })}</span>
                      )}
                    </label>
                  );
                })}
              </div>
              <DialogFooter>
                <Button variant="outline" type="button" onClick={() => setEdit(null)} className="min-h-[44px]">
                  {intl.formatMessage({ id: 'common.cancel' })}
                </Button>
                <Button type="submit" disabled={updateMutation.isPending} className="min-h-[44px]" data-testid="rbac-save">
                  {updateMutation.isPending
                    ? intl.formatMessage({ id: 'common.saving' })
                    : intl.formatMessage({ id: 'admin.rbac.save' })}
                </Button>
              </DialogFooter>
            </form>
          )}
        </DialogContent>
      </Dialog>
    </motion.div>
  );
}
