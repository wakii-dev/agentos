import { useRef, useState } from 'react';
import type { IntlShape } from 'react-intl';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Input } from '@/components/ui/input';
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetFooter } from '@/components/ui/sheet';
import type { SessionRow } from './SessionsModel';

export function TransferOwnerDialog({
  target,
  intl,
  pending,
  onClose,
  onConfirm,
}: {
  target: SessionRow | null;
  intl: IntlShape;
  pending: boolean;
  onClose: () => void;
  onConfirm: (newOwner: string) => void;
}) {
  const [value, setValue] = useState('');
  return (
    <Sheet
      open={!!target}
      onOpenChange={(o) => {
        if (!o) {
          setValue('');
          onClose();
        }
      }}
    >
      <SheetContent side="right" className="w-full sm:max-w-[440px] flex flex-col bg-paper">
        <SheetHeader>
          <SheetTitle>{intl.formatMessage({ id: 'sessions.transfer.title' })}</SheetTitle>
          <p className="text-xs text-muted-foreground">
            {intl.formatMessage({ id: 'sessions.transfer.body' })}
          </p>
        </SheetHeader>
        <div className="flex-1 space-y-2 py-4">
          <Label htmlFor="transfer-owner">
            {intl.formatMessage({ id: 'sessions.transfer.field' })}
          </Label>
          <Input
            id="transfer-owner"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            placeholder={intl.formatMessage({ id: 'sessions.transfer.placeholder' })}
            autoFocus
          />
        </div>
        <SheetFooter>
          <Button variant="ghost" onClick={onClose}>
            {intl.formatMessage({ id: 'sessions.cancel' })}
          </Button>
          <Button disabled={!value.trim() || pending} onClick={() => onConfirm(value.trim())}>
            {intl.formatMessage({ id: 'sessions.transfer.submit' })}
          </Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  );
}

export function RenameSessionDialog({
  target,
  intl,
  pending,
  onClose,
  onConfirm,
}: {
  target: SessionRow | null;
  intl: IntlShape;
  pending: boolean;
  onClose: () => void;
  onConfirm: (name: string) => void;
}) {
  const [value, setValue] = useState('');
  // Pre-fill with current name when dialog opens (target changes).
  // Use a ref to track which target we last pre-filled so user edits aren't clobbered.
  const prefillRef = useRef<string | null>(null);
  const targetKey = (target?.session_id ?? target?.key) ?? null;
  if (targetKey !== prefillRef.current) {
    prefillRef.current = targetKey;
    setValue(target?.name ?? '');
  }
  return (
    <Sheet
      open={!!target}
      onOpenChange={(o) => {
        if (!o) {
          setValue('');
          onClose();
        }
      }}
    >
      <SheetContent side="right" className="w-full sm:max-w-[440px] flex flex-col bg-paper">
        <SheetHeader>
          <SheetTitle>{intl.formatMessage({ id: 'sessions.rename.title' })}</SheetTitle>
          <p className="text-xs text-muted-foreground">
            {intl.formatMessage({ id: 'sessions.rename.body' })}
          </p>
        </SheetHeader>
        <div className="flex-1 space-y-2 py-4">
          <Label htmlFor="rename-session-input">
            {intl.formatMessage({ id: 'sessions.rename.field' })}
          </Label>
          <Input
            id="rename-session-input"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            placeholder={intl.formatMessage({ id: 'sessions.rename.placeholder' })}
            autoFocus
          />
        </div>
        <SheetFooter>
          <Button variant="ghost" onClick={onClose}>
            {intl.formatMessage({ id: 'sessions.cancel' })}
          </Button>
          <Button
            disabled={!value.trim() || pending}
            onClick={() => onConfirm(value.trim())}
          >
            {intl.formatMessage({ id: 'sessions.rename.submit' })}
          </Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  );
}
