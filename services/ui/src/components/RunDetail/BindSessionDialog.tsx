import { useNavigate } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { toast } from 'sonner';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { api } from '@/lib/api';
import { qk } from '@/lib/queryKeys'; // TD-0080: one session-list key producer
import { sessionStatusLabel } from '@/lib/sessionStatus';

/**
 * Fix a run that failed "no bound login session" WITHOUT re-teaching: the user CHOOSES an
 * existing captured login session (or creates a new one) and binds it to the failing
 * fetch agent, then re-runs. The binding primitive is the owner-authorized
 * POST /sessions/{id}/bind-agent. No auto-bind — the user picks, so we never bind the
 * wrong portal's session.
 */
export function BindSessionDialog({
  open,
  onClose,
  agentId,
  runId,
  returnTo,
  onBound,
}: {
  open: boolean;
  onClose: () => void;
  agentId?: string;
  /** The run this bind unblocks — used to invalidate the run query + as the default
   *  "create new" return target. Optional: the team-creation wizard reuses this dialog
   *  pre-activation (no run yet) and supplies `returnTo` instead. */
  runId?: string;
  /** Where the "create + bind a new session" flow returns to after capture (defaults to
   *  the run page). The wizard passes its own resume URL so the user lands back in the
   *  trial step. */
  returnTo?: string;
  onBound?: () => void;
}) {
  const intl = useIntl();
  const qc = useQueryClient();
  const navigate = useNavigate();

  const { data: sessions, isLoading } = useQuery({
    queryKey: qk.sessions(),
    queryFn: () => api.listSessions(),
    enabled: open,
  });
  // Only sessions that can actually carry a live login (not revoked/expired) are bindable.
  const bindable = (sessions ?? []).filter(
    (s) => !s.revoked && s.status !== 'revoked' && s.status !== 'expired',
  );

  const bind = useMutation({
    mutationFn: (sessionKey: string) => api.bindSessionAgent(sessionKey, agentId as string),
    onSuccess: () => {
      toast.success(intl.formatMessage({ id: 'run.bindSession.toast.bound' }));
      if (runId) qc.invalidateQueries({ queryKey: ['run', runId] });
      onBound?.();
      onClose();
    },
    onError: () => toast.error(intl.formatMessage({ id: 'run.bindSession.toast.failed' })),
  });

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{intl.formatMessage({ id: 'run.bindSession.title' })}</DialogTitle>
          <DialogDescription>{intl.formatMessage({ id: 'run.bindSession.desc' })}</DialogDescription>
        </DialogHeader>

        {!agentId ? (
          <p className="text-sm text-muted-foreground py-2">
            {intl.formatMessage({ id: 'run.bindSession.noAgent' })}
          </p>
        ) : isLoading ? (
          <p className="text-sm text-muted-foreground py-2">
            {intl.formatMessage({ id: 'run.bindSession.loading' })}
          </p>
        ) : bindable.length === 0 ? (
          <p className="text-sm text-muted-foreground py-2">
            {intl.formatMessage({ id: 'run.bindSession.empty' })}
          </p>
        ) : (
          <ul className="flex flex-col gap-2 max-h-72 overflow-auto py-1">
            {bindable.map((s) => (
              <li
                key={s.key}
                className="flex items-center justify-between gap-3 rounded-lg border border-line-soft p-3"
              >
                <div className="min-w-0">
                  <div className="text-sm font-medium truncate">{s.name || s.key}</div>
                  <div className="text-xs text-muted-foreground truncate">
                    {s.source_system} · {sessionStatusLabel(s, intl).label}
                  </div>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={bind.isPending}
                  data-testid={`bind-session-${s.key}`}
                  onClick={() => bind.mutate(s.key)}
                >
                  {intl.formatMessage({ id: 'run.bindSession.bindBtn' })}
                </Button>
              </li>
            ))}
          </ul>
        )}

        <DialogFooter className="sm:justify-between">
          <Button
            variant="ghost"
            size="sm"
            data-testid="bind-session-create-new"
            onClick={() => {
              // Close the loop: carry the failing agent + a return target so the
              // Sessions page auto-binds the freshly captured session to this step
              // and brings the user back to re-run — no manual binding. The return
              // target is the run page by default, or the caller's `returnTo` (the
              // team-creation wizard passes its resume URL).
              const params = new URLSearchParams();
              if (agentId) params.set('bind_agent', agentId);
              const ret = returnTo ?? (runId ? `/runs/${runId}` : undefined);
              if (ret) params.set('return', ret);
              const qs = params.toString();
              navigate(qs ? `/sessions?${qs}` : '/sessions');
            }}
          >
            {intl.formatMessage({ id: 'run.bindSession.createNew' })}
          </Button>
          <Button variant="ghost" size="sm" onClick={onClose}>
            {intl.formatMessage({ id: 'common.close' })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
