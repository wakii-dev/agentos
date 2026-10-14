import { useEffect, useMemo, useState } from 'react';
import type { IntlShape } from 'react-intl';
import { useMutation } from '@tanstack/react-query';
import { toast } from 'sonner';
import { authToken } from '@/lib/authToken'; // TD-0071a: shared bearer accessor
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Input } from '@/components/ui/input';
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetFooter } from '@/components/ui/sheet';
import { Popover, PopoverTrigger, PopoverContent } from '@/components/ui/popover';
import {
  Command,
  CommandInput,
  CommandList,
  CommandEmpty,
  CommandGroup,
  CommandItem,
  CommandSeparator,
} from '@/components/ui/command';
import { Check, ChevronsUpDown } from 'lucide-react';
import { cn } from '@/lib/utils';
import { api } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { AddPortalForm } from '@/components/portals/AddPortalForm';
import {
  entityLabel,
  systemLabel,
  type BrowserSession,
  type Entity,
  type SystemKey,
  type SystemMeta,
} from './SessionsModel';

export function NewSessionSheet({
  open,
  onClose,
  intl,
  systems,
  onStarted,
}: {
  open: boolean;
  onClose: () => void;
  intl: IntlShape;
  systems: SystemMeta[];
  onStarted: (bs: BrowserSession) => void;
}) {
  const [system, setSystem] = useState<SystemKey>('');
  const [entity, setEntity] = useState<Entity>('');
  const [sessionName, setSessionName] = useState('');
  // Searchable picker (R-1) + add-portal dialog (R-2) open state.
  const [pickerOpen, setPickerOpen] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  // Reset the typed name each time the sheet opens so one session's name never
  // pre-fills the next (the field is uncontrolled-by-placeholder; empty = show autoName).
  useEffect(() => {
    if (open) setSessionName('');
  }, [open]);
  // Default to the first available system once the catalog resolves; the selected
  // slug may not exist after a catalog refresh, so fall back to the first row.
  const sys = systems.find((s) => s.key === system) ?? systems[0];
  const targetUrl = sys ? `https://${sys.url}` : '';
  // Clamp the picked entity to the selected system's catalog list — switching
  // systems (or a catalog refresh) must never leave a stale code from another
  // system selected. Defaults to the first declared entity.
  const activeEntity = sys && sys.entities.includes(entity) ? entity : (sys?.entities[0] ?? '');

  // Auto-name prefill (T8/R-02): build a suggested name whenever portal/entity changes.
  // Use the localized portal label (systemLabel) — NOT the raw slug — so the hint reads
  // "Cổng CQT …" not "cqt_portal …" for the seeded portals whose label is an i18n key.
  const autoName = useMemo(() => {
    if (!sys) return '';
    const portal = systemLabel(sys, intl);
    const entityPart = activeEntity ? ` ${activeEntity}` : '';
    const now = new Date();
    const ts = `${String(now.getDate()).padStart(2, '0')}/${String(now.getMonth() + 1).padStart(2, '0')} ${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
    return `${portal}${entityPart} · ${ts}`;
  }, [sys, activeEntity, intl]);

  const startMutation = useMutation({
    mutationFn: () => api.startSession(sys!.key, targetUrl, sys!.needsEntity ? activeEntity : null,
      sessionName.trim() || undefined),
    onSuccess: (r: { session_id?: string; key?: string; target_url?: string }) => {
      const id = r.session_id ?? r.key ?? '';
      onStarted({
        id,
        token: authToken() ?? '',
        targetUrl: r.target_url ?? targetUrl,
      });
    },
    onError: (e) =>
      toast.error(intl.formatMessage({ id: 'sessions.toast.startFailed' }), {
        description: formatApiError(e, intl),
      }),
  });

  return (
    <>
    <Sheet open={open} onOpenChange={(o) => !o && onClose()}>
      <SheetContent side="right" className="w-full sm:max-w-md flex flex-col bg-paper">
        <SheetHeader>
          <SheetTitle>{intl.formatMessage({ id: 'sessions.new' })}</SheetTitle>
          <SheetDescription>{intl.formatMessage({ id: 'sessions.new.description' })}</SheetDescription>
        </SheetHeader>

        <div className="flex-1 overflow-y-auto py-4 space-y-6">
          <div className="space-y-1.5">
            <Label htmlFor="sys-select">
              {intl.formatMessage({ id: 'sessions.systemNeed' })}{' '}
              <span className="text-status-err">*</span>
            </Label>
            <Popover open={pickerOpen} onOpenChange={setPickerOpen}>
              <PopoverTrigger asChild>
                <Button
                  id="sys-select"
                  type="button"
                  variant="outline"
                  role="combobox"
                  aria-expanded={pickerOpen}
                  aria-label={intl.formatMessage({ id: 'sessions.systemNeed' })}
                  className="w-full justify-between font-normal"
                >
                  <span className="truncate">
                    {sys
                      ? `${systemLabel(sys, intl)} (${sys.url})`
                      : intl.formatMessage({ id: 'sessions.system.search' })}
                  </span>
                  <ChevronsUpDown className="ml-2 h-4 w-4 shrink-0 opacity-50" />
                </Button>
              </PopoverTrigger>
              <PopoverContent className="w-[--radix-popover-trigger-width] p-0" align="start">
                <Command>
                  <CommandInput placeholder={intl.formatMessage({ id: 'sessions.system.search' })} />
                  <CommandList>
                    <CommandEmpty>{intl.formatMessage({ id: 'sessions.system.none' })}</CommandEmpty>
                    <CommandGroup>
                      {systems.map((s) => (
                        <CommandItem
                          key={s.key}
                          value={`${systemLabel(s, intl)} ${s.url} ${s.key}`}
                          onSelect={() => {
                            setSystem(s.key);
                            setPickerOpen(false);
                          }}
                        >
                          <Check
                            className={cn('mr-2 h-4 w-4', sys?.key === s.key ? 'opacity-100' : 'opacity-0')}
                          />
                          <span className="flex-1 truncate">{systemLabel(s, intl)}</span>
                          <span className="ml-2 text-xs text-muted-foreground truncate">{s.url}</span>
                        </CommandItem>
                      ))}
                    </CommandGroup>
                    <CommandSeparator />
                    <CommandGroup>
                      <CommandItem
                        value="__add_new_portal__"
                        onSelect={() => {
                          setPickerOpen(false);
                          setAddOpen(true);
                        }}
                      >
                        {intl.formatMessage({ id: 'sessions.system.add' })}
                      </CommandItem>
                    </CommandGroup>
                  </CommandList>
                </Command>
              </PopoverContent>
            </Popover>
          </div>

          {sys?.needsEntity && (
            <div className="space-y-1.5">
              <Label id="entity-group-label">{intl.formatMessage({ id: 'sessions.entity' })}</Label>
              <div className="flex flex-wrap gap-2" role="group" aria-labelledby="entity-group-label">
                {sys.entities.map((code) => (
                  <Button
                    key={code}
                    type="button"
                    variant={activeEntity === code ? 'default' : 'outline'}
                    size="sm"
                    onClick={() => setEntity(code)}
                    style={
                      activeEntity === code
                        ? { background: 'var(--brand)', color: 'var(--brand-ink)' }
                        : undefined
                    }
                  >
                    {entityLabel(code, intl)}
                  </Button>
                ))}
              </div>
            </div>
          )}

          <div className="space-y-1.5">
            <Label htmlFor="session-name-input">
              {intl.formatMessage({ id: 'sessions.name.field' })}
            </Label>
            <Input
              id="session-name-input"
              value={sessionName}
              onChange={(e) => setSessionName(e.target.value)}
              placeholder={autoName}
            />
            <p className="text-xs text-muted-foreground">
              {intl.formatMessage({ id: 'sessions.name.hint' })}
            </p>
          </div>

          <div className="rounded-md bg-bg border border-line-soft p-4 space-y-2">
            <h3 className="text-sm font-semibold">
              {intl.formatMessage({ id: 'sessions.v2.flow.title' })}
            </h3>
            <ol className="text-xs text-muted-foreground space-y-1 list-decimal list-inside">
              <li>{intl.formatMessage({ id: 'sessions.flow.step1' })}</li>
              <li>{intl.formatMessage({ id: 'sessions.flow.step2' })}</li>
              <li>{intl.formatMessage({ id: 'sessions.flow.step3' })}</li>
              <li>{intl.formatMessage({ id: 'sessions.flow.step4' })}</li>
            </ol>
            <p className="text-[11px] text-muted-foreground pt-1">
              {intl.formatMessage({ id: 'sessions.v2.flow.note' })}
            </p>
          </div>
        </div>

        <SheetFooter className="border-t border-line pt-3">
          <Button variant="ghost" onClick={onClose} disabled={startMutation.isPending}>
            {intl.formatMessage({ id: 'sessions.cancel' })}
          </Button>
          <div className="flex-1" />
          <Button
            onClick={() => startMutation.mutate()}
            disabled={startMutation.isPending || !sys}
          >
            {intl.formatMessage({ id: 'sessions.v2.openLogin' })}
          </Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
    <AddPortalForm
      open={addOpen}
      onOpenChange={setAddOpen}
      intl={intl}
      onAdded={(ss) => setSystem(ss)}
    />
    </>
  );
}
