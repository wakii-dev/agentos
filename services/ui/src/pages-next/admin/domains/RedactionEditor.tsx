import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { EyeOff } from 'lucide-react';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Skeleton } from '@/components/ui/skeleton';
import {
  Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription,
} from '@/components/ui/sheet';
import { ErrorState } from '@/components/composite/ErrorState';
import { EmptyState } from '@/components/composite/EmptyState';
import { EmptyIllustration } from '@/components/foundation';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import { presentApiError } from '@/lib/api-errors';
import type { DomainMeta, RedactionPolicy, RedactionUpdate } from '@/types/api';

type MaskFlag = 'mask_identity' | 'mask_sample_values' | 'preserve_deidentified_amounts';
const MASK_FLAGS: readonly MaskFlag[] = ['mask_identity', 'mask_sample_values', 'preserve_deidentified_amounts'];

/** Redaction policy editor (PII — audited + versioned). Opens as a drawer; each
 *  (domain, feature) policy exposes its three mask flags as switches. The audit
 *  notice makes the "versioned & audited" framing visible. */
export function RedactionEditor({ domain, onClose }: { domain: DomainMeta | null; onClose: () => void }) {
  const intl = useIntl();
  const qc = useQueryClient();
  const slug = domain?.slug ?? '';

  const { data: policies, isLoading, error } = useQuery<RedactionPolicy[]>({
    queryKey: ['admin', 'domains', slug, 'redaction'],
    queryFn: () => api.adminGetRedaction(slug),
    enabled: !!domain,
  });

  const mutation = useMutation({
    mutationFn: (body: RedactionUpdate) => api.adminUpdateRedaction(slug, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'domains', slug, 'redaction'] });
      toast.success(intl.formatMessage({ id: 'admin.domains.redaction.toast.saved' }));
    },
    onError: () => toast.error(intl.formatMessage({ id: 'admin.domains.redaction.toast.saveFailed' })),
  });

  const toggleFlag = (p: RedactionPolicy, flag: MaskFlag) => {
    mutation.mutate({ feature: p.feature, [flag]: !p[flag] });
  };

  return (
    <Sheet open={domain !== null} onOpenChange={(open) => { if (!open) onClose(); }}>
      <SheetContent className="w-full sm:max-w-lg overflow-y-auto" data-testid="domain-redaction-sheet">
        <SheetHeader>
          <SheetTitle>{intl.formatMessage({ id: 'admin.domains.redaction.title' }, { name: domain?.name ?? '' })}</SheetTitle>
          <SheetDescription>{intl.formatMessage({ id: 'admin.domains.redaction.subtitle' })}</SheetDescription>
        </SheetHeader>

        <div className="my-4 flex items-start gap-2 rounded-md border border-status-err bg-status-err-bg px-3 py-2 text-[13px] text-status-err" role="note" data-testid="domain-redaction-audit-notice">
          <EyeOff className="h-4 w-4 mt-0.5 shrink-0" strokeWidth={1.75} aria-hidden />
          <span>{intl.formatMessage({ id: 'admin.domains.redaction.auditNotice' })}</span>
        </div>

        {isLoading && <Skeleton className="h-48 w-full" aria-label={intl.formatMessage({ id: 'common.loading' })} />}
        {error && <ErrorState message={presentApiError(error, intl).description} />}
        {!isLoading && !error && (policies ?? []).length === 0 && (
          <EmptyState
            icon={<EmptyIllustration variant="list" />}
            title={intl.formatMessage({ id: 'admin.domains.redaction.empty' })}
          />
        )}
        {!isLoading && (policies ?? []).map((p) => (
          <div key={p.feature} className="mb-4 rounded-lg border border-line-soft p-4" data-testid={`redaction-feature-${p.feature}`}>
            <div className="flex items-center justify-between mb-3">
              <span className="font-medium font-mono text-[13px]">{p.feature}</span>
              {p.version != null && (
                <span className="text-[12px] text-muted-foreground">{intl.formatMessage({ id: 'admin.domains.versionLine' }, { version: String(p.version), by: p.updated_by ?? '—' })}</span>
              )}
            </div>
            <div className="space-y-3">
              {MASK_FLAGS.map((flag) => (
                <div key={flag} className="flex items-center justify-between gap-3">
                  <Label htmlFor={`redaction-${p.feature}-${flag}`} className="text-[13px]">
                    {intl.formatMessage({ id: `admin.domains.redaction.flag.${flag}` })}
                  </Label>
                  <Switch
                    id={`redaction-${p.feature}-${flag}`}
                    checked={p[flag]}
                    onCheckedChange={() => toggleFlag(p, flag)}
                    disabled={mutation.isPending}
                    aria-label={intl.formatMessage({ id: `admin.domains.redaction.flag.${flag}` })}
                    data-testid={`redaction-toggle-${p.feature}-${flag}`}
                  />
                </div>
              ))}
            </div>
          </div>
        ))}
      </SheetContent>
    </Sheet>
  );
}
