import type { IntlShape } from 'react-intl';

/**
 * ONE shared vocabulary for a captured-login session's liveness status
 * (spec/debt TD-0014). Both the Sessions page tile and the bind-session dialog
 * render through this helper so they never diverge — and never print the raw
 * backend enum ("active" / "captured") untranslated.
 *
 * Ranking (highest wins): expired → NOT-CONFIGURED / NEEDS-VERIFICATION → expiringSoon
 * (≤2 days) → unknown-expiry → active.
 *
 * NOT-CONFIGURED (TD-0129) outranks every non-expired state on purpose: a 2026-07-27 audit
 * found the tile reading "active" for sessions whose runs the gate refuses, because only a
 * positive DEAD probe ever wrote a status. A session with no usable probe policy cannot run,
 * and saying "active" while every run is refused is the worst of both answers.
 *
 * NEEDS-VERIFICATION (3-state, D-4) sits at the same rank: a `verifiable` session (navigable
 * target, no fast-path pattern) is not provably runnable from metadata alone — only the
 * browser probe's differential decides — so the tile must not claim green "active" for it
 * either. It is neutral (warn), not an error: nothing is misconfigured, it just hasn't been
 * verified yet. Expired still outranks both.
 *
 * The day-count prefers the server-provided ``expires_in_days`` (canonical UTC math from the
 * API, TD-0016) and only falls back to parsing ``expires_at`` when that field is absent.
 */

/** Minimal session shape the status label needs — structurally satisfied by both
 *  the canonical ``Session`` (types/api.ts) and the Sessions page's richer row. */
export interface SessionStatusInput {
  status?: string;
  revoked?: boolean;
  expires_at?: string;
  expires_in_days?: number | null;
  expiry_unknown?: boolean;
  /** Server-derived (TD-0129): false when the session carries no usable probe policy, so
   *  the run gate refuses every run that needs it. Deterministic — no probe involved.
   *  Superseded by `policy_state` (3-state, D-4); kept for back-compat with older
   *  responses that predate `policy_state`. */
  policy_ready?: boolean;
  /** The typed reason behind `policy_ready === false` (e.g. `UNPROBEABLE`). */
  policy_reason?: string | null;
  /** Server-derived 3-state readiness (TD-0129, D-4). Preferred over `policy_ready`:
   *  - `not_configured` — no navigable target; the gate refuses every run (red).
   *  - `ready`          — a compilable fast-path pattern; runnable-proven (green/active).
   *  - `verifiable`     — navigable but no pattern; only a probe/differential can decide
   *                       (neutral "needs verification" — never green, never red). */
  policy_state?: 'ready' | 'verifiable' | 'not_configured';
}

export type SessionStatusTone = 'ok' | 'warn' | 'err';

export interface SessionStatusLabel {
  /** StatusBadge tone. */
  status: SessionStatusTone;
  /** Translated, human-facing label (never a raw backend enum). */
  label: string;
  /** Resolved days-until-expiry (null = unknown) so callers can drive styling
   *  without recomputing. */
  daysUntil: number | null;
  expired: boolean;
  expiringSoon: boolean;
}

/**
 * Days until a session expires.
 *
 * Prefers the server-provided ``expires_in_days`` (canonical UTC math — see the
 * ``GET /sessions`` route, TD-0016) so the value never depends on the browser's
 * timezone. Falls back to parsing ``expires_at`` only when the field is missing
 * (older/cached responses). Returns null when neither is available (unknown).
 */
export function sessionDaysUntil(s: SessionStatusInput): number | null {
  if (s.expires_in_days !== undefined && s.expires_in_days !== null) return s.expires_in_days;
  if (!s.expires_at) return null;
  const ts = new Date(s.expires_at).getTime();
  if (Number.isNaN(ts)) return null;
  return Math.ceil((ts - Date.now()) / (24 * 60 * 60 * 1000));
}

/** The single semantic status label for a session, shared across the UI. */
export function sessionStatusLabel(s: SessionStatusInput, intl: IntlShape): SessionStatusLabel {
  const daysUntil = sessionDaysUntil(s);
  const expired = daysUntil !== null && daysUntil <= 0;
  const expiringSoon = !expired && daysUntil !== null && daysUntil <= 2;

  if (expired) {
    return {
      status: 'err',
      label: intl.formatMessage({ id: 'sessions.expired' }),
      daysUntil, expired, expiringSoon,
    };
  }
  // 3-state readiness (D-4), preferred over the legacy boolean when present.
  if (s.policy_state === 'not_configured') {
    // No navigable target — the gate refuses every run. Error, as before.
    return {
      status: 'err',
      label: intl.formatMessage({ id: 'sessions.notConfigured' }),
      daysUntil, expired, expiringSoon,
    };
  }
  if (s.policy_state === 'verifiable') {
    // Navigable but no fast-path pattern — only a probe/differential can prove it live.
    // Neutral, not an error: nothing is misconfigured, it just isn't verified yet.
    return {
      status: 'warn',
      label: intl.formatMessage({ id: 'sessions.needsVerification' }),
      daysUntil, expired, expiringSoon,
    };
  }
  // Back-compat: responses that predate `policy_state` still carry the boolean. A session
  // the gate will refuse is not "active", whatever its expiry says.
  if (s.policy_state === undefined && s.policy_ready === false) {
    return {
      status: 'err',
      label: intl.formatMessage({ id: 'sessions.notConfigured' }),
      daysUntil, expired, expiringSoon,
    };
  }
  if (expiringSoon) {
    return {
      status: 'warn',
      label: intl.formatMessage({ id: 'sessions.v2.expiringSoon' }, { days: daysUntil ?? '?' }),
      daysUntil, expired, expiringSoon,
    };
  }
  // Known expiry beats this, but a capture with NO known expiry is "unknown"
  // liveness — warn rather than claim "active forever" (Bug 2.2, layer 2).
  if (s.expiry_unknown) {
    return {
      status: 'warn',
      label: intl.formatMessage({ id: 'sessions.expiryUnknown' }),
      daysUntil, expired, expiringSoon,
    };
  }
  return {
    status: 'ok',
    label: intl.formatMessage({ id: 'sessions.v2.active' }, { days: daysUntil ?? '?' }),
    daysUntil, expired, expiringSoon,
  };
}
