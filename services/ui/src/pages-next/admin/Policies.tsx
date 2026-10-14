import { useEffect, useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { motion } from 'framer-motion';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { PageHeader } from '@/components/composite/PageHeader';
import { Breadcrumb } from '@/components/composite/Breadcrumb';
import { ErrorState } from '@/components/composite/ErrorState';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import { formatApiError, presentApiError } from '@/lib/api-errors';
import type { Policy } from '@/types/api';
import { fadeInUp, stagger } from '@/lib/motion';

interface PolicyForm {
  auto_approve_below: string;
  escalation_threshold: string;
  max_approvers: string;
}

export default function PoliciesV2() {
  const qc = useQueryClient();
  const intl = useIntl();
  const [form, setForm] = useState<PolicyForm>({ auto_approve_below: '', escalation_threshold: '', max_approvers: '' });

  const { data: policy, isLoading, error, refetch } = useQuery({
    queryKey: ['admin', 'policies'],
    queryFn: () => api.adminListPolicies(),
    // The contract returns a single policy object, but the typed helper allows a
    // list; normalise to the first row either way.
    select: (data: Policy | Policy[]): Policy | undefined =>
      Array.isArray(data) ? data[0] : data,
  });

  // Initialise the form from the GET response once it lands. Keyed off the
  // fetched policy so a refetch (e.g. after save) reflects server truth.
  useEffect(() => {
    if (!policy) return;
    setForm({
      auto_approve_below: String(policy.auto_approve_below ?? ''),
      escalation_threshold: String(policy.escalation_threshold ?? ''),
      max_approvers: String(policy.max_approvers ?? ''),
    });
  }, [policy]);

  const saveMutation = useMutation({
    mutationFn: () => api.adminSavePolicy({
      auto_approve_below: Number(form.auto_approve_below),
      escalation_threshold: Number(form.escalation_threshold),
      max_approvers: Number(form.max_approvers),
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'policies'] });
      toast.success(intl.formatMessage({ id: 'admin.policies.toast.saved' }));
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'admin.policies.toast.failed')),
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    saveMutation.mutate();
  };

  return (
    <motion.div className="space-y-4 p-4 sm:p-6 lg:p-8" variants={stagger()} initial="hidden" animate="visible" role="main" aria-label={intl.formatMessage({ id: 'admin.policies.title' })}>
      <Breadcrumb items={[
        { label: intl.formatMessage({ id: 'common.breadcrumb.dashboard' }), to: '/dashboard' },
        { label: intl.formatMessage({ id: 'common.breadcrumb.admin' }), to: '/admin/users' },
        { label: intl.formatMessage({ id: 'shell.nav.admin.policies' }) },
      ]} />
      <motion.div variants={fadeInUp}>
        <PageHeader title={intl.formatMessage({ id: 'admin.policies.title' })} />
      </motion.div>
      <motion.div variants={fadeInUp}>
        <div className="rounded-lg border border-line-soft bg-paper p-6 max-w-[560px]" style={{ boxShadow: 'var(--depth-1)' }}>
          <h2 className="text-[16px] font-semibold leading-[1.4] mb-4">{intl.formatMessage({ id: 'admin.policies.thresholds' })}</h2>
          {isLoading && <Skeleton className="h-32 w-full" aria-label={intl.formatMessage({ id: 'common.loading' })} />}
          {error && <ErrorState message={presentApiError(error, intl).description} onRetry={refetch} />}
          {!isLoading && !error && (
            <form onSubmit={handleSubmit} className="space-y-4" aria-label={intl.formatMessage({ id: 'admin.policies.title' })}>
              <div className="grid gap-2">
                <Label htmlFor="auto-approve">{intl.formatMessage({ id: 'admin.policies.autoApprove' })}</Label>
                <Input
                  id="auto-approve"
                  type="number"
                  value={form.auto_approve_below}
                  onChange={(e) => setForm(f => ({ ...f, auto_approve_below: e.target.value }))}
                  className="min-h-[44px]"
                  aria-describedby="auto-approve-desc"
                />
                <p id="auto-approve-desc" className="text-[13px] text-muted-foreground">
                  {intl.formatMessage({ id: 'admin.policies.autoApproveDesc' })}
                </p>
              </div>
              <div className="grid gap-2">
                <Label htmlFor="escalation">{intl.formatMessage({ id: 'admin.policies.escalation' })}</Label>
                <Input
                  id="escalation"
                  type="number"
                  value={form.escalation_threshold}
                  onChange={(e) => setForm(f => ({ ...f, escalation_threshold: e.target.value }))}
                  className="min-h-[44px]"
                />
              </div>
              <div className="grid gap-2">
                <Label htmlFor="max-approvers">{intl.formatMessage({ id: 'admin.policies.maxApprovers' })}</Label>
                <Input
                  id="max-approvers"
                  type="number"
                  value={form.max_approvers}
                  onChange={(e) => setForm(f => ({ ...f, max_approvers: e.target.value }))}
                  className="min-h-[44px]"
                />
              </div>
              <Button type="submit" disabled={saveMutation.isPending} className="min-h-[44px]">
                {saveMutation.isPending
                  ? intl.formatMessage({ id: 'common.saving' })
                  : intl.formatMessage({ id: 'admin.policies.save' })}
              </Button>
            </form>
          )}
        </div>
      </motion.div>
    </motion.div>
  );
}
