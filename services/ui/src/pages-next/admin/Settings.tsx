import { useEffect, useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { motion } from 'framer-motion';
import { Switch } from '@/components/ui/switch';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import { Label } from '@/components/ui/label';
import { PageHeader } from '@/components/composite/PageHeader';
import { Breadcrumb } from '@/components/composite/Breadcrumb';
import { ErrorState } from '@/components/composite/ErrorState';
import { EmptyState } from '@/components/composite/EmptyState';
import { EmptyIllustration } from '@/components/foundation';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import { formatApiError, presentApiError } from '@/lib/api-errors';
import type { TenantFlag, TenantMeta } from '@/types/api';
import { fadeInUp, stagger } from '@/lib/motion';

const SOURCE_VARIANT: Record<TenantFlag['source'], 'default' | 'secondary' | 'outline'> = {
  tenant: 'default',
  env: 'secondary',
  default: 'outline',
};

/**
 * Admin per-tenant feature flags (admin-tenant-feature-flags R-5). Distinct from
 * the user-level /settings page: this is platform.admin only. Pick a target tenant
 * (from the DB-driven registry via adminListTenants), then toggle each registered
 * flag — a per-tenant override that wins over the env global, stored in
 * tenant_config and resolved at activate time.
 */
export default function AdminSettings() {
  const qc = useQueryClient();
  const intl = useIntl();
  const [tenantId, setTenantId] = useState<string>('');
  const [pendingConfirm, setPendingConfirm] = useState<{ flag: TenantFlag; enabled: boolean } | null>(null);

  const { data: tenants, isLoading: tenantsLoading, error: tenantsError, refetch: refetchTenants } =
    useQuery<TenantMeta[]>({
      queryKey: ['admin', 'tenants'],
      queryFn: () => api.adminListTenants(),
    });

  // Default the selector to the first tenant once the list loads.
  useEffect(() => {
    if (!tenantId && tenants && tenants.length > 0) {
      setTenantId(tenants[0].slug);
    }
  }, [tenants, tenantId]);

  const { data: flags, isLoading: flagsLoading, error: flagsError, refetch: refetchFlags } =
    useQuery<TenantFlag[]>({
      queryKey: ['admin', 'tenant-flags', tenantId],
      queryFn: () => api.listTenantFlags(tenantId),
      enabled: !!tenantId,
    });

  const setFlag = useMutation({
    mutationFn: ({ flagKey, enabled }: { flagKey: string; enabled: boolean }) =>
      api.setTenantFlag(tenantId, flagKey, enabled),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'tenant-flags', tenantId] });
      toast.success(intl.formatMessage({ id: 'admin.settings.toast.saved' }));
    },
    onError: (e: Error) => toast.error(formatApiError(e, intl, 'admin.settings.toast.saveFailed')),
  });

  const sourceLabel = (source: TenantFlag['source']) =>
    intl.formatMessage({ id: `admin.settings.source.${source}` });

  // config-sot P3: high-risk toggles require an explicit confirmation.
  //  * live_action (frtai → REAL tax-portal action): the dangerous direction is
  //    ENABLING (turning the live action ON). Disabling reverts to the safe
  //    dry-run, so it applies immediately.
  //  * security_sensitive (redaction.enabled / ai.synthetic_only default ON,
  //    redaction.strict): the dangerous direction is DISABLING a PII/data-egress
  //    guard. We confirm on ANY change of a security-sensitive flag so the
  //    weakening direction can never slip through without an audited, deliberate
  //    acknowledgement (re-enabling a guard is harmless but the extra click is
  //    cheap and keeps the gate direction-agnostic / correct for every such flag).
  const onToggle = (f: TenantFlag, enabled: boolean) => {
    const isLiveAction = f.risk === 'live_action';
    const needsConfirm = (isLiveAction && enabled) || (f.security_sensitive && !isLiveAction);
    if (needsConfirm) {
      setPendingConfirm({ flag: f, enabled });
      return;
    }
    setFlag.mutate({ flagKey: f.key, enabled });
  };

  const confirmPending = () => {
    if (!pendingConfirm) return;
    setFlag.mutate({ flagKey: pendingConfirm.flag.key, enabled: pendingConfirm.enabled });
    setPendingConfirm(null);
  };

  const cancelPending = () => setPendingConfirm(null);

  return (
    <motion.div
      className="space-y-6"
      variants={stagger()}
      initial="hidden"
      animate="visible"
      role="main"
      aria-label={intl.formatMessage({ id: 'admin.settings.title' })}
    >
      <Breadcrumb items={[
        { label: intl.formatMessage({ id: 'common.breadcrumb.dashboard' }), to: '/dashboard' },
        { label: intl.formatMessage({ id: 'common.breadcrumb.admin' }), to: '/admin/users' },
        { label: intl.formatMessage({ id: 'shell.nav.admin.settings' }) },
      ]} />
      <motion.div variants={fadeInUp}>
        <PageHeader
          title={intl.formatMessage({ id: 'admin.settings.title' })}
          subtitle={intl.formatMessage({ id: 'admin.settings.subtitle' })}
        />
      </motion.div>

      {/* Target tenant selector (admin is cross-tenant). */}
      <motion.div variants={fadeInUp} className="max-w-sm space-y-2">
        <Label htmlFor="flag-tenant">{intl.formatMessage({ id: 'admin.settings.tenant' })}</Label>
        {tenantsLoading && <Skeleton className="h-11 w-full" />}
        {tenantsError && <ErrorState message={presentApiError(tenantsError, intl).description} onRetry={refetchTenants} />}
        {!tenantsLoading && !tenantsError && (
          <Select value={tenantId} onValueChange={setTenantId}>
            <SelectTrigger
              id="flag-tenant"
              data-testid="flag-tenant-select"
              className="min-h-11 w-full"
              aria-label={intl.formatMessage({ id: 'admin.settings.tenant' })}
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {(tenants ?? []).map((t) => (
                <SelectItem key={t.slug} value={t.slug}>
                  {t.display_name} ({t.slug})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
      </motion.div>

      {/* Flags for the selected tenant. */}
      <motion.div variants={fadeInUp}>
        {tenantId && flagsLoading && <Skeleton className="h-40 w-full" />}
        {tenantId && flagsError && (
          <ErrorState message={presentApiError(flagsError, intl).description} onRetry={refetchFlags} />
        )}
        {tenantId && !flagsLoading && !flagsError && (flags ?? []).length === 0 && (
          <EmptyState
            icon={<EmptyIllustration variant="list" />}
            title={intl.formatMessage({ id: 'admin.settings.empty' })}
          />
        )}
        {tenantId && !flagsLoading && !flagsError && (flags ?? []).length > 0 && (
          <div
            className="rounded-lg border border-line-soft bg-paper divide-y divide-line-soft"
            style={{ boxShadow: 'var(--depth-1)' }}
          >
            {(flags ?? []).map((f) => (
              <div
                key={f.key}
                className="space-y-3 p-4"
                data-testid={`flag-row-${f.key}`}
              >
                <div className="flex items-start justify-between gap-4">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-medium">{intl.formatMessage({ id: f.label })}</span>
                      <Badge
                        variant={SOURCE_VARIANT[f.source]}
                        className="text-[10px]"
                        data-testid={`flag-source-${f.key}`}
                      >
                        {sourceLabel(f.source)}
                      </Badge>
                      {f.risk === 'live_action' && (
                        <Badge
                          variant="destructive"
                          className="text-[10px]"
                          data-testid={`flag-risk-${f.key}`}
                        >
                          {intl.formatMessage({ id: 'admin.settings.risk.liveAction' })}
                        </Badge>
                      )}
                      {f.security_sensitive && f.risk !== 'live_action' && (
                        <Badge
                          variant="outline"
                          className="text-[10px] border-status-warn text-status-warn"
                          data-testid={`flag-security-${f.key}`}
                        >
                          {intl.formatMessage({ id: 'admin.settings.risk.security' })}
                        </Badge>
                      )}
                    </div>
                    <p className="text-[13px] text-muted-foreground max-w-prose">
                      {intl.formatMessage({ id: f.description })}
                    </p>
                    {f.risk === 'live_action' && (
                      <p
                        className="text-[12px] font-medium text-destructive max-w-prose"
                        data-testid={`flag-warning-${f.key}`}
                      >
                        {intl.formatMessage({ id: 'admin.settings.warning.liveAction' })}
                      </p>
                    )}
                  </div>
                  <Switch
                    checked={f.enabled}
                    onCheckedChange={(enabled) => onToggle(f, enabled)}
                    disabled={setFlag.isPending || pendingConfirm?.flag.key === f.key}
                    aria-label={intl.formatMessage(
                      { id: 'admin.settings.toggle' },
                      { flag: intl.formatMessage({ id: f.label }) },
                    )}
                    data-testid={`flag-toggle-${f.key}`}
                  />
                </div>
                {pendingConfirm?.flag.key === f.key && (
                  <div className="flex flex-wrap items-center gap-2 rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2">
                    <span className="flex-1 text-[13px] font-medium text-destructive">
                      {intl.formatMessage(
                        {
                          id: f.risk === 'live_action'
                            ? 'admin.settings.confirm.liveAction'
                            : pendingConfirm.enabled
                              ? 'admin.settings.confirm.securitySensitive'
                              : 'admin.settings.confirm.securityWeaken',
                        },
                        { flag: intl.formatMessage({ id: f.label }) },
                      )}
                    </span>
                    <button
                      type="button"
                      onClick={cancelPending}
                      className="rounded px-2.5 py-1 text-[13px] font-medium text-muted-foreground hover:text-ink border border-line"
                    >
                      {intl.formatMessage({ id: 'common.cancel' })}
                    </button>
                    <button
                      type="button"
                      onClick={confirmPending}
                      disabled={setFlag.isPending}
                      className="rounded px-2.5 py-1 text-[13px] font-medium bg-destructive text-white hover:bg-destructive/90 disabled:opacity-50"
                    >
                      {intl.formatMessage({ id: 'common.confirm' })}
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </motion.div>
    </motion.div>
  );
}
