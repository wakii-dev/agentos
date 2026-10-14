import { useEffect, useRef, useState } from 'react';
import { useIntl } from 'react-intl';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import type { AgentWorkNode } from '@/types/agent-work';

interface Props {
  open: boolean;
  onClose: () => void;
  onConfirm: (reason: string) => void;
  agent: AgentWorkNode | null;
  submitting?: boolean;
}

/**
 * Confirm modal for "Chạy lại agent" — surface fail reason + ask for a textual
 * justification (≥3 chars) so the audit log captures intent. See plan D8.
 */
export function RerunAgentModal({ open, onClose, onConfirm, agent, submitting }: Props) {
  const intl = useIntl();
  const [reason, setReason] = useState('');
  // Synchronous guard against rapid double-submit: `submitting` (isPending) lags
  // one render, so a fast second click would fire a 2nd mutation before the
  // button disables. A ref blocks it in the same tick.
  const submittedRef = useRef(false);

  useEffect(() => {
    if (!open) { setReason(''); submittedRef.current = false; }
  }, [open]);

  useEffect(() => {
    // Re-arm once the mutation settles (on error the modal stays open).
    if (!submitting) submittedRef.current = false;
  }, [submitting]);

  if (!agent) return null;

  const canSubmit = reason.trim().length >= 3 && !submitting;

  return (
    <Dialog open={open} onOpenChange={(v) => { if (!v) onClose(); }}>
      <DialogContent className="bg-paper" data-testid="rerun-agent-modal">
        <DialogHeader>
          <DialogTitle>
            {intl.formatMessage(
              { id: 'agent.rerun.title', defaultMessage: 'Chạy lại agent: {name}' },
              { name: agent.display_name || agent.agent_id },
            )}
          </DialogTitle>
          <DialogDescription>
            {intl.formatMessage({
              id: 'agent.rerun.description',
              defaultMessage:
                'Hành động này tạo một invocation mới cho agent này. Nhập lý do để ghi nhật ký audit.',
            })}
          </DialogDescription>
        </DialogHeader>

        {agent.error && (
          <div className="rounded-md bg-status-err-bg p-3 text-sm text-status-err">
            <p className="font-medium">{intl.formatMessage({ id: 'agent.rerun.lastError', defaultMessage: 'Lỗi gần nhất:' })}</p>
            <p className="font-mono break-words">{agent.error}</p>
          </div>
        )}

        {agent.input_ref && (
          <details className="text-xs">
            <summary className="cursor-pointer text-accent">{intl.formatMessage({ id: 'agent.rerun.viewInput', defaultMessage: 'Xem input snapshot' })}</summary>
            <pre className="mt-2 max-h-32 overflow-auto rounded bg-paper-2 p-2 font-mono">
              {JSON.stringify(agent.input_ref, null, 2)}
            </pre>
          </details>
        )}

        <div className="space-y-1.5">
          <Label htmlFor="rerun-reason">
            {intl.formatMessage({ id: 'agent.rerun.reason', defaultMessage: 'Vì sao chạy lại?' })}
          </Label>
          <textarea
            id="rerun-reason"
            className="w-full rounded-md border border-line bg-paper p-2 text-sm min-h-[80px]"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            aria-invalid={reason.length > 0 && reason.trim().length < 3}
            data-testid="rerun-reason-input"
          />
          <p className="text-xs text-muted-foreground">
            {intl.formatMessage({ id: 'agent.rerun.minChars', defaultMessage: 'Tối thiểu 3 ký tự ({count}/3)' }, { count: reason.trim().length })}
          </p>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={submitting}>
            {intl.formatMessage({ id: 'common.cancel', defaultMessage: 'Huỷ' })}
          </Button>
          <Button
            disabled={!canSubmit}
            onClick={() => { if (canSubmit && !submittedRef.current) { submittedRef.current = true; onConfirm(reason.trim()); } }}
            data-testid="rerun-confirm-btn"
          >
            {submitting
              ? intl.formatMessage({ id: 'agent.rerun.submitting', defaultMessage: 'Đang gửi...' })
              : intl.formatMessage({ id: 'agent.rerun.confirm', defaultMessage: 'Xác nhận chạy lại' })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
