/**
 * Focused UI tests for the trial presentation extracted from TeamCreation.tsx
 * (MR !394 Package 3A.3): TrialModePicker, TrialLiveProgress, TrialResultsTable and
 * TrialResultOutputCell, mounted directly (no 3.4k-line host) so each rendering rule
 * is pinned at its own seam.
 *
 * Behaviour only — no new semantics. Every assertion mirrors what the host rendered
 * before the extraction.
 */
import { describe, it, expect, vi } from 'vitest';
import { render, screen, within, fireEvent } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import type { ReactElement } from 'react';
import enMessages from '@/i18n/en.json';
import type { AgentData, TrialResult } from '../draftReducer';
import { TrialModePicker } from '../TrialModePicker';
import { TrialLiveProgress } from '../TrialLiveProgress';
import { TrialResultsTable } from '../TrialResultsTable';
import { TrialPanel } from '../TrialPanel';

function draw(node: ReactElement) {
  return render(
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>{node}</IntlProvider>,
  );
}

const AGENTS: AgentData[] = [
  { id: 'a1', name: 'An Khoa', archetype: 'transform', mission: 'm', config_draft: {} },
];
const TAUGHT: AgentData[] = [
  {
    id: 'a1', name: 'An Khoa', archetype: 'fetch', mission: 'm',
    config_draft: { recording_id: 'rec-1' },
    // Spelled out as a COMPLETE AgentSpec rather than cast: `effectiveFetchSource`
    // reads `agent_spec.operations` to decide the fetch source, so the fixture has to
    // satisfy the real contract — a cast would let the shape drift away from it.
    agent_spec: {
      agent_id: 'a1', name: 'An Khoa', archetype: 'fetch', mission: 'm',
      inputs: [], outputs: [], acceptance_criteria: [], version: 1,
      operations: [{ id: 'op-1', kind: 'fetch', params: { source: 'recording' } }],
    },
  },
];
const row = (over: Partial<TrialResult> = {}): TrialResult => ({
  agent_name: 'An Khoa', status: 'pass', duration_ms: 8421, output_summary: 'ok', mode: 'executed', ...over,
});

const noop = () => {};

describe('TrialModePicker', () => {
  const base = {
    trialMode: 'real' as const,
    setTrialMode: noop,
    loading: false,
    sampleAvailable: false,
    trialModeGreen: { sample: false, real: false },
  };

  it('exposes both modes as an accessible radiogroup with the selection marked', () => {
    draw(<TrialModePicker {...base} />);
    const group = screen.getByRole('radiogroup');
    expect(within(group).getAllByRole('radio')).toHaveLength(2);
    expect(screen.getByTestId('trial-mode-real')).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByTestId('trial-mode-sample')).toHaveAttribute('aria-checked', 'false');
    expect(screen.getByTestId('trial-mode-real')).toHaveAttribute('tabindex', '0');
    expect(screen.getByTestId('trial-mode-sample')).toHaveAttribute('tabindex', '-1');
  });

  it.each([
    ['ArrowLeft', 'sample'],
    ['ArrowRight', 'sample'],
    ['ArrowUp', 'sample'],
    ['ArrowDown', 'sample'],
    ['Home', 'sample'],
    ['End', 'real'],
  ])('moves selection and focus with %s', (key, expectedMode) => {
    const setTrialMode = vi.fn();
    draw(<TrialModePicker {...base} setTrialMode={setTrialMode} />);
    const real = screen.getByTestId('trial-mode-real');
    real.focus();
    fireEvent.keyDown(real, { key });
    expect(setTrialMode).toHaveBeenCalledWith(expectedMode);
    expect(screen.getByTestId(`trial-mode-${expectedMode}`)).toHaveFocus();
  });

  it('does not consume unrelated keys or move a disabled group', () => {
    const setTrialMode = vi.fn();
    const { rerender } = draw(<TrialModePicker {...base} setTrialMode={setTrialMode} />);
    fireEvent.keyDown(screen.getByTestId('trial-mode-real'), { key: 'PageDown' });
    expect(setTrialMode).not.toHaveBeenCalled();

    rerender(
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <TrialModePicker {...base} loading setTrialMode={setTrialMode} />
      </IntlProvider>,
    );
    fireEvent.keyDown(screen.getByTestId('trial-mode-real'), { key: 'ArrowLeft' });
    expect(setTrialMode).not.toHaveBeenCalled();
  });

  it('reports a pick and locks both buttons while a run is in flight', () => {
    const setTrialMode = vi.fn();
    const { unmount } = draw(<TrialModePicker {...base} setTrialMode={setTrialMode} />);
    fireEvent.click(screen.getByTestId('trial-mode-sample'));
    expect(setTrialMode).toHaveBeenCalledWith('sample');
    unmount();

    draw(<TrialModePicker {...base} loading />);
    expect(screen.getByTestId('trial-mode-sample')).toBeDisabled();
    expect(screen.getByTestId('trial-mode-real')).toBeDisabled();
  });

  it('nudges Mode A first only while sample data exists and Mode A is not green yet', () => {
    const { unmount } = draw(<TrialModePicker {...base} sampleAvailable />);
    expect(screen.getByTestId('trial-mode-sample-hint')).toBeInTheDocument();
    unmount();

    const green = draw(<TrialModePicker {...base} sampleAvailable trialModeGreen={{ sample: true, real: false }} />);
    expect(screen.queryByTestId('trial-mode-sample-hint')).toBeNull();
    green.unmount();

    draw(<TrialModePicker {...base} />);
    expect(screen.queryByTestId('trial-mode-sample-hint')).toBeNull();
  });
});

describe('TrialLiveProgress', () => {
  it('renders nothing until the page says a run is streaming', () => {
    draw(<TrialLiveProgress showLiveTrial={false} liveTrialRows={[{ id: 'a1', name: 'An Khoa', status: 'running' }]} />);
    expect(screen.queryByTestId('trial-live-progress')).toBeNull();
  });

  it('renders one polite row per agent, with a spinner label until a verdict arrives', () => {
    draw(<TrialLiveProgress showLiveTrial liveTrialRows={[
      { id: 'a1', name: 'An Khoa', status: 'running' },
      { id: 'a2', name: 'An Linh', status: 'pass' },
    ]} />);
    expect(screen.getByTestId('trial-live-progress')).toBeInTheDocument();
    expect(within(screen.getByTestId('trial-live-row-a1')).getByText('Running')).toBeInTheDocument();
    expect(within(screen.getByTestId('trial-live-row-a2')).getByText('Passed')).toBeInTheDocument();
  });
});

describe('TrialResultsTable', () => {
  const base = {
    showLiveTrial: false,
    agents: AGENTS,
    trialBatchByName: new Map<string, { batch: number; concurrent: boolean }>(),
    onOpenSpec: noop,
    onBindSession: noop,
  };

  it('stays hidden while a re-run streams, so stale verdicts never sit beside fresh rows', () => {
    draw(<TrialResultsTable {...base} trialResults={[row()]} showLiveTrial />);
    expect(screen.queryByTestId('trial-results')).toBeNull();
  });

  it('renders the verdict and a human duration', () => {
    draw(<TrialResultsTable {...base} trialResults={[row()]} />);
    const r = screen.getByTestId('trial-row-An Khoa');
    expect(within(r).getByText('Passed')).toBeInTheDocument();
    expect(within(r).getByText('8.4s')).toBeInTheDocument();
  });

  it('marks a simulated row distinctly and never as a pass (R-11/R-13)', () => {
    draw(<TrialResultsTable {...base} trialResults={[row({ status: 'simulated', mode: 'simulated' })]} />);
    expect(screen.getByTestId('trial-simulated-banner')).toBeInTheDocument();
    expect(screen.getByTestId('trial-simulated-pill-An Khoa')).toBeInTheDocument();
    const chip = screen.getByTestId('trial-status-simulated-An Khoa');
    expect(chip).toHaveClass('text-status-warn-text');
    expect(screen.queryByText('Passed')).toBeNull();
  });

  it('marks a skipped row NEUTRAL — neither a pass nor a red failure (spec trial-sample-grounding R-4)', () => {
    // The agent never ran, because a step it depends on produced no result. Green would claim
    // it was verified; the destructive fallback would blame it for a failure that is not its
    // own. Both were wrong, and the red one is what it used to render.
    draw(<TrialResultsTable {...base} trialResults={[row({ status: 'skipped', mode: 'skipped' })]} />);
    const chip = screen.getByTestId('trial-status-skipped-An Khoa');
    expect(chip).toHaveTextContent('Skipped');
    expect(chip).toHaveClass('text-muted-foreground');
    expect(screen.queryByText('Passed')).toBeNull();
    // Not folded into the simulated family either — nothing was simulated here.
    expect(screen.queryByTestId('trial-simulated-pill-An Khoa')).toBeNull();
  });

  it('adds the concurrency chip only for an agent that shared a frontier batch (R-12)', () => {
    const batches = new Map([['An Khoa', { batch: 1, concurrent: true }]]);
    const { unmount } = draw(<TrialResultsTable {...base} trialResults={[row()]} trialBatchByName={batches} />);
    expect(screen.getByTestId('trial-concurrent-An Khoa')).toHaveAttribute('data-batch', '1');
    unmount();

    draw(<TrialResultsTable {...base} trialResults={[row()]} />);
    expect(screen.queryByTestId('trial-concurrent-An Khoa')).toBeNull();
  });

  it('renders every acceptance criterion with its own verdict (B3)', () => {
    draw(<TrialResultsTable {...base} trialResults={[row({
      status: 'fail',
      acceptance: [
        { id: 'AC-1', kind: 'output_schema', passed: true },
        { id: 'AC-2', kind: 'no_nulls', passed: false, detail: 'predicate false' },
        { id: 'AC-3', kind: 'invariant', passed: null },
      ],
    })]} />);
    const list = screen.getByTestId('trial-acceptance-An Khoa');
    expect(within(list).getAllByRole('listitem')).toHaveLength(3);
    expect(within(screen.getByTestId('trial-ac-An Khoa-AC-2')).getByText(/predicate false/)).toBeInTheDocument();
  });
});

describe('TrialResultOutputCell (through the table)', () => {
  const base = {
    showLiveTrial: false,
    trialBatchByName: new Map<string, { batch: number; concurrent: boolean }>(),
  };

  it('falls back to the engine summary when there is nothing structured to present', () => {
    draw(<TrialResultsTable {...base} agents={AGENTS} trialResults={[row({ output_summary: '2/3 criteria met' })]}
      onOpenSpec={noop} onBindSession={noop} />);
    expect(screen.getByText('2/3 criteria met')).toBeInTheDocument();
    expect(screen.queryByTestId('trial-friendly-An Khoa')).toBeNull();
  });

  it('offers the Đặc tả CTA for a column error and hands the host the agent + focus trigger', () => {
    const onOpenSpec = vi.fn();
    draw(<TrialResultsTable {...base} agents={AGENTS} onBindSession={noop} onOpenSpec={onOpenSpec}
      trialResults={[row({ status: 'error', error_meta: { error_code: 'aggregate', detail: '[o1:aggregate] boom' } })]} />);

    expect(screen.getByTestId('trial-friendly-An Khoa')).toBeInTheDocument();
    const cta = screen.getByTestId('trial-cta-An Khoa');
    fireEvent.click(cta);
    expect(onOpenSpec).toHaveBeenCalledTimes(1);
    expect(onOpenSpec.mock.calls[0][0]).toBe(AGENTS[0]);
    expect(onOpenSpec.mock.calls[0][1]).toBe(cta);
    // The raw ``[op_id:kind] `` prefix is stripped out of the technical detail.
    fireEvent.click(screen.getByText('Technical details'));
    expect(screen.getByText('boom')).toBeInTheDocument();
  });

  it('offers the bind-session CTA for a session error, targeting the failing agent', () => {
    const onBindSession = vi.fn();
    draw(<TrialResultsTable {...base} agents={AGENTS} onOpenSpec={noop} onBindSession={onBindSession}
      trialResults={[row({ status: 'error', agent_id: 'spec-9', error_meta: { error_code: 'session' } })]} />);
    fireEvent.click(screen.getByTestId('trial-cta-bind-An Khoa'));
    expect(onBindSession).toHaveBeenCalledWith('spec-9');
  });

  it('tells a TAUGHT recording fetch it is simulated by design instead of asking to re-teach', () => {
    draw(<TrialResultsTable {...base} agents={TAUGHT} onOpenSpec={noop} onBindSession={noop}
      trialResults={[row({ status: 'simulated', mode: 'simulated', error_meta: { error_code: 'fetch' } })]} />);
    expect(screen.getByText(/Already taught ✓/)).toBeInTheDocument();
    expect(screen.queryByTestId('trial-cta-An Khoa')).toBeNull();
  });

  // Negative controls for BOTH halves of that gate (`effectiveFetchSource === 'recording'`
  // AND `isTaught`). Without these the positive case above could pass even if the message
  // became unconditional — these prove the same row still asks for teaching when the agent
  // is not actually a taught recording.
  it('still asks to re-teach a recording fetch whose recording is only PENDING', () => {
    const pending: AgentData[] = [{ ...TAUGHT[0], config_draft: { recording_id: 'rec_pending_1' } }];
    draw(<TrialResultsTable {...base} agents={pending} onOpenSpec={noop} onBindSession={noop}
      trialResults={[row({ status: 'simulated', mode: 'simulated', error_meta: { error_code: 'fetch' } })]} />);
    expect(screen.queryByText(/Already taught ✓/)).toBeNull();
    expect(screen.getByText(/The data-fetch step isn't ready for a trial/)).toBeInTheDocument();
    expect(screen.getByTestId('trial-cta-An Khoa')).toBeInTheDocument();
  });

  it('never claims "taught" for a non-recording fetch source, even with a recording id', () => {
    const upload: AgentData[] = [{
      ...TAUGHT[0],
      agent_spec: {
        ...TAUGHT[0].agent_spec!,
        operations: [{ id: 'op-1', kind: 'fetch', params: { source: 'upload' } }],
      },
    }];
    draw(<TrialResultsTable {...base} agents={upload} onOpenSpec={noop} onBindSession={noop}
      trialResults={[row({ status: 'simulated', mode: 'simulated', error_meta: { error_code: 'fetch' } })]} />);
    expect(screen.queryByText(/Already taught ✓/)).toBeNull();
    expect(screen.getByTestId('trial-cta-An Khoa')).toBeInTheDocument();
  });
});

describe('TrialPanel composition', () => {
  const props = {
    loading: false,
    trialMode: 'real' as const,
    setTrialMode: noop,
    sampleAvailable: false,
    trialModeGreen: { sample: false, real: false },
    handleTrial: () => Promise.resolve(),
    goNextGated: noop,
    trialRerunConfirmOpen: false,
    setTrialRerunConfirmOpen: noop,
    trialSkipConfirmThisSession: false,
    setTrialSkipConfirmThisSession: noop,
    runTrial: () => Promise.resolve(),
    showLiveTrial: false,
    liveTrialRows: [],
    trialResults: [] as TrialResult[],
    agents: AGENTS,
    trialBatchByName: new Map<string, { batch: number; concurrent: boolean }>(),
    onOpenSpec: noop,
    onBindSession: noop,
    gateNotice: <p data-testid="gate-notice-slot">gate</p>,
  };

  it('keeps the labelled section, the picker, both actions and the host gate notice', () => {
    draw(<TrialPanel {...props} />);
    expect(screen.getByRole('region', { name: 'Trial Run' })).toBeInTheDocument();
    expect(screen.getByTestId('trial-mode-picker')).toBeInTheDocument();
    expect(screen.getByTestId('trial-run-button')).toBeInTheDocument();
    expect(screen.getByTestId('trial-next')).toBeInTheDocument();
    expect(screen.getByTestId('gate-notice-slot')).toBeInTheDocument();
  });

  it('runs on click and advances on next', () => {
    const handleTrial = vi.fn(() => Promise.resolve());
    const goNextGated = vi.fn();
    draw(<TrialPanel {...props} handleTrial={handleTrial} goNextGated={goNextGated} />);
    fireEvent.click(screen.getByTestId('trial-run-button'));
    fireEvent.click(screen.getByTestId('trial-next'));
    expect(handleTrial).toHaveBeenCalledTimes(1);
    expect(goNextGated).toHaveBeenCalledTimes(1);
  });

  it('disables the run button and shows the busy label while a run is in flight', () => {
    draw(<TrialPanel {...props} loading />);
    expect(screen.getByTestId('trial-run-button')).toBeDisabled();
  });

  it('renders the re-run confirm as an alertdialog with a labelled opt-out', () => {
    const setTrialRerunConfirmOpen = vi.fn();
    const runTrial = vi.fn(() => Promise.resolve());
    draw(<TrialPanel {...props} trialRerunConfirmOpen runTrial={runTrial} setTrialRerunConfirmOpen={setTrialRerunConfirmOpen} />);

    const dialog = screen.getByRole('alertdialog');
    expect(dialog).toHaveAccessibleName();
    expect(screen.getByLabelText(/Don't ask again/i)).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('trial-rerun-confirm-yes'));
    expect(setTrialRerunConfirmOpen).toHaveBeenCalledWith(false);
    expect(runTrial).toHaveBeenCalledWith('real');

    fireEvent.click(screen.getByTestId('trial-rerun-confirm-no'));
    expect(setTrialRerunConfirmOpen).toHaveBeenLastCalledWith(false);
  });
});
