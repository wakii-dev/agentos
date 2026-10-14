/**
 * The tile must not say "active" for a session whose runs the gate refuses (TD-0129),
 * and a refusal row must be readable without inventing wire fields (TD-0132).
 *
 * A 2026-07-27 audit measured the disagreement: only a positive DEAD probe ever wrote a
 * session status, so a session with no usable probe policy — the shape every legacy row had
 * — showed a green "active" badge while `POST /runs` refused every run that needed it.
 */
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { createIntl, createIntlCache } from 'react-intl';
import { IntlProvider } from 'react-intl';
import en from '@/i18n/en.json';
import { sessionStatusLabel } from '@/lib/sessionStatus';
import { SessionOutcomeRow } from '@/components/composite/SessionOutcomeRow';
import type { RunSessionOutcome } from '@/lib/sessionContracts';

const intl = createIntl({ locale: 'en', messages: en as Record<string, string> }, createIntlCache());

describe('sessionStatusLabel — policy readiness (TD-0129)', () => {
  it('reports an unconfigured session as an error, not as active (back-compat boolean)', () => {
    const st = sessionStatusLabel({ status: 'captured', policy_ready: false }, intl);
    expect(st.status).toBe('err');
    expect(st.label).toBe(en['sessions.notConfigured']);
  });

  it('keeps saying active when the policy resolves', () => {
    const st = sessionStatusLabel(
      { status: 'captured', policy_ready: true, expires_in_days: 30 },
      intl,
    );
    expect(st.status).toBe('ok');
  });

  it('treats an absent flag exactly as before, so older responses do not regress', () => {
    const st = sessionStatusLabel({ status: 'captured', expires_in_days: 30 }, intl);
    expect(st.status).toBe('ok');
  });

  it('lets a real expiry outrank not-configured', () => {
    // An expired session is expired regardless of its policy — the stronger, older fact wins.
    const st = sessionStatusLabel({ policy_ready: false, expires_in_days: -1 }, intl);
    expect(st.status).toBe('err');
    expect(st.label).toBe(en['sessions.expired']);
  });

  it('outranks expiring-soon, because an unrunnable session is not merely expiring', () => {
    const st = sessionStatusLabel({ policy_ready: false, expires_in_days: 1 }, intl);
    expect(st.label).toBe(en['sessions.notConfigured']);
  });

  it('outranks unknown expiry', () => {
    const st = sessionStatusLabel({ policy_ready: false, expiry_unknown: true }, intl);
    expect(st.label).toBe(en['sessions.notConfigured']);
  });
});

describe('sessionStatusLabel — 3-state readiness (D-4)', () => {
  it('renders `verifiable` as a NEUTRAL "needs verification" state, not an error', () => {
    // A pattern-null but navigable session: only the probe/differential can decide, so the
    // tile must not claim green "active" nor red "not configured".
    const st = sessionStatusLabel(
      { status: 'captured', policy_state: 'verifiable', policy_ready: false, expires_in_days: 30 },
      intl,
    );
    expect(st.status).toBe('warn');
    expect(st.label).toBe(en['sessions.needsVerification']);
  });

  it('renders `not_configured` as the red error, exactly like the legacy notConfigured', () => {
    const st = sessionStatusLabel(
      { status: 'captured', policy_state: 'not_configured', policy_ready: false },
      intl,
    );
    expect(st.status).toBe('err');
    expect(st.label).toBe(en['sessions.notConfigured']);
  });

  it('renders `ready` as active', () => {
    const st = sessionStatusLabel(
      { status: 'captured', policy_state: 'ready', policy_ready: true, expires_in_days: 30 },
      intl,
    );
    expect(st.status).toBe('ok');
  });

  it('lets a real expiry still outrank `verifiable`', () => {
    const st = sessionStatusLabel(
      { policy_state: 'verifiable', policy_ready: false, expires_in_days: -1 },
      intl,
    );
    expect(st.status).toBe('err');
    expect(st.label).toBe(en['sessions.expired']);
  });

  it('lets `verifiable` outrank expiring-soon (an unverified session is not merely expiring)', () => {
    const st = sessionStatusLabel(
      { policy_state: 'verifiable', policy_ready: false, expires_in_days: 1 },
      intl,
    );
    expect(st.status).toBe('warn');
    expect(st.label).toBe(en['sessions.needsVerification']);
  });

  it('back-compat: policy_ready===false with NO policy_state still maps to notConfigured', () => {
    const st = sessionStatusLabel({ status: 'captured', policy_ready: false }, intl);
    expect(st.status).toBe('err');
    expect(st.label).toBe(en['sessions.notConfigured']);
  });
});

const outcome: RunSessionOutcome = {
  session_key: 'sess_abc123def456',
  status: 'unknown',
  reason: 'INVALID_POLICY',
  checked_at: '2026-07-27T10:00:00Z',
  target_source: 'none',
  evidence_kind: 'none',
  remediation_id: null,
  recommended_action: 'configure',
};

function renderRow(props: Partial<React.ComponentProps<typeof SessionOutcomeRow>> = {}) {
  return render(
    <IntlProvider locale="en" messages={en as Record<string, string>}>
      <SessionOutcomeRow outcome={outcome} onAction={() => {}} {...props} />
    </IntlProvider>,
  );
}

describe('SessionOutcomeRow — human label (TD-0132)', () => {
  it('shows the key alone when the parent cannot resolve a name', () => {
    renderRow();
    expect(screen.getByText('sess_abc123def456')).toBeInTheDocument();
  });

  it('prefers a parent-resolved name and keeps the key visible underneath', () => {
    renderRow({ label: 'CQT portal — finance.lead' });
    expect(screen.getByText('CQT portal — finance.lead')).toBeInTheDocument();
    // The key stays: it is the unambiguous identifier the user quotes to support.
    expect(screen.getByText('sess_abc123def456')).toBeInTheDocument();
  });

  it('still routes the typed action, label or not', () => {
    const seen: RunSessionOutcome[] = [];
    renderRow({ label: 'anything', onAction: (o) => seen.push(o) });
    screen.getByTestId('dead-session-action-sess_abc123def456').click();
    expect(seen).toHaveLength(1);
    expect(seen[0].recommended_action).toBe('configure');
  });
});
