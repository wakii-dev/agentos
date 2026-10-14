import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider, useIntl } from 'react-intl';
import { RecordingStudioView } from './RecordingStudioView';
import { isUnknownHost } from './RecordingStudioModel';

/** R-7 (spec portal-catalog-self-service): the unknown-host CTA in Recording Studio. */
function Harness({ unknownHost, onRegisterHost }: { unknownHost: boolean; onRegisterHost: () => void }) {
  const intl = useIntl();
  const noop = vi.fn();
  return (
    <RecordingStudioView
      canvasRef={{ current: null }}
      intl={intl}
      lostOnRestart={false}
      startError={null}
      targetUrl="https://unknown.example.com/login"
      status="init"
      recognizedPortal={null}
      unknownHost={unknownHost}
      onRegisterHost={onRegisterHost}
      sessions={[]}
      sessionRef=""
      steps={[]}
      selectOverlay={{ overlay: null, dismiss: noop, pick: noop }}
      send={noop}
      scale={() => ({ x: 0, y: 0 })}
      onTargetUrlChange={noop}
      onSessionRefChange={noop}
      onStart={noop}
      onReRecord={noop}
      onStartErrorAction={noop}
      onDiscard={noop}
      onStop={noop}
    />
  );
}

function renderView(unknownHost: boolean, onRegisterHost = vi.fn()) {
  render(
    <IntlProvider locale="vi" messages={{}} onError={() => {}}>
      <Harness unknownHost={unknownHost} onRegisterHost={onRegisterHost} />
    </IntlProvider>,
  );
  return onRegisterHost;
}

describe('RecordingStudioView — R-7 unknown-host CTA', () => {
  it('shows the register CTA when the typed host is not catalogued', () => {
    renderView(true);
    expect(screen.getByTestId('unknown-host-cta')).toBeInTheDocument();
  });

  it('hides the CTA when the host is recognized (unknownHost=false)', () => {
    renderView(false);
    expect(screen.queryByTestId('unknown-host-cta')).not.toBeInTheDocument();
  });

  it('invokes onRegisterHost when the CTA is clicked', async () => {
    const user = userEvent.setup();
    const spy = renderView(true);
    await user.click(screen.getByRole('button', { name: /portal.recording.unknownHost.cta/i }));
    expect(spy).toHaveBeenCalledTimes(1);
  });
});

describe('isUnknownHost — R-7 detection uses EXACT canonical host (matches BE dedup)', () => {
  const catalog = [
    { login_url: 'https://report.frt.vn' },
    { login_url: 'https://portal.acme.vn/login' },
  ];

  it('an exact catalogued host (www-stripped) is NOT unknown', () => {
    expect(isUnknownHost('https://www.report.frt.vn/home', catalog)).toBe(false);
    expect(isUnknownHost('https://portal.acme.vn/anything', catalog)).toBe(false);
  });

  it('a SUBDOMAIN of a catalogued host IS unknown (BE would insert it as new)', () => {
    // The old fuzzy suffix match wrongly treated this as "known" → no CTA. Exact match
    // reports it as unknown, matching the BE `_canonical_host` dedup.
    expect(isUnknownHost('https://sub.report.frt.vn/login', catalog)).toBe(true);
  });

  it('a PARENT domain of a catalogued host IS unknown', () => {
    expect(isUnknownHost('https://frt.vn/login', catalog)).toBe(true);
  });

  it('an entirely different host IS unknown', () => {
    expect(isUnknownHost('https://new.example.com/login', catalog)).toBe(true);
  });

  it('an empty / invalid URL is NOT unknown (no CTA)', () => {
    expect(isUnknownHost('', catalog)).toBe(false);
    expect(isUnknownHost('not a url', catalog)).toBe(false);
  });
});
