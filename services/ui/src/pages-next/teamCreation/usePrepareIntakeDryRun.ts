import { useCallback } from 'react';
import { api } from '@/lib/api';
import type { IntakeMapped, IntakeTransform, Unresolved } from '@/lib/api';

interface Args {
  sessionId: string;
  intake?: Record<string, unknown>;
  ops: IntakeTransform[];
  mapped?: IntakeMapped;
  onConfirmed?: (
    built: boolean,
    issues: string[],
    definition?: Record<string, unknown>,
    unresolved?: Unresolved[],
    intake?: Record<string, unknown>,
  ) => void;
}

/** Persist the exact working intake before a trial reads the server-side draft. */
export function usePrepareIntakeDryRun({ sessionId, intake, ops, mapped, onConfirmed }: Args) {
  return useCallback(async () => {
    const response = await api.postIntakeConfirm(sessionId, {
      intake: { ...(intake ?? {}), transforms: ops },
      ...(mapped ? { mapped } : {}),
    });
    onConfirmed?.(
      response.built, response.issues ?? [], response.definition, response.unresolved ?? [],
      // SoT: hand the server's persisted intake up so the controller stays in sync (the
      // dry-run prep is also a confirm — its persisted intake is authoritative).
      response.intake,
    );
  }, [sessionId, intake, ops, mapped, onConfirmed]);
}
