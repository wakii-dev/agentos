/**
 * The ONE session-probe owner on the FE (TD-0069 · MR !394 package 2B, operation 5).
 *
 * Before this module the probe mutation lived inside the presentational `SessionTile`
 * and read a boolean (`r.alive`) that the typed producer no longer emits — so every
 * probe silently took the "dead" branch. Both problems are fixed in one place:
 *
 * - the mutation lives in the Sessions data/adapter layer (the tile is presentational
 *   again and simply calls `probe(session)`);
 * - the verdict is read from the typed `status`/`reason`, with three branches
 *   (`alive` · `dead` · `unknown`) instead of a two-valued field. `unknown` is NOT
 *   success: it reports the reason and refreshes nothing (the harness never degrades
 *   stored state on its own uncertainty), while a `dead` verdict invalidates the list so
 *   the metadata badge converges with portal truth.
 *
 * `verify` is the same call without the toasts, used by the remediation flow to obtain
 * the `alive/VERIFIED` evidence it needs before resuming.
 */
import { useCallback } from 'react';
import type { IntlShape } from 'react-intl';
import { useMutation } from '@tanstack/react-query';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { probeReasonKey, type ProbeOutcome } from '@/lib/sessionContracts';

export interface SessionProbeOwner {
  /** Probe one session key and report the typed verdict as a toast. */
  probe: (sessionKey: string) => void;
  /** Is THIS key currently being probed (per-key, so one spinner per tile)? */
  isProbing: (sessionKey: string) => boolean;
  /** Silent probe used for machine decisions (remediation verification). */
  verify: (sessionKey: string) => Promise<ProbeOutcome>;
}

export function useSessionProbe(
  intl: IntlShape,
  invalidateSessions: () => Promise<void> | void,
): SessionProbeOwner {
  const probeMutation = useMutation({
    mutationFn: (sessionKey: string) => api.probeSession(sessionKey),
    onSuccess: (outcome) => {
      const reason = intl.formatMessage({ id: probeReasonKey(outcome.reason) });
      if (outcome.status === 'alive') {
        toast.success(intl.formatMessage({ id: 'sessions.probe.alive' }));
        void invalidateSessions();
        return;
      }
      if (outcome.status === 'dead') {
        toast.error(intl.formatMessage({ id: 'sessions.probe.dead' }), { description: reason });
        // A positive death verdict already marked the row expired server-side.
        void invalidateSessions();
        return;
      }
      // `unknown` — the harness could not prove either way. Never a success toast, and
      // never a status write: the reason tells the owner whether to retry or configure.
      toast.error(intl.formatMessage({ id: 'sessions.probe.unknown' }), { description: reason });
    },
    onError: (error) => {
      toast.error(intl.formatMessage({ id: 'sessions.probe.error' }), {
        description: formatApiError(error, intl),
      });
    },
  });

  const isProbing = useCallback(
    (sessionKey: string) => probeMutation.isPending && probeMutation.variables === sessionKey,
    [probeMutation.isPending, probeMutation.variables],
  );

  return {
    probe: (sessionKey: string) => { if (sessionKey) probeMutation.mutate(sessionKey); },
    isProbing,
    verify: (sessionKey: string) => api.probeSession(sessionKey),
  };
}
