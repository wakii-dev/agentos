/**
 * F2 — TrustSignalsBanner unit coverage (backlog §6 F2).
 *
 * Renders the 4 trust cards from a fixture, verifies rerun_history filters
 * out zero-rerun rows, and that the banner is hidden when `visible` is false
 * (run status ≠ awaiting_approval) or when there are no trust signals.
 */
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import viMessages from '@/i18n/vi.json';
import { TrustSignalsBanner } from '@/components/RunDetail/TrustSignalsBanner';
import type { TrustSignals } from '@/types/agent-work';

const trust: TrustSignals = {
  summary: { input_rows: 1200, output_rows: 1180, errors: 3, amount_at_risk: 5_000_000 },
  verified_by: [
    { agent_id: 'a1', display_name: 'An Quang', duration_ms: 1200, verdict: 'ok' },
    { agent_id: 'a2', display_name: 'An Thu', duration_ms: 800, verdict: 'ok' },
  ],
  rerun_history: [
    { task_id: 'reconcile', rerun_count: 2, last_actor: 'an.tin', last_at: null },
    { task_id: 'noop', rerun_count: 0, last_actor: null, last_at: null },
  ],
};

function wrap(ui: React.ReactNode) {
  return (
    <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
      {ui}
    </IntlProvider>
  );
}

describe('TrustSignalsBanner (F2)', () => {
  it('renders all 4 trust cards from the fixture when visible', () => {
    render(wrap(<TrustSignalsBanner trust={trust} visible />));

    expect(screen.getByTestId('trust-signals-banner')).toBeInTheDocument();
    expect(screen.getByText('Số liệu tóm tắt')).toBeInTheDocument();
    // i18n key run.trust.verified_by → "Đồng đội đã xác nhận" (vi.json)
    expect(screen.getByText('Đồng đội đã xác nhận')).toBeInTheDocument();
    expect(screen.getByText('Input → Output')).toBeInTheDocument();
    expect(screen.getByText('Lịch sử rerun')).toBeInTheDocument();
  });

  it('surfaces verified agents and filters zero-rerun history rows', () => {
    render(wrap(<TrustSignalsBanner trust={trust} visible />));

    expect(screen.getByText('An Quang')).toBeInTheDocument();
    expect(screen.getByText('An Thu')).toBeInTheDocument();
    // rerun_count === 0 rows are filtered out.
    expect(screen.getByText('reconcile')).toBeInTheDocument();
    expect(screen.queryByText('noop')).not.toBeInTheDocument();
  });

  it('renders nothing when not visible (status ≠ awaiting_approval)', () => {
    render(wrap(<TrustSignalsBanner trust={trust} visible={false} />));
    expect(screen.queryByTestId('trust-signals-banner')).not.toBeInTheDocument();
  });

  it('renders nothing when there are no trust signals', () => {
    render(wrap(<TrustSignalsBanner trust={null} visible />));
    expect(screen.queryByTestId('trust-signals-banner')).not.toBeInTheDocument();
  });
});
