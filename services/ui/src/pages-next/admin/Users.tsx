import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { motion } from 'framer-motion';
import { Search, UserPlus, ChevronDown } from 'lucide-react';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { Checkbox } from '@/components/ui/checkbox';
import { Switch } from '@/components/ui/switch';
import { Badge } from '@/components/ui/badge';
import { Label } from '@/components/ui/label';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { DataTable, StatusBadge, Toolbar, EmptyIllustration } from '@/components/foundation';
import type { Column } from '@/components/foundation/DataTable';
import { PageHeader } from '@/components/composite/PageHeader';
import { Breadcrumb } from '@/components/composite/Breadcrumb';
import { ErrorState } from '@/components/composite/ErrorState';
import { EmptyState } from '@/components/composite/EmptyState';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import { formatApiError, presentApiError } from '@/lib/api-errors';
import type { User } from '@/types/api';
import { fadeInUp, stagger } from '@/lib/motion';

// P5 FE re-wire: the role picker is sourced from GET /admin/roles
// (api.adminListRoles → the code-defined VALID_ROLES catalog). FALLBACK_ROLES is
// the legacy display set kept only as a graceful fallback when the endpoint is
// empty/unreachable, so the picker never renders blank. The `role.${rk}` i18n
// lookup carries a defaultMessage, so canonical role IDs not in the legacy
// vocabulary render their raw string instead of a missing-key error.
const FALLBACK_ROLES = ['Admin', 'Approver', 'Operator', 'Viewer'] as const;

// Tenants selectable when minting a user. The chain is a Keycloak attribute, not a
// security boundary — the server still binds tenant from the JWT identity.
const CHAINS = ['fptshop', 'long_chau'] as const;

interface CreateForm {
  username: string;
  email: string;
  name: string;
  chain: string;
  roles: string[];
  temporary_password: string;
}

const EMPTY_CREATE: CreateForm = {
  username: '',
  email: '',
  name: '',
  chain: CHAINS[0],
  roles: [],
  temporary_password: '',
};

export default function UsersV2() {
  const qc = useQueryClient();
  const intl = useIntl();
  const [search, setSearch] = useState('');
  const [createOpen, setCreateOpen] = useState(false);
  const [create, setCreate] = useState<CreateForm>(EMPTY_CREATE);

  const { data: users, isLoading, error, refetch } = useQuery<User[]>({
    queryKey: ['admin', 'users'],
    queryFn: () => api.adminListUsers(),
  });

  // Canonical role catalog (GET /admin/roles). Cached 5 min — role identities are
  // code-defined and change only on redeploy. Falls back to the legacy display set
  // if the endpoint is unavailable or returns nothing.
  const rolesQ = useQuery<string[]>({
    queryKey: ['admin', 'roles'],
    queryFn: () => api.adminListRoles(),
    staleTime: 5 * 60_000,
  });
  const roleKeys: readonly string[] =
    rolesQ.data && rolesQ.data.length > 0 ? rolesQ.data : FALLBACK_ROLES;

  const invalidate = () => qc.invalidateQueries({ queryKey: ['admin', 'users'] });

  // Multi-role: the mutation sends the FULL desired app-role set; the server
  // reconciles add/remove against the user's current realm roles.
  const setRoles = useMutation({
    mutationFn: ({ userId, roles }: { userId: string; roles: string[] }) =>
      api.adminSetUserRoles(userId, roles),
    onSuccess: () => {
      invalidate();
      toast.success(intl.formatMessage({ id: 'admin.users.toast.updated' }));
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'admin.users.toast.failed')),
  });

  const setEnabled = useMutation({
    mutationFn: ({ userId, enabled }: { userId: string; enabled: boolean }) =>
      api.adminSetUserEnabled(userId, enabled),
    onSuccess: (_d, vars) => {
      invalidate();
      toast.success(
        intl.formatMessage({
          id: vars.enabled ? 'admin.users.toast.enabled' : 'admin.users.toast.disabled',
        }),
      );
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'admin.users.toast.statusFailed')),
  });

  const createUser = useMutation({
    mutationFn: (form: CreateForm) =>
      api.adminCreateUser({
        username: form.username.trim(),
        email: form.email.trim(),
        name: form.name.trim() || undefined,
        chain: form.chain,
        roles: form.roles,
        temporary_password: form.temporary_password.trim() || undefined,
      }),
    onSuccess: () => {
      invalidate();
      toast.success(intl.formatMessage({ id: 'admin.users.toast.created' }));
      setCreate(EMPTY_CREATE);
      setCreateOpen(false);
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'admin.users.toast.createFailed')),
  });

  const toggleRole = (user: User, role: string, checked: boolean) => {
    const current = user.roles ?? [];
    const next = checked ? [...current, role] : current.filter((r) => r !== role);
    setRoles.mutate({ userId: user.id, roles: next });
  };

  const toggleCreateRole = (role: string, checked: boolean) => {
    setCreate((f) => ({
      ...f,
      roles: checked ? [...f.roles, role] : f.roles.filter((r) => r !== role),
    }));
  };

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!create.username.trim() || !create.email.trim() || !create.chain) {
      toast.error(intl.formatMessage({ id: 'admin.users.fillRequired' }));
      return;
    }
    createUser.mutate(create);
  };

  const roleLabel = (rk: string) =>
    intl.formatMessage({ id: `admin.users.role.${rk}`, defaultMessage: rk });

  const filtered = (users ?? []).filter((u) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return (
      (u.name ?? u.username ?? '').toLowerCase().includes(q) ||
      (u.username ?? '').toLowerCase().includes(q) ||
      (u.email ?? '').toLowerCase().includes(q) ||
      (u.department ?? '').toLowerCase().includes(q)
    );
  });

  const columns: Column<User>[] = [
    {
      key: 'name',
      label: intl.formatMessage({ id: 'admin.users.colUser' }),
      sortable: true,
      render: (r) => (
        <div className="flex flex-col">
          <span className="font-medium">{r.name || r.username}</span>
          {r.email && <span className="text-[12px] text-muted-foreground">{r.email}</span>}
        </div>
      ),
    },
    {
      key: 'department',
      label: intl.formatMessage({ id: 'admin.users.colDepartment' }),
      sortable: true,
      render: (r) => r.department || '—',
    },
    {
      key: 'chain',
      label: intl.formatMessage({ id: 'admin.users.colChain' }),
      sortable: true,
      render: (r) => (r.chain ? <span className="font-mono text-[13px]">{r.chain}</span> : '—'),
    },
    {
      key: 'role',
      label: intl.formatMessage({ id: 'admin.users.colRole' }),
      render: (r) => {
        const current = r.roles ?? [];
        return (
          <Popover>
            <PopoverTrigger asChild>
              <Button
                variant="outline"
                size="sm"
                className="min-h-[44px] gap-1.5 justify-start"
                aria-label={intl.formatMessage({ id: 'admin.users.editAria' }, { name: r.name || r.username })}
                disabled={setRoles.isPending}
              >
                {current.length === 0 ? (
                  <span className="text-muted-foreground">{intl.formatMessage({ id: 'admin.users.noRoles' })}</span>
                ) : (
                  <span className="flex flex-wrap gap-1">
                    {current.map((rk) => (
                      <Badge key={rk} variant="secondary">{roleLabel(rk)}</Badge>
                    ))}
                  </span>
                )}
                <ChevronDown strokeWidth={1.5} className="h-4 w-4 text-muted-foreground shrink-0" aria-hidden />
              </Button>
            </PopoverTrigger>
            <PopoverContent className="w-56 p-2" align="start">
              <fieldset>
                <legend className="px-1 pb-2 text-[12px] font-medium text-muted-foreground">
                  {intl.formatMessage({ id: 'admin.users.assignRoles' })}
                </legend>
                <div className="space-y-1">
                  {roleKeys.map((rk) => {
                    const id = `role-${r.id}-${rk}`;
                    const checked = current.includes(rk);
                    return (
                      <div key={rk} className="flex items-center gap-2 rounded-md px-1 py-1.5 hover:bg-accent-soft">
                        <Checkbox
                          id={id}
                          checked={checked}
                          onCheckedChange={(v) => toggleRole(r, rk, v === true)}
                          disabled={setRoles.isPending}
                        />
                        <Label htmlFor={id} className="flex-1 cursor-pointer font-normal">
                          {roleLabel(rk)}
                        </Label>
                      </div>
                    );
                  })}
                </div>
              </fieldset>
            </PopoverContent>
          </Popover>
        );
      },
    },
    {
      key: 'status',
      label: intl.formatMessage({ id: 'admin.users.colStatus' }),
      sortable: true,
      render: (r) => {
        const enabled = r.enabled !== false;
        return (
          <div className="flex items-center gap-2">
            <Switch
              checked={enabled}
              onCheckedChange={(v) => setEnabled.mutate({ userId: r.id, enabled: v })}
              disabled={setEnabled.isPending}
              aria-label={intl.formatMessage({ id: 'admin.users.toggleStatus' }, { name: r.name || r.username })}
            />
            <StatusBadge
              status={enabled ? 'ok' : 'neutral'}
              label={intl.formatMessage({ id: enabled ? 'admin.users.status.enabled' : 'admin.users.status.disabled' })}
            />
          </div>
        );
      },
    },
  ];

  return (
    <motion.div className="space-y-6" variants={stagger()} initial="hidden" animate="visible" role="main" aria-label={intl.formatMessage({ id: 'admin.users.title' })}>
      <Breadcrumb items={[
        { label: intl.formatMessage({ id: 'common.breadcrumb.dashboard' }), to: '/dashboard' },
        { label: intl.formatMessage({ id: 'common.breadcrumb.admin' }), to: '/admin/users' },
        { label: intl.formatMessage({ id: 'shell.nav.admin.users' }) },
      ]} />
      <motion.div variants={fadeInUp} className="flex items-center justify-between gap-4 flex-wrap">
        <PageHeader title={intl.formatMessage({ id: 'admin.users.title' })} />
        <Button className="min-h-[44px] gap-1.5" onClick={() => { setCreate(EMPTY_CREATE); setCreateOpen(true); }} data-testid="user-create-open">
          <UserPlus strokeWidth={1.5} className="h-4 w-4" aria-hidden />
          {intl.formatMessage({ id: 'admin.users.newUser' })}
        </Button>
      </motion.div>
      <motion.div variants={fadeInUp}>
        <Toolbar>
          <div className="relative flex-1 max-w-[320px]">
            <Search strokeWidth={1.5} className="absolute left-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={intl.formatMessage({ id: 'admin.users.v2.searchPlaceholder' })}
              className="pl-9 min-h-[44px]"
              aria-label={intl.formatMessage({ id: 'admin.users.v2.searchPlaceholder' })}
            />
          </div>
        </Toolbar>
      </motion.div>
      <motion.div variants={fadeInUp}>
        {isLoading && <Skeleton className="h-32 w-full" aria-label={intl.formatMessage({ id: 'common.loading' })} />}
        {error && <ErrorState message={presentApiError(error, intl).description} onRetry={refetch} />}
        {!isLoading && !error && (
          <DataTable<User>
            columns={columns}
            data={filtered}
            sortable
            stickyHeader
            emptyState={
              <EmptyState
                icon={<EmptyIllustration variant="list" />}
                title={intl.formatMessage({ id: 'admin.users.v2.empty' })}
              />
            }
          />
        )}
      </motion.div>

      {/* Create user dialog */}
      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{intl.formatMessage({ id: 'admin.users.createNew' })}</DialogTitle>
          </DialogHeader>
          <form onSubmit={handleCreate} className="space-y-4" aria-label={intl.formatMessage({ id: 'admin.users.createNew' })}>
            <div className="grid gap-2">
              <Label htmlFor="user-username">{intl.formatMessage({ id: 'admin.users.field.username' })}</Label>
              <Input
                id="user-username"
                value={create.username}
                onChange={(e) => setCreate((f) => ({ ...f, username: e.target.value }))}
                className="min-h-[44px]"
                data-testid="user-username-input"
                required
              />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="user-email">{intl.formatMessage({ id: 'admin.users.field.email' })}</Label>
              <Input
                id="user-email"
                type="email"
                value={create.email}
                onChange={(e) => setCreate((f) => ({ ...f, email: e.target.value }))}
                className="min-h-[44px]"
                data-testid="user-email-input"
                required
              />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="user-name">{intl.formatMessage({ id: 'admin.users.field.name' })}</Label>
              <Input
                id="user-name"
                value={create.name}
                onChange={(e) => setCreate((f) => ({ ...f, name: e.target.value }))}
                className="min-h-[44px]"
              />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="user-chain">{intl.formatMessage({ id: 'admin.users.field.chain' })}</Label>
              <Select value={create.chain} onValueChange={(v) => setCreate((f) => ({ ...f, chain: v }))}>
                <SelectTrigger id="user-chain" className="min-h-[44px]" data-testid="user-chain-select">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {CHAINS.map((c) => (
                    <SelectItem key={c} value={c}>
                      {intl.formatMessage({ id: `admin.users.chain.${c}`, defaultMessage: c })}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid gap-2">
              <span className="text-sm font-medium">{intl.formatMessage({ id: 'admin.users.field.roles' })}</span>
              <fieldset className="rounded-md border border-line-soft p-2">
                <legend className="sr-only">{intl.formatMessage({ id: 'admin.users.field.roles' })}</legend>
                <div className="space-y-1">
                  {roleKeys.map((rk) => {
                    const id = `create-role-${rk}`;
                    return (
                      <div key={rk} className="flex items-center gap-2 px-1 py-1">
                        <Checkbox
                          id={id}
                          checked={create.roles.includes(rk)}
                          onCheckedChange={(v) => toggleCreateRole(rk, v === true)}
                        />
                        <Label htmlFor={id} className="flex-1 cursor-pointer font-normal">{roleLabel(rk)}</Label>
                      </div>
                    );
                  })}
                </div>
              </fieldset>
            </div>
            <div className="grid gap-2">
              <Label htmlFor="user-temp-pw">{intl.formatMessage({ id: 'admin.users.field.tempPassword' })}</Label>
              <Input
                id="user-temp-pw"
                type="password"
                value={create.temporary_password}
                onChange={(e) => setCreate((f) => ({ ...f, temporary_password: e.target.value }))}
                className="min-h-[44px]"
                autoComplete="new-password"
              />
              <p className="text-[12px] text-muted-foreground">{intl.formatMessage({ id: 'admin.users.field.tempPasswordHint' })}</p>
            </div>
            <DialogFooter>
              <Button variant="outline" type="button" onClick={() => setCreateOpen(false)} className="min-h-[44px]">
                {intl.formatMessage({ id: 'common.cancel' })}
              </Button>
              <Button type="submit" disabled={createUser.isPending} className="min-h-[44px]" data-testid="user-create-submit">
                {createUser.isPending
                  ? intl.formatMessage({ id: 'common.creating' })
                  : intl.formatMessage({ id: 'admin.users.newUser' })}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </motion.div>
  );
}
