import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import type { DomainMeta, TenantMeta } from '@/types/api';

/** Tenant × domain access matrix. Pick a tenant, then toggle which domains it may
 *  use. A tenant with no bindings may use ANY domain (backend semantics) — the
 *  first toggle starts restricting it. */
export function TenantDomainMatrix({ domains }: { domains: DomainMeta[] }) {
  const intl = useIntl();
  const qc = useQueryClient();
  const [tenantId, setTenantId] = useState('');

  const { data: tenants } = useQuery<TenantMeta[]>({
    queryKey: ['admin', 'tenants'],
    queryFn: () => api.adminListTenants(),
  });

  const { data: bindings } = useQuery({
    queryKey: ['admin', 'tenant-domains', tenantId],
    queryFn: () => api.adminListTenantDomains(tenantId),
    enabled: !!tenantId,
  });

  const enabledSet = new Set((bindings ?? []).filter((b) => b.enabled).map((b) => b.domain_id));
  // No rows for a tenant → that tenant may use ANY domain (backend semantics).
  const hasBindings = (bindings ?? []).length > 0;

  const mutation = useMutation({
    mutationFn: ({ domainSlug, enabled }: { domainSlug: string; enabled: boolean }) =>
      api.adminSetTenantDomain(tenantId, domainSlug, enabled),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'tenant-domains', tenantId] });
      toast.success(intl.formatMessage({ id: 'admin.domains.matrix.toast.saved' }));
    },
    onError: () => toast.error(intl.formatMessage({ id: 'admin.domains.matrix.toast.saveFailed' })),
  });

  return (
    <section className="rounded-lg border border-line-soft bg-paper p-5" style={{ boxShadow: 'var(--depth-1)' }} aria-label={intl.formatMessage({ id: 'admin.domains.matrix.title' })}>
      <h2 className="text-lg font-semibold text-ink mb-1">{intl.formatMessage({ id: 'admin.domains.matrix.title' })}</h2>
      <p className="text-[13px] text-muted-foreground mb-4">{intl.formatMessage({ id: 'admin.domains.matrix.subtitle' })}</p>

      <div className="max-w-xs mb-4">
        <Label htmlFor="matrix-tenant" className="sr-only">{intl.formatMessage({ id: 'admin.domains.matrix.pickTenant' })}</Label>
        <Select value={tenantId} onValueChange={setTenantId}>
          <SelectTrigger id="matrix-tenant" className="min-h-[44px]" data-testid="matrix-tenant-select">
            <SelectValue placeholder={intl.formatMessage({ id: 'admin.domains.matrix.pickTenant' })} />
          </SelectTrigger>
          <SelectContent>
            {(tenants ?? []).map((t) => (
              <SelectItem key={t.slug} value={t.slug}>{t.display_name}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {tenantId && !hasBindings && (
        <p className="text-[13px] text-muted-foreground mb-3" data-testid="matrix-all-allowed">
          {intl.formatMessage({ id: 'admin.domains.matrix.allAllowed' })}
        </p>
      )}

      {tenantId && (
        <div className="space-y-2" data-testid="matrix-rows">
          {domains.map((d) => {
            const enabled = hasBindings ? enabledSet.has(d.slug) : true;
            return (
              <div key={d.slug} className="flex items-center justify-between gap-3 rounded-md border border-line-soft px-3 py-2" data-testid={`matrix-row-${d.slug}`}>
                <span className="flex items-center gap-2">
                  <span className="font-medium">{d.name}</span>
                  <span className="font-mono text-[12px] text-muted-foreground">{d.slug}</span>
                </span>
                <Switch
                  checked={enabled}
                  onCheckedChange={(checked) => mutation.mutate({ domainSlug: d.slug, enabled: checked })}
                  disabled={mutation.isPending}
                  aria-label={intl.formatMessage({ id: 'admin.domains.matrix.toggle' }, { name: d.name })}
                  data-testid={`matrix-toggle-${d.slug}`}
                />
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
