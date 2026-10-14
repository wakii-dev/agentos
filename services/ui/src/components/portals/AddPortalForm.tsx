import { useEffect, useMemo, useRef, useState } from 'react';
import type { IntlShape } from 'react-intl';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Input } from '@/components/ui/input';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '@/components/ui/dialog';
import { api } from '@/lib/api';
import { qk } from '@/lib/queryKeys'; // TD-0067: shared query-key SoT
import { formatApiError } from '@/lib/api-errors';
import { canonicalHost } from '@/lib/portalHost';

/**
 * Shared "Add a login system" form (spec portal-catalog-self-service, R-2/R-3/R-5/R-8).
 *
 * ONE component mounted at every add surface (Sessions "Thêm hệ thống" button and the
 * Recording Studio R-7 unknown-host CTA) — DRY, per teams-wizard-architecture INV-2.
 * source_system is NOT an input: the server derives a collision-safe slug from the login
 * host (R-8); the form only shows a read-only preview. success_pattern + entities are
 * optional (R-5). On success it invalidates ['portal-catalog'] so every picker refreshes
 * without a reload; a 409 surfaces the conflicting portal name from the canonical error
 * detail.
 */

/** Cosmetic slug preview — the canonical host (shared `canonicalHost`, mirrors BE
 *  `_canonical_host`) with the BE base derivation applied (non-alnum → ``_``). The BE is
 *  authoritative and may append a hash suffix on a lossy collision (R-8 Cách A). */
function slugPreview(url: string): string {
  const host = canonicalHost(url);
  return host.replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
}

export function AddPortalForm({
  open,
  onOpenChange,
  intl,
  prefillUrl,
  onAdded,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  intl: IntlShape;
  /** Prefill the login URL (R-7: Recording Studio passes the typed target URL). */
  prefillUrl?: string;
  /** Called with the server-derived source_system after a successful add. */
  onAdded?: (sourceSystem: string) => void;
}) {
  const qc = useQueryClient();
  const [displayName, setDisplayName] = useState('');
  const [loginUrl, setLoginUrl] = useState('');
  const [successPattern, setSuccessPattern] = useState('');
  const [entities, setEntities] = useState<string[]>([]);
  const [entityInput, setEntityInput] = useState('');
  const [urlError, setUrlError] = useState(false);
  const firstFieldRef = useRef<HTMLInputElement | null>(null);

  // Reset (and apply prefill) each time the dialog opens so one add never bleeds into
  // the next; prefillUrl is only honored on (re)open.
  useEffect(() => {
    if (open) {
      setDisplayName('');
      setLoginUrl(prefillUrl ?? '');
      setSuccessPattern('');
      setEntities([]);
      setEntityInput('');
      setUrlError(false);
    }
  }, [open, prefillUrl]);

  const slug = useMemo(() => slugPreview(loginUrl), [loginUrl]);

  const addMutation = useMutation({
    mutationFn: () =>
      api.addPortal({
        display_name: displayName.trim(),
        login_url: loginUrl.trim(),
        success_pattern: successPattern.trim() || null,
        entities,
      }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: qk.portalCatalog() });
      toast.success(intl.formatMessage({ id: 'portal.add.toast.ok' }));
      onAdded?.(r.source_system);
      onOpenChange(false);
    },
    onError: (e) =>
      // Canonical 409 PORTAL_HOST_CONFLICT carries the conflicting name in `detail`.
      toast.error(intl.formatMessage({ id: 'portal.add.toast.fail' }), {
        description: formatApiError(e, intl),
      }),
  });

  const addEntity = () => {
    const code = entityInput.trim();
    if (code && !entities.includes(code)) setEntities((prev) => [...prev, code]);
    setEntityInput('');
  };

  const canSubmit =
    displayName.trim().length > 0 && loginUrl.trim().length > 0 && !addMutation.isPending;

  const submit = () => {
    // Light client-side guard (BE is authoritative): require https.
    if (!/^https:\/\//i.test(loginUrl.trim())) {
      setUrlError(true);
      return;
    }
    setUrlError(false);
    addMutation.mutate();
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        className="max-w-md"
        onOpenAutoFocus={(e) => {
          // Focus the first field (name) rather than the close button (a11y).
          e.preventDefault();
          firstFieldRef.current?.focus();
        }}
      >
        <DialogHeader>
          <DialogTitle>{intl.formatMessage({ id: 'portal.add.title' })}</DialogTitle>
          <DialogDescription>{intl.formatMessage({ id: 'portal.add.desc' })}</DialogDescription>
        </DialogHeader>

        <div className="space-y-4 py-1">
          {/* Name (required) */}
          <div className="space-y-1.5">
            <Label htmlFor="portal-name">
              {intl.formatMessage({ id: 'portal.add.name.label' })}{' '}
              <span className="text-status-err">*</span>
            </Label>
            <Input
              id="portal-name"
              ref={firstFieldRef}
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder={intl.formatMessage({ id: 'portal.add.name.ph' })}
            />
            <p className="text-xs text-muted-foreground">
              {intl.formatMessage({ id: 'portal.add.name.help' })}
            </p>
          </div>

          {/* Login URL (required) */}
          <div className="space-y-1.5">
            <Label htmlFor="portal-url">
              {intl.formatMessage({ id: 'portal.add.url.label' })}{' '}
              <span className="text-status-err">*</span>
            </Label>
            <Input
              id="portal-url"
              type="url"
              inputMode="url"
              value={loginUrl}
              onChange={(e) => {
                setLoginUrl(e.target.value);
                if (urlError) setUrlError(false);
              }}
              aria-invalid={urlError}
              placeholder={intl.formatMessage({ id: 'portal.add.url.ph' })}
            />
            <p className={urlError ? 'text-xs text-status-err' : 'text-xs text-muted-foreground'}>
              {intl.formatMessage({ id: 'portal.add.url.help' })}
            </p>
          </div>

          {/* Slug preview (read-only, R-8) */}
          {slug && (
            <div className="space-y-1.5">
              <Label htmlFor="portal-slug">{intl.formatMessage({ id: 'portal.add.slug.label' })}</Label>
              <Input id="portal-slug" value={slug} readOnly disabled tabIndex={-1} />
              <p className="text-xs text-muted-foreground">
                {intl.formatMessage({ id: 'portal.add.slug.help' })}
              </p>
            </div>
          )}

          {/* Success pattern (optional, R-3/R-5) */}
          <div className="space-y-1.5">
            <Label htmlFor="portal-pattern">{intl.formatMessage({ id: 'portal.add.pattern.label' })}</Label>
            <Input
              id="portal-pattern"
              value={successPattern}
              onChange={(e) => setSuccessPattern(e.target.value)}
              placeholder={intl.formatMessage({ id: 'portal.add.pattern.ph' })}
            />
            <p className="text-xs text-muted-foreground">
              {intl.formatMessage({ id: 'portal.add.pattern.help' })}
            </p>
          </div>

          {/* Entities (optional chip input, R-5) */}
          <div className="space-y-1.5">
            <Label htmlFor="portal-entities">{intl.formatMessage({ id: 'portal.add.entities.label' })}</Label>
            <div className="flex flex-wrap gap-1.5">
              {entities.map((code) => (
                <span
                  key={code}
                  className="inline-flex items-center gap-1 rounded-full bg-bg border border-line-soft px-2 py-0.5 text-xs"
                >
                  {code}
                  <button
                    type="button"
                    onClick={() => setEntities((prev) => prev.filter((c) => c !== code))}
                    aria-label={intl.formatMessage({ id: 'portal.add.entities.remove' }, { code })}
                    className="text-muted-foreground hover:text-ink"
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>
            <Input
              id="portal-entities"
              value={entityInput}
              onChange={(e) => setEntityInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  addEntity();
                }
              }}
              onBlur={addEntity}
              placeholder={intl.formatMessage({ id: 'portal.add.entities.ph' })}
            />
            <p className="text-xs text-muted-foreground">
              {intl.formatMessage({ id: 'portal.add.entities.help' })}
            </p>
          </div>
        </div>

        <DialogFooter>
          <Button
            variant="ghost"
            onClick={() => onOpenChange(false)}
            disabled={addMutation.isPending}
          >
            {intl.formatMessage({ id: 'portal.add.cancel' })}
          </Button>
          <Button onClick={submit} disabled={!canSubmit}>
            {intl.formatMessage({ id: 'portal.add.submit' })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
