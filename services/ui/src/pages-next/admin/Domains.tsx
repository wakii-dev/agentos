import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { motion } from 'framer-motion';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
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
import type { DomainMeta } from '@/types/api';
import { fadeInUp, stagger } from '@/lib/motion';
import { NistEditor } from './domains/NistEditor';
import { RedactionEditor } from './domains/RedactionEditor';
import { TenantDomainMatrix } from './domains/TenantDomainMatrix';

interface CreateForm {
  slug: string;
  name: string;
  vertical: string;
  owner_role: string;
  default_approver_role: string;
}
const EMPTY_CREATE: CreateForm = {
  slug: '', name: '', vertical: '', owner_role: '', default_approver_role: '',
};

/**
 * Admin domain management (config-sot P1 — Domain SoT). Platform admins manage
 * the DB-backed domain catalog (the FE's domain/vertical source of truth) plus
 * the compliance/PII governance attached to each domain: NIST profiles and
 * redaction policies (both audited + versioned server-side), and per-tenant
 * domain access.
 */
export default function AdminDomains() {
  const qc = useQueryClient();
  const intl = useIntl();
  const [createOpen, setCreateOpen] = useState(false);
  const [create, setCreate] = useState<CreateForm>(EMPTY_CREATE);
  const [edit, setEdit] = useState<DomainMeta | null>(null);
  const [nistFor, setNistFor] = useState<DomainMeta | null>(null);
  const [redactionFor, setRedactionFor] = useState<DomainMeta | null>(null);

  const { data: domains, isLoading, error, refetch } = useQuery<DomainMeta[]>({
    queryKey: ['admin', 'domains'],
    queryFn: () => api.adminListDomains(),
  });

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['admin', 'domains'] });
    // The marketplace/Templates read GET /domains — refresh that too.
    qc.invalidateQueries({ queryKey: ['domains'] });
  };

  const createMutation = useMutation({
    mutationFn: () =>
      api.adminCreateDomain({
        slug: create.slug.trim(),
        name: create.name.trim(),
        vertical: create.vertical.trim() || undefined,
        owner_role: create.owner_role.trim() || undefined,
        default_approver_role: create.default_approver_role.trim() || undefined,
      }),
    onSuccess: () => {
      invalidate();
      toast.success(intl.formatMessage({ id: 'admin.domains.toast.created' }));
      setCreate(EMPTY_CREATE);
      setCreateOpen(false);
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'admin.domains.toast.createFailed')),
  });

  const updateMutation = useMutation({
    mutationFn: ({ slug, body }: { slug: string; body: Parameters<typeof api.adminUpdateDomain>[1] }) =>
      api.adminUpdateDomain(slug, body),
    onSuccess: () => {
      invalidate();
      toast.success(intl.formatMessage({ id: 'admin.domains.toast.updated' }));
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'admin.domains.toast.updateFailed')),
  });

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!create.slug.trim() || !create.name.trim()) {
      toast.error(intl.formatMessage({ id: 'admin.domains.fillRequired' }));
      return;
    }
    createMutation.mutate();
  };

  const toggleStatus = (d: DomainMeta) => {
    updateMutation.mutate({
      slug: d.slug,
      body: { status: d.status === 'active' ? 'inactive' : 'active' },
    });
  };

  const handleEditSave = (e: React.FormEvent) => {
    e.preventDefault();
    if (!edit) return;
    updateMutation.mutate(
      {
        slug: edit.slug,
        body: {
          name: edit.name.trim(),
          vertical: edit.vertical.trim(),
          owner_role: edit.owner_role.trim(),
          default_approver_role: edit.default_approver_role.trim(),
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
      aria-label={intl.formatMessage({ id: 'admin.domains.title' })}
    >
      <Breadcrumb items={[
        { label: intl.formatMessage({ id: 'common.breadcrumb.dashboard' }), to: '/dashboard' },
        { label: intl.formatMessage({ id: 'common.breadcrumb.admin' }), to: '/admin/users' },
        { label: intl.formatMessage({ id: 'shell.nav.admin.domains' }) },
      ]} />
      <motion.div variants={fadeInUp} className="flex items-center justify-between gap-4 flex-wrap">
        <PageHeader title={intl.formatMessage({ id: 'admin.domains.title' })} subtitle={intl.formatMessage({ id: 'admin.domains.subtitle' })} />
        <Button className="min-h-[44px]" onClick={() => setCreateOpen(true)} data-testid="domain-create-open">
          {intl.formatMessage({ id: 'admin.domains.create' })}
        </Button>
      </motion.div>

      <motion.div variants={fadeInUp}>
        {isLoading && <Skeleton className="h-40 w-full" aria-label={intl.formatMessage({ id: 'common.loading' })} />}
        {error && <ErrorState message={presentApiError(error, intl).description} onRetry={refetch} />}
        {!isLoading && !error && (domains ?? []).length === 0 && (
          <EmptyState
            icon={<EmptyIllustration variant="list" />}
            title={intl.formatMessage({ id: 'admin.domains.empty' })}
          />
        )}
        {!isLoading && !error && (domains ?? []).length > 0 && (
          <div className="rounded-lg border border-line-soft bg-paper overflow-x-auto" style={{ boxShadow: 'var(--depth-1)' }}>
            <table className="w-full text-sm" aria-label={intl.formatMessage({ id: 'admin.domains.list' })}>
              <thead>
                <tr className="text-left text-[12px] uppercase tracking-wide text-muted-foreground border-b border-line-soft">
                  <th className="px-4 py-3 font-semibold">{intl.formatMessage({ id: 'admin.domains.col.name' })}</th>
                  <th className="px-4 py-3 font-semibold">{intl.formatMessage({ id: 'admin.domains.col.slug' })}</th>
                  <th className="px-4 py-3 font-semibold">{intl.formatMessage({ id: 'admin.domains.col.vertical' })}</th>
                  <th className="px-4 py-3 font-semibold">{intl.formatMessage({ id: 'admin.domains.col.ownerRole' })}</th>
                  <th className="px-4 py-3 font-semibold">{intl.formatMessage({ id: 'admin.domains.col.status' })}</th>
                  <th className="px-4 py-3 font-semibold text-right">{intl.formatMessage({ id: 'admin.domains.col.actions' })}</th>
                </tr>
              </thead>
              <tbody>
                {(domains ?? []).map((d) => (
                  <tr key={d.slug} className="border-b border-line-soft last:border-0" data-testid={`domain-row-${d.slug}`}>
                    <td className="px-4 py-3 font-medium">{d.name}</td>
                    <td className="px-4 py-3 font-mono text-[13px] text-muted-foreground">{d.slug}</td>
                    <td className="px-4 py-3">
                      <Badge variant="secondary" className="font-mono">{d.vertical}</Badge>
                    </td>
                    <td className="px-4 py-3 font-mono text-[13px] text-muted-foreground">{d.owner_role}</td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <Switch
                          checked={d.status === 'active'}
                          onCheckedChange={() => toggleStatus(d)}
                          disabled={updateMutation.isPending}
                          aria-label={intl.formatMessage({ id: 'admin.domains.toggleStatus' }, { name: d.name })}
                          data-testid={`domain-toggle-${d.slug}`}
                        />
                        <span className="text-[12px] text-muted-foreground">
                          {intl.formatMessage({ id: d.status === 'active' ? 'admin.domains.status.active' : 'admin.domains.status.inactive' })}
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-3 text-right whitespace-nowrap">
                      <div className="inline-flex gap-2">
                        <Button variant="ghost" className="min-h-[36px]" onClick={() => setNistFor(d)} data-testid={`domain-nist-${d.slug}`}>
                          {intl.formatMessage({ id: 'admin.domains.nist.open' })}
                        </Button>
                        <Button variant="ghost" className="min-h-[36px]" onClick={() => setRedactionFor(d)} data-testid={`domain-redaction-${d.slug}`}>
                          {intl.formatMessage({ id: 'admin.domains.redaction.open' })}
                        </Button>
                        <Button
                          variant="outline"
                          className="min-h-[36px]"
                          onClick={() => setEdit(d)}
                          data-testid={`domain-edit-${d.slug}`}
                        >
                          {intl.formatMessage({ id: 'admin.domains.edit' })}
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </motion.div>

      {/* Tenant × domain matrix */}
      <motion.div variants={fadeInUp}>
        <TenantDomainMatrix domains={domains ?? []} />
      </motion.div>

      {/* Create dialog */}
      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{intl.formatMessage({ id: 'admin.domains.createNew' })}</DialogTitle>
          </DialogHeader>
          <form onSubmit={handleCreate} className="space-y-4" aria-label={intl.formatMessage({ id: 'admin.domains.createNew' })}>
            <div className="grid gap-2">
              <Label htmlFor="domain-slug">{intl.formatMessage({ id: 'admin.domains.field.slug' })}</Label>
              <Input
                id="domain-slug"
                value={create.slug}
                onChange={(e) => setCreate((f) => ({ ...f, slug: e.target.value }))}
                placeholder="tax_reconciliation"
                className="min-h-[44px] font-mono"
                data-testid="domain-slug-input"
                required
              />
              <p className="text-[12px] text-muted-foreground">{intl.formatMessage({ id: 'admin.domains.field.slugHint' })}</p>
            </div>
            <div className="grid gap-2">
              <Label htmlFor="domain-name">{intl.formatMessage({ id: 'admin.domains.field.name' })}</Label>
              <Input
                id="domain-name"
                value={create.name}
                onChange={(e) => setCreate((f) => ({ ...f, name: e.target.value }))}
                className="min-h-[44px]"
                data-testid="domain-name-input"
                required
              />
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="grid gap-2">
                <Label htmlFor="domain-vertical">{intl.formatMessage({ id: 'admin.domains.field.vertical' })}</Label>
                <Input
                  id="domain-vertical"
                  value={create.vertical}
                  onChange={(e) => setCreate((f) => ({ ...f, vertical: e.target.value }))}
                  placeholder="finance"
                  className="min-h-[44px] font-mono"
                />
              </div>
              <div className="grid gap-2">
                <Label htmlFor="domain-owner">{intl.formatMessage({ id: 'admin.domains.field.ownerRole' })}</Label>
                <Input
                  id="domain-owner"
                  value={create.owner_role}
                  onChange={(e) => setCreate((f) => ({ ...f, owner_role: e.target.value }))}
                  placeholder="finance.manager"
                  className="min-h-[44px] font-mono"
                />
              </div>
            </div>
            <div className="grid gap-2">
              <Label htmlFor="domain-approver">{intl.formatMessage({ id: 'admin.domains.field.approverRole' })}</Label>
              <Input
                id="domain-approver"
                value={create.default_approver_role}
                onChange={(e) => setCreate((f) => ({ ...f, default_approver_role: e.target.value }))}
                placeholder="finance.director"
                className="min-h-[44px] font-mono"
              />
            </div>
            <DialogFooter>
              <Button variant="outline" type="button" onClick={() => setCreateOpen(false)} className="min-h-[44px]">
                {intl.formatMessage({ id: 'common.cancel' })}
              </Button>
              <Button type="submit" disabled={createMutation.isPending} className="min-h-[44px]" data-testid="domain-create-submit">
                {createMutation.isPending
                  ? intl.formatMessage({ id: 'common.creating' })
                  : intl.formatMessage({ id: 'admin.domains.create' })}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Edit dialog */}
      <Dialog open={edit !== null} onOpenChange={(open) => { if (!open) setEdit(null); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{intl.formatMessage({ id: 'admin.domains.editTitle' }, { slug: edit?.slug ?? '' })}</DialogTitle>
          </DialogHeader>
          {edit && (
            <form onSubmit={handleEditSave} className="space-y-4" aria-label={intl.formatMessage({ id: 'admin.domains.editTitle' }, { slug: edit.slug })}>
              <div className="grid gap-2">
                <Label htmlFor="domain-edit-name">{intl.formatMessage({ id: 'admin.domains.field.name' })}</Label>
                <Input
                  id="domain-edit-name"
                  value={edit.name}
                  onChange={(e) => setEdit((f) => (f ? { ...f, name: e.target.value } : f))}
                  className="min-h-[44px]"
                  data-testid="domain-edit-name-input"
                  required
                />
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div className="grid gap-2">
                  <Label htmlFor="domain-edit-vertical">{intl.formatMessage({ id: 'admin.domains.field.vertical' })}</Label>
                  <Input
                    id="domain-edit-vertical"
                    value={edit.vertical}
                    onChange={(e) => setEdit((f) => (f ? { ...f, vertical: e.target.value } : f))}
                    className="min-h-[44px] font-mono"
                  />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="domain-edit-owner">{intl.formatMessage({ id: 'admin.domains.field.ownerRole' })}</Label>
                  <Input
                    id="domain-edit-owner"
                    value={edit.owner_role}
                    onChange={(e) => setEdit((f) => (f ? { ...f, owner_role: e.target.value } : f))}
                    className="min-h-[44px] font-mono"
                  />
                </div>
              </div>
              <div className="grid gap-2">
                <Label htmlFor="domain-edit-approver">{intl.formatMessage({ id: 'admin.domains.field.approverRole' })}</Label>
                <Input
                  id="domain-edit-approver"
                  value={edit.default_approver_role}
                  onChange={(e) => setEdit((f) => (f ? { ...f, default_approver_role: e.target.value } : f))}
                  className="min-h-[44px] font-mono"
                />
              </div>
              <DialogFooter>
                <Button variant="outline" type="button" onClick={() => setEdit(null)} className="min-h-[44px]">
                  {intl.formatMessage({ id: 'common.cancel' })}
                </Button>
                <Button type="submit" disabled={updateMutation.isPending} className="min-h-[44px]" data-testid="domain-edit-submit">
                  {updateMutation.isPending
                    ? intl.formatMessage({ id: 'common.saving' })
                    : intl.formatMessage({ id: 'admin.domains.save' })}
                </Button>
              </DialogFooter>
            </form>
          )}
        </DialogContent>
      </Dialog>

      {/* NIST profile drawer (compliance — audited + versioned) */}
      <NistEditor domain={nistFor} onClose={() => setNistFor(null)} />

      {/* Redaction policy drawer (PII — audited + versioned) */}
      <RedactionEditor domain={redactionFor} onClose={() => setRedactionFor(null)} />
    </motion.div>
  );
}
