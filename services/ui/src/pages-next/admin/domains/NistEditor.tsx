import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { ShieldAlert } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import {
  Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription, SheetFooter,
} from '@/components/ui/sheet';
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select';
import { ErrorState } from '@/components/composite/ErrorState';
import { toast } from 'sonner';
import { presentApiError } from '@/lib/api-errors';
import { api } from '@/lib/api';
import type { DomainMeta, NistProfile, NistUpdate } from '@/types/api';
import { parseList, parseExtra, stringifyExtra } from './parsers';

/** NIST profile editor (compliance — audited + versioned). Opens as a drawer for
 *  the given domain; the audit notice makes the "versioned & audited" framing
 *  visible. */
export function NistEditor({ domain, onClose }: { domain: DomainMeta | null; onClose: () => void }) {
  const intl = useIntl();
  const qc = useQueryClient();
  const slug = domain?.slug ?? '';

  const { data: profile, isLoading, error } = useQuery<NistProfile>({
    queryKey: ['admin', 'domains', slug, 'nist'],
    queryFn: () => api.adminGetNistProfile(slug),
    enabled: !!domain,
  });

  const [draft, setDraft] = useState<{
    delegation_max: string; confidence_threshold: string; amount_threshold_vnd: string;
    mandatory_controls: string; extra: string;
  } | null>(null);

  // Hydrate the local draft once the profile loads (or when switching domains).
  const view = draft ?? (profile ? {
    delegation_max: profile.delegation_max ?? '',
    confidence_threshold: profile.confidence_threshold != null ? String(profile.confidence_threshold) : '',
    amount_threshold_vnd: profile.amount_threshold_vnd != null ? String(profile.amount_threshold_vnd) : '',
    mandatory_controls: (profile.mandatory_controls ?? []).join('\n'),
    extra: stringifyExtra(profile.extra ?? {}),
  } : null);

  const mutation = useMutation({
    mutationFn: (body: NistUpdate) => api.adminUpdateNistProfile(slug, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'domains', slug, 'nist'] });
      toast.success(intl.formatMessage({ id: 'admin.domains.nist.toast.saved' }));
      setDraft(null);
      onClose();
    },
    onError: () => toast.error(intl.formatMessage({ id: 'admin.domains.nist.toast.saveFailed' })),
  });

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    if (!view) return;
    const conf = view.confidence_threshold.trim();
    const amt = view.amount_threshold_vnd.trim();
    mutation.mutate({
      delegation_max: view.delegation_max.trim() || undefined,
      confidence_threshold: conf ? Number(conf) : undefined,
      amount_threshold_vnd: amt ? Number(amt) : undefined,
      mandatory_controls: parseList(view.mandatory_controls),
      extra: parseExtra(view.extra),
    });
  };

  const set = (patch: Partial<NonNullable<typeof draft>>) =>
    setDraft((d) => ({ ...(d ?? view!), ...patch }));

  return (
    <Sheet open={domain !== null} onOpenChange={(open) => { if (!open) { setDraft(null); onClose(); } }}>
      <SheetContent className="w-full sm:max-w-lg overflow-y-auto" data-testid="domain-nist-sheet">
        <SheetHeader>
          <SheetTitle>{intl.formatMessage({ id: 'admin.domains.nist.title' }, { name: domain?.name ?? '' })}</SheetTitle>
          <SheetDescription>{intl.formatMessage({ id: 'admin.domains.nist.subtitle' }, { vertical: domain?.vertical ?? '' })}</SheetDescription>
        </SheetHeader>

        <div className="my-4 flex items-start gap-2 rounded-md border border-status-warn bg-status-warn-bg px-3 py-2 text-[13px] text-status-warn" role="note" data-testid="domain-nist-audit-notice">
          <ShieldAlert className="h-4 w-4 mt-0.5 shrink-0" strokeWidth={1.75} aria-hidden />
          <span>{intl.formatMessage({ id: 'admin.domains.nist.auditNotice' })}</span>
        </div>

        {isLoading && <Skeleton className="h-48 w-full" aria-label={intl.formatMessage({ id: 'common.loading' })} />}
        {error && <ErrorState message={presentApiError(error, intl).description} />}
        {view && !isLoading && (
          <form onSubmit={handleSave} className="space-y-4" aria-label={intl.formatMessage({ id: 'admin.domains.nist.title' }, { name: domain?.name ?? '' })}>
            <div className="grid gap-2">
              <Label htmlFor="nist-delegation">{intl.formatMessage({ id: 'admin.domains.nist.field.delegationMax' })}</Label>
              <Select value={view.delegation_max} onValueChange={(v) => set({ delegation_max: v })}>
                <SelectTrigger id="nist-delegation" className="min-h-[44px]" data-testid="nist-delegation-select">
                  <SelectValue placeholder="L3" />
                </SelectTrigger>
                <SelectContent>
                  {['L1', 'L2', 'L3', 'L4', 'L5'].map((lvl) => (
                    <SelectItem key={lvl} value={lvl}>{lvl}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="grid gap-2">
                <Label htmlFor="nist-confidence">{intl.formatMessage({ id: 'admin.domains.nist.field.confidenceThreshold' })}</Label>
                <Input
                  id="nist-confidence"
                  type="number" step="0.01" min="0" max="1"
                  value={view.confidence_threshold}
                  onChange={(e) => set({ confidence_threshold: e.target.value })}
                  className="min-h-[44px] font-mono"
                  data-testid="nist-confidence-input"
                />
              </div>
              <div className="grid gap-2">
                <Label htmlFor="nist-amount">{intl.formatMessage({ id: 'admin.domains.nist.field.amountThreshold' })}</Label>
                <Input
                  id="nist-amount"
                  type="number" min="0"
                  value={view.amount_threshold_vnd}
                  onChange={(e) => set({ amount_threshold_vnd: e.target.value })}
                  className="min-h-[44px] font-mono"
                  data-testid="nist-amount-input"
                />
              </div>
            </div>
            <div className="grid gap-2">
              <Label htmlFor="nist-controls">{intl.formatMessage({ id: 'admin.domains.nist.field.mandatoryControls' })}</Label>
              <textarea
                id="nist-controls"
                value={view.mandatory_controls}
                onChange={(e) => set({ mandatory_controls: e.target.value })}
                rows={4}
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm font-mono"
                placeholder={'PR.AC-1\nPR.AC-4'}
                data-testid="nist-controls-input"
              />
              <p className="text-[12px] text-muted-foreground">{intl.formatMessage({ id: 'admin.domains.nist.field.mandatoryControlsHint' })}</p>
            </div>
            <div className="grid gap-2">
              <Label htmlFor="nist-extra">{intl.formatMessage({ id: 'admin.domains.field.extra' })}</Label>
              <textarea
                id="nist-extra"
                value={view.extra}
                onChange={(e) => set({ extra: e.target.value })}
                rows={3}
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm font-mono"
                placeholder={'max_ai_turns=5\nbias_check_required=true'}
                data-testid="nist-extra-input"
              />
              <p className="text-[12px] text-muted-foreground">{intl.formatMessage({ id: 'admin.domains.field.extraHint' })}</p>
            </div>
            {profile?.version != null && (
              <p className="text-[12px] text-muted-foreground" data-testid="nist-version">
                {intl.formatMessage({ id: 'admin.domains.versionLine' }, { version: String(profile.version), by: profile.updated_by ?? '—' })}
              </p>
            )}
            <SheetFooter>
              <Button variant="outline" type="button" onClick={() => { setDraft(null); onClose(); }} className="min-h-[44px]">
                {intl.formatMessage({ id: 'common.cancel' })}
              </Button>
              <Button type="submit" disabled={mutation.isPending} className="min-h-[44px]" data-testid="nist-save">
                {mutation.isPending ? intl.formatMessage({ id: 'common.saving' }) : intl.formatMessage({ id: 'admin.domains.save' })}
              </Button>
            </SheetFooter>
          </form>
        )}
      </SheetContent>
    </Sheet>
  );
}
