import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { motion } from 'framer-motion';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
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
import type { TenantMeta } from '@/types/api';
import { fadeInUp, stagger } from '@/lib/motion';

interface CreateForm {
  slug: string;
  display_name: string;
  sub_label: string;
  logo: string;
  brand_color: string;
}

const EMPTY_CREATE: CreateForm = { slug: '', display_name: '', sub_label: '', logo: '', brand_color: '' };

interface EditForm {
  slug: string;
  display_name: string;
  sub_label: string;
  logo: string;
  brand_color: string;
}

export default function TenantsV2() {
  const qc = useQueryClient();
  const intl = useIntl();
  const [createOpen, setCreateOpen] = useState(false);
  const [create, setCreate] = useState<CreateForm>(EMPTY_CREATE);
  const [edit, setEdit] = useState<EditForm | null>(null);

  const { data: tenants, isLoading, error, refetch } = useQuery<TenantMeta[]>({
    queryKey: ['admin', 'tenants'],
    queryFn: () => api.adminListTenants(),
  });

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['admin', 'tenants'] });
    // The switcher reads GET /tenants — refresh it too so an enable/disable or a
    // new tenant shows up without a reload.
    qc.invalidateQueries({ queryKey: ['tenants'] });
  };

  const createMutation = useMutation({
    mutationFn: () =>
      api.adminCreateTenant({
        slug: create.slug.trim(),
        display_name: create.display_name.trim(),
        sub_label: create.sub_label.trim() || undefined,
        logo: create.logo.trim() || undefined,
        brand_color: create.brand_color.trim() || undefined,
      }),
    onSuccess: () => {
      invalidate();
      toast.success(intl.formatMessage({ id: 'admin.tenants.toast.created' }));
      setCreate(EMPTY_CREATE);
      setCreateOpen(false);
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'admin.tenants.toast.createFailed')),
  });

  const updateMutation = useMutation({
    mutationFn: ({ slug, body }: { slug: string; body: Parameters<typeof api.adminUpdateTenant>[1] }) =>
      api.adminUpdateTenant(slug, body),
    onSuccess: () => {
      invalidate();
      toast.success(intl.formatMessage({ id: 'admin.tenants.toast.updated' }));
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'admin.tenants.toast.updateFailed')),
  });

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!create.slug.trim() || !create.display_name.trim()) {
      toast.error(intl.formatMessage({ id: 'admin.tenants.fillRequired' }));
      return;
    }
    createMutation.mutate();
  };

  const toggleStatus = (t: TenantMeta) => {
    updateMutation.mutate({
      slug: t.slug,
      body: { status: t.status === 'active' ? 'inactive' : 'active' },
    });
  };

  const handleEditSave = (e: React.FormEvent) => {
    e.preventDefault();
    if (!edit) return;
    updateMutation.mutate(
      {
        slug: edit.slug,
        body: {
          display_name: edit.display_name.trim(),
          sub_label: edit.sub_label.trim(),
          logo: edit.logo.trim(),
          brand_color: edit.brand_color.trim(),
        },
      },
      { onSuccess: () => setEdit(null) },
    );
  };

  return (
    <motion.div
      className="space-y-6"
      variants={stagger()}
      initial="hidden"
      animate="visible"
      role="main"
      aria-label={intl.formatMessage({ id: 'admin.tenants.title' })}
    >
      <Breadcrumb items={[
        { label: intl.formatMessage({ id: 'common.breadcrumb.dashboard' }), to: '/dashboard' },
        { label: intl.formatMessage({ id: 'common.breadcrumb.admin' }), to: '/admin/users' },
        { label: intl.formatMessage({ id: 'shell.nav.admin.tenants' }) },
      ]} />
      <motion.div variants={fadeInUp} className="flex items-center justify-between gap-4 flex-wrap">
        <PageHeader title={intl.formatMessage({ id: 'admin.tenants.title' })} subtitle={intl.formatMessage({ id: 'admin.tenants.subtitle' })} />
        <Button className="min-h-[44px]" onClick={() => setCreateOpen(true)} data-testid="tenant-create-open">
          {intl.formatMessage({ id: 'admin.tenants.create' })}
        </Button>
      </motion.div>

      <motion.div variants={fadeInUp}>
        {isLoading && <Skeleton className="h-40 w-full" aria-label={intl.formatMessage({ id: 'common.loading' })} />}
        {error && <ErrorState message={presentApiError(error, intl).description} onRetry={refetch} />}
        {!isLoading && !error && (tenants ?? []).length === 0 && (
          <EmptyState
            icon={<EmptyIllustration variant="list" />}
            title={intl.formatMessage({ id: 'admin.tenants.empty' })}
          />
        )}
        {!isLoading && !error && (tenants ?? []).length > 0 && (
          <div className="rounded-lg border border-line-soft bg-paper overflow-x-auto" style={{ boxShadow: 'var(--depth-1)' }}>
            <table className="w-full text-sm" aria-label={intl.formatMessage({ id: 'admin.tenants.list' })}>
              <thead>
                <tr className="text-left text-[12px] uppercase tracking-wide text-muted-foreground border-b border-line-soft">
                  <th className="px-4 py-3 font-semibold">{intl.formatMessage({ id: 'admin.tenants.col.tenant' })}</th>
                  <th className="px-4 py-3 font-semibold">{intl.formatMessage({ id: 'admin.tenants.col.slug' })}</th>
                  <th className="px-4 py-3 font-semibold">{intl.formatMessage({ id: 'admin.tenants.col.subLabel' })}</th>
                  <th className="px-4 py-3 font-semibold">{intl.formatMessage({ id: 'admin.tenants.col.status' })}</th>
                  <th className="px-4 py-3 font-semibold text-right">{intl.formatMessage({ id: 'admin.tenants.col.actions' })}</th>
                </tr>
              </thead>
              <tbody>
                {(tenants ?? []).map((t) => (
                  <tr key={t.slug} className="border-b border-line-soft last:border-0" data-testid={`tenant-row-${t.slug}`}>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2.5">
                        <span
                          className="w-7 h-7 rounded-full grid place-items-center text-[11px] font-bold text-white shrink-0"
                          style={{ background: t.brand_color || 'var(--brand)' }}
                          aria-hidden
                        >
                          {t.logo || t.slug.slice(0, 2).toUpperCase()}
                        </span>
                        <span className="font-medium">{t.display_name}</span>
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-[13px] text-muted-foreground">{t.slug}</td>
                    <td className="px-4 py-3 text-muted-foreground">{t.sub_label || '—'}</td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <Switch
                          checked={t.status === 'active'}
                          onCheckedChange={() => toggleStatus(t)}
                          disabled={updateMutation.isPending}
                          aria-label={intl.formatMessage({ id: 'admin.tenants.toggleStatus' }, { name: t.display_name })}
                          data-testid={`tenant-toggle-${t.slug}`}
                        />
                        <span className="text-[12px] text-muted-foreground">
                          {intl.formatMessage({ id: t.status === 'active' ? 'admin.tenants.status.active' : 'admin.tenants.status.inactive' })}
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <Button
                        variant="outline"
                        className="min-h-[36px]"
                        onClick={() => setEdit({
                          slug: t.slug,
                          display_name: t.display_name,
                          sub_label: t.sub_label,
                          logo: t.logo,
                          brand_color: t.brand_color,
                        })}
                        data-testid={`tenant-edit-${t.slug}`}
                      >
                        {intl.formatMessage({ id: 'admin.tenants.edit' })}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </motion.div>

      {/* Create dialog */}
      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{intl.formatMessage({ id: 'admin.tenants.createNew' })}</DialogTitle>
          </DialogHeader>
          <form onSubmit={handleCreate} className="space-y-4" aria-label={intl.formatMessage({ id: 'admin.tenants.createNew' })}>
            <div className="grid gap-2">
              <Label htmlFor="tenant-slug">{intl.formatMessage({ id: 'admin.tenants.field.slug' })}</Label>
              <Input
                id="tenant-slug"
                value={create.slug}
                onChange={(e) => setCreate((f) => ({ ...f, slug: e.target.value }))}
                placeholder="long_chau"
                className="min-h-[44px] font-mono"
                data-testid="tenant-slug-input"
                required
              />
              <p className="text-[12px] text-muted-foreground">{intl.formatMessage({ id: 'admin.tenants.field.slugHint' })}</p>
            </div>
            <div className="grid gap-2">
              <Label htmlFor="tenant-name">{intl.formatMessage({ id: 'admin.tenants.field.displayName' })}</Label>
              <Input
                id="tenant-name"
                value={create.display_name}
                onChange={(e) => setCreate((f) => ({ ...f, display_name: e.target.value }))}
                className="min-h-[44px]"
                data-testid="tenant-name-input"
                required
              />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="tenant-sub">{intl.formatMessage({ id: 'admin.tenants.field.subLabel' })}</Label>
              <Input
                id="tenant-sub"
                value={create.sub_label}
                onChange={(e) => setCreate((f) => ({ ...f, sub_label: e.target.value }))}
                placeholder="FRT · Long Châu"
                className="min-h-[44px]"
              />
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="grid gap-2">
                <Label htmlFor="tenant-logo">{intl.formatMessage({ id: 'admin.tenants.field.logo' })}</Label>
                <Input
                  id="tenant-logo"
                  value={create.logo}
                  onChange={(e) => setCreate((f) => ({ ...f, logo: e.target.value }))}
                  placeholder="LC"
                  maxLength={3}
                  className="min-h-[44px]"
                />
              </div>
              <div className="grid gap-2">
                <Label htmlFor="tenant-brand">{intl.formatMessage({ id: 'admin.tenants.field.brandColor' })}</Label>
                <Input
                  id="tenant-brand"
                  value={create.brand_color}
                  onChange={(e) => setCreate((f) => ({ ...f, brand_color: e.target.value }))}
                  placeholder="#3b82f6"
                  className="min-h-[44px] font-mono"
                />
              </div>
            </div>
            <DialogFooter>
              <Button variant="outline" type="button" onClick={() => setCreateOpen(false)} className="min-h-[44px]">
                {intl.formatMessage({ id: 'common.cancel' })}
              </Button>
              <Button type="submit" disabled={createMutation.isPending} className="min-h-[44px]" data-testid="tenant-create-submit">
                {createMutation.isPending
                  ? intl.formatMessage({ id: 'common.creating' })
                  : intl.formatMessage({ id: 'admin.tenants.create' })}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Edit dialog */}
      <Dialog open={edit !== null} onOpenChange={(open) => { if (!open) setEdit(null); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{intl.formatMessage({ id: 'admin.tenants.editTitle' }, { slug: edit?.slug ?? '' })}</DialogTitle>
          </DialogHeader>
          {edit && (
            <form onSubmit={handleEditSave} className="space-y-4" aria-label={intl.formatMessage({ id: 'admin.tenants.editTitle' }, { slug: edit.slug })}>
              <div className="grid gap-2">
                <Label htmlFor="tenant-edit-name">{intl.formatMessage({ id: 'admin.tenants.field.displayName' })}</Label>
                <Input
                  id="tenant-edit-name"
                  value={edit.display_name}
                  onChange={(e) => setEdit((f) => (f ? { ...f, display_name: e.target.value } : f))}
                  className="min-h-[44px]"
                  data-testid="tenant-edit-name-input"
                  required
                />
              </div>
              <div className="grid gap-2">
                <Label htmlFor="tenant-edit-sub">{intl.formatMessage({ id: 'admin.tenants.field.subLabel' })}</Label>
                <Input
                  id="tenant-edit-sub"
                  value={edit.sub_label}
                  onChange={(e) => setEdit((f) => (f ? { ...f, sub_label: e.target.value } : f))}
                  className="min-h-[44px]"
                />
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div className="grid gap-2">
                  <Label htmlFor="tenant-edit-logo">{intl.formatMessage({ id: 'admin.tenants.field.logo' })}</Label>
                  <Input
                    id="tenant-edit-logo"
                    value={edit.logo}
                    onChange={(e) => setEdit((f) => (f ? { ...f, logo: e.target.value } : f))}
                    maxLength={3}
                    className="min-h-[44px]"
                  />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="tenant-edit-brand">{intl.formatMessage({ id: 'admin.tenants.field.brandColor' })}</Label>
                  <Input
                    id="tenant-edit-brand"
                    value={edit.brand_color}
                    onChange={(e) => setEdit((f) => (f ? { ...f, brand_color: e.target.value } : f))}
                    className="min-h-[44px] font-mono"
                  />
                </div>
              </div>
              <DialogFooter>
                <Button variant="outline" type="button" onClick={() => setEdit(null)} className="min-h-[44px]">
                  {intl.formatMessage({ id: 'common.cancel' })}
                </Button>
                <Button type="submit" disabled={updateMutation.isPending} className="min-h-[44px]" data-testid="tenant-edit-submit">
                  {updateMutation.isPending
                    ? intl.formatMessage({ id: 'common.saving' })
                    : intl.formatMessage({ id: 'admin.tenants.save' })}
                </Button>
              </DialogFooter>
            </form>
          )}
        </DialogContent>
      </Dialog>
    </motion.div>
  );
}
