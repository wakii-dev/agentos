import { describe, it, expect } from 'vitest';
import { canonicalHost } from './portalHost';

/** Single FE mirror of BE `_canonical_host` — these must match the backend rule exactly
 *  (services/tests/test_portal_catalog_api.py exercises the BE side). */
describe('canonicalHost — mirrors BE _canonical_host', () => {
  it('lowercases the host', () => {
    expect(canonicalHost('https://Portal.ACME.vn/login')).toBe('portal.acme.vn');
  });

  it('strips a single leading www. prefix', () => {
    expect(canonicalHost('https://www.report.frt.vn/home')).toBe('report.frt.vn');
  });

  it('keeps every non-www subdomain distinct (hcm.x.vn ≠ x.vn)', () => {
    expect(canonicalHost('https://hcm.x.vn/login')).toBe('hcm.x.vn');
    expect(canonicalHost('https://x.vn/login')).toBe('x.vn');
  });

  it('strips leading and trailing dots (trailing-dot FQDN)', () => {
    expect(canonicalHost('https://acme.vn./login')).toBe('acme.vn');
  });

  it('ignores scheme/path/port differences (host only)', () => {
    expect(canonicalHost('https://portal.acme.vn:443/x?y=1')).toBe('portal.acme.vn');
  });

  it('returns empty string for an invalid / host-less URL', () => {
    expect(canonicalHost('not a url')).toBe('');
    expect(canonicalHost('')).toBe('');
  });
});
