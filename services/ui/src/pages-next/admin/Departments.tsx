import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { motion } from 'framer-motion';
import { Search } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '@/components/ui/dialog';
import { DataTable, Toolbar, EmptyIllustration } from '@/components/foundation';
import type { Column } from '@/components/foundation/DataTable';
import { PageHeader } from '@/components/composite/PageHeader';
import { Breadcrumb } from '@/components/composite/Breadcrumb';
import { ErrorState } from '@/components/composite/ErrorState';
import { EmptyState } from '@/components/composite/EmptyState';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import { formatApiError, presentApiError } from '@/lib/api-errors';
import type { Department } from '@/types/api';
import { fadeInUp, stagger } from '@/lib/motion';

export default function DepartmentsV2() {
  const qc = useQueryClient();
  const intl = useIntl();
  const [search, setSearch] = useState('');
  const [dialogOpen, setDialogOpen] = useState(false);
  const [name, setName] = useState('');
  const [slug, setSlug] = useState('');
  const [domain, setDomain] = useState('');

  // Department catalog is the DB SoT (sot-closeout A1). Admin view lists ALL
  // departments (incl. disabled) via GET /admin/departments.
  const { data: departments, isLoading, error, refetch } = useQuery<Department[]>({
    queryKey: ['admin', 'departments'],
    queryFn: () => api.adminListDepartments(),
  });

  const createMutation = useMutation({
    mutationFn: () => api.adminCreateDepartment({ slug, name, domain: domain || undefined }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'departments'] });
      qc.invalidateQueries({ queryKey: ['departments'] });
      toast.success(intl.formatMessage({ id: 'admin.departments.toast.created' }));
      setName('');
      setSlug('');
      setDomain('');
      setDialogOpen(false);
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'admin.departments.toast.failed')),
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !slug.trim()) {
      toast.error(intl.formatMessage({ id: 'admin.departments.fillRequired' }));
      return;
    }
    createMutation.mutate();
  };

  const filtered = (departments ?? []).filter((d) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return (
      d.name.toLowerCase().includes(q) ||
      d.slug.toLowerCase().includes(q) ||
      (d.domain ?? '').toLowerCase().includes(q)
    );
  });

  const columns: Column<Department>[] = [
    { key: 'name', label: intl.formatMessage({ id: 'admin.departments.name' }), sortable: true, render: (r) => <span className="font-medium">{r.name}</span> },
    { key: 'slug', label: intl.formatMessage({ id: 'admin.departments.slug' }), sortable: true, render: (r) => <span className="font-mono text-[13px] text-muted-foreground">{r.slug}</span> },
    { key: 'domain', label: intl.formatMessage({ id: 'admin.departments.domain' }), sortable: true, render: (r) => <span className="text-[13px] text-muted-foreground">{r.domain}</span> },
  ];

  return (
    <motion.div className="space-y-6" variants={stagger()} initial="hidden" animate="visible" role="main" aria-label={intl.formatMessage({ id: 'admin.departments.title' })}>
      <Breadcrumb items={[
        { label: intl.formatMessage({ id: 'common.breadcrumb.dashboard' }), to: '/dashboard' },
        { label: intl.formatMessage({ id: 'common.breadcrumb.admin' }), to: '/admin/users' },
        { label: intl.formatMessage({ id: 'shell.nav.admin.departments' }) },
      ]} />
      <motion.div variants={fadeInUp}>
        <PageHeader title={intl.formatMessage({ id: 'admin.departments.title' })} />
      </motion.div>
      <motion.div variants={fadeInUp}>
        <Toolbar>
          <div className="relative flex-1 max-w-[320px]">
            <Search strokeWidth={1.5} className="absolute left-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={intl.formatMessage({ id: 'admin.departments.v2.searchPlaceholder' })}
              className="pl-9 min-h-[44px]"
            />
          </div>
          <Button className="min-h-[44px]" onClick={() => setDialogOpen(true)}>
            {intl.formatMessage({ id: 'admin.departments.create' })}
          </Button>
        </Toolbar>
      </motion.div>
      <motion.div variants={fadeInUp}>
        {isLoading && <Skeleton className="h-32 w-full" aria-label={intl.formatMessage({ id: 'common.loading' })} />}
        {error && <ErrorState message={presentApiError(error, intl).description} onRetry={refetch} />}
        {!isLoading && !error && (
          <DataTable<Department>
            columns={columns}
            data={filtered}
            sortable
            stickyHeader
            emptyState={
              <EmptyState
                icon={<EmptyIllustration variant="list" />}
                title={intl.formatMessage({ id: 'admin.departments.v2.empty' })}
              />
            }
          />
        )}
      </motion.div>

      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{intl.formatMessage({ id: 'admin.departments.createNew' })}</DialogTitle>
          </DialogHeader>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="grid gap-2">
              <Label htmlFor="dept-name-v2">{intl.formatMessage({ id: 'admin.departments.name' })}</Label>
              <Input id="dept-name-v2" value={name} onChange={(e) => setName(e.target.value)} className="min-h-[44px]" required />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="dept-slug-v2">{intl.formatMessage({ id: 'admin.departments.slug' })}</Label>
              <Input id="dept-slug-v2" value={slug} onChange={(e) => setSlug(e.target.value)} className="min-h-[44px]" required />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="dept-domain-v2">{intl.formatMessage({ id: 'admin.departments.domain' })}</Label>
              <Input id="dept-domain-v2" value={domain} onChange={(e) => setDomain(e.target.value)} className="min-h-[44px]" placeholder="general" />
            </div>
            <DialogFooter>
              <Button variant="outline" type="button" onClick={() => setDialogOpen(false)} className="min-h-[44px]">
                {intl.formatMessage({ id: 'common.cancel' })}
              </Button>
              <Button type="submit" disabled={createMutation.isPending} className="min-h-[44px]">
                {createMutation.isPending ? intl.formatMessage({ id: 'common.creating' }) : intl.formatMessage({ id: 'admin.departments.create' })}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </motion.div>
  );
}
