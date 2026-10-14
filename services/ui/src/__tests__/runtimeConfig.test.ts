import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { getApiBase, getWsBase, buildWsUrl } from '../lib/runtimeConfig';

type Cfg = { apiBase?: string; wsBase?: string } | undefined;
function setConfig(cfg: Cfg) {
  (window as unknown as { __APP_CONFIG__?: Cfg }).__APP_CONFIG__ = cfg;
}

describe('runtimeConfig', () => {
  beforeEach(() => setConfig(undefined));
  afterEach(() => setConfig(undefined));

  it('getApiBase defaults to same-origin /api when nothing is configured', () => {
    expect(getApiBase()).toBe('/api');
  });

  it('getApiBase prefers window.__APP_CONFIG__.apiBase (runtime config)', () => {
    setConfig({ apiBase: 'https://api.x.frt.vn/api' });
    expect(getApiBase()).toBe('https://api.x.frt.vn/api');
  });

  it('getWsBase falls back to the api base when wsBase is unset (same gateway)', () => {
    setConfig({ apiBase: 'https://api.x.frt.vn/api' });
    expect(getWsBase()).toBe('https://api.x.frt.vn/api');
  });

  it('getWsBase uses an explicit wsBase over the api base', () => {
    setConfig({ apiBase: 'https://api.x/api', wsBase: 'wss://ws.x/api' });
    expect(getWsBase()).toBe('wss://ws.x/api');
  });

  it('buildWsUrl with a same-origin relative base derives ws/wss from the page origin', () => {
    const expectedOrigin = location.origin.replace(/^http/, 'ws'); // http→ws, https→wss
    expect(buildWsUrl('/sessions/abc/browser?token=t'))
      .toBe(`${expectedOrigin}/api/sessions/abc/browser?token=t`);
  });

  it('buildWsUrl with an absolute https api base → wss + that host + /api prefix (NOT location.host)', () => {
    setConfig({ apiBase: 'https://api.x.frt.vn/api' });
    expect(buildWsUrl('/sessions/abc/browser'))
      .toBe('wss://api.x.frt.vn/api/sessions/abc/browser');
  });

  it('buildWsUrl with an absolute wss ws base passes the scheme + host through', () => {
    setConfig({ wsBase: 'wss://ws.x.frt.vn/api' });
    expect(buildWsUrl('/v1/agents/a/recordings/r/stream'))
      .toBe('wss://ws.x.frt.vn/api/v1/agents/a/recordings/r/stream');
  });

  it('buildWsUrl normalizes a route missing its leading slash', () => {
    setConfig({ wsBase: 'wss://ws.x/api' });
    expect(buildWsUrl('sessions/x/browser')).toBe('wss://ws.x/api/sessions/x/browser');
  });

  it('buildWsUrl handles a bare-host base (no path prefix)', () => {
    setConfig({ wsBase: 'wss://ws.x' });
    expect(buildWsUrl('/sessions/x/browser')).toBe('wss://ws.x/sessions/x/browser');
  });
});
