/**
 * Unit coverage for the minimal user-agent parser (src/lib/userAgentParser.ts).
 *
 * The parser is a tiny heuristic used to render a one-line "Chrome 120 · macOS"
 * description in the audit timeline. These tests exercise every BROWSER_RULES /
 * OS_RULES branch (order-sensitive: Edge before Chrome, Opera before Chrome,
 * Version/Safari before bare Safari), plus the null-returning early exits and
 * the "Unknown" fallbacks.
 */
import { describe, it, expect } from 'vitest';
import { parseUserAgent } from '@/lib/userAgentParser';

describe('parseUserAgent — null / empty guards', () => {
  it('returns null for null, undefined, and non-string input', () => {
    expect(parseUserAgent(null)).toBeNull();
    expect(parseUserAgent(undefined)).toBeNull();
    // @ts-expect-error — deliberately exercising the typeof guard with a non-string
    expect(parseUserAgent(42)).toBeNull();
  });

  it('returns null for empty / whitespace-only strings', () => {
    expect(parseUserAgent('')).toBeNull();
    expect(parseUserAgent('   ')).toBeNull();
    expect(parseUserAgent('\t\n ')).toBeNull();
  });

  it('returns null when neither a browser nor an OS can be recognised', () => {
    expect(parseUserAgent('totally-not-a-ua')).toBeNull();
    expect(parseUserAgent('curl/8.1.2')).toBeNull();
  });
});

describe('parseUserAgent — browser detection (order matters)', () => {
  it('detects Edge BEFORE Chrome (Edg/ token wins)', () => {
    const ua =
      'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0';
    const r = parseUserAgent(ua);
    expect(r?.browser).toBe('Edge 120');
    expect(r?.os).toBe('Windows 10/11');
  });

  it('detects Opera (OPR/) BEFORE Chrome', () => {
    const ua =
      'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/119.0.0.0 Safari/537.36 OPR/105.0.0.0';
    expect(parseUserAgent(ua)?.browser).toBe('Opera 105');
  });

  it('detects Firefox', () => {
    const ua = 'Mozilla/5.0 (X11; Linux x86_64; rv:121.0) Gecko/20100101 Firefox/121.0';
    const r = parseUserAgent(ua);
    expect(r?.browser).toBe('Firefox 121');
    expect(r?.os).toBe('Linux');
  });

  it('detects plain Chrome when no Edge/Opera token is present', () => {
    const ua =
      'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36';
    const r = parseUserAgent(ua);
    expect(r?.browser).toBe('Chrome 120');
    expect(r?.os).toBe('macOS 10.15');
  });

  it('detects Safari via the Version/<n>...Safari rule', () => {
    const ua =
      'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15';
    expect(parseUserAgent(ua)?.browser).toBe('Safari 17');
  });

  it('falls back to the bare Safari/<n> rule when there is no Version token', () => {
    const ua = 'Mozilla/5.0 (compatible) AppleWebKit/605.1 Safari/605';
    expect(parseUserAgent(ua)?.browser).toBe('Safari 605');
  });
});

describe('parseUserAgent — OS detection (order matters)', () => {
  it.each([
    ['Windows NT 10.0', 'Windows 10/11'],
    ['Windows NT 6.3', 'Windows 8.1'],
    ['Windows NT 6.1', 'Windows 7/8'],
    ['Windows NT 6.2', 'Windows 7/8'],
    ['Windows NT 5.1', 'Windows 5.1'],
  ])('maps Windows token "%s" → "%s"', (token, expected) => {
    const ua = `Mozilla/5.0 (${token}; Win64) Firefox/100.0`;
    expect(parseUserAgent(ua)?.os).toBe(expected);
  });

  it('maps "Mac OS X 13_4" → "macOS 13.4" (underscore replaced with dot)', () => {
    const ua = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 13_4) Firefox/120.0';
    expect(parseUserAgent(ua)?.os).toBe('macOS 13.4');
  });

  it('falls back to bare "macOS" for a Macintosh UA without a version', () => {
    const ua = 'Mozilla/5.0 (Macintosh) Firefox/100.0';
    expect(parseUserAgent(ua)?.os).toBe('macOS');
  });

  it('maps Android', () => {
    const ua =
      'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36';
    // Android rule comes before the Linux rule in OS_RULES.
    expect(parseUserAgent(ua)?.os).toBe('Android 14');
  });

  it('maps iPhone OS', () => {
    const ua =
      'Mozilla/5.0 (iPhone; CPU iPhone OS 17_1 like Mac OS X) AppleWebKit/605.1.15 Version/17.1 Mobile/15E148 Safari/604.1';
    // iPhone OS rule precedes the "Mac OS X" rule.
    expect(parseUserAgent(ua)?.os).toBe('iOS 17');
  });

  it('maps iPad → iPadOS', () => {
    const ua =
      'Mozilla/5.0 (iPad; CPU OS 16_5 like Mac OS X) AppleWebKit/605.1.15 Version/16.5 Mobile/15E148 Safari/604.1';
    expect(parseUserAgent(ua)?.os).toBe('iPadOS 16');
  });
});

describe('parseUserAgent — Unknown fallbacks', () => {
  it('keeps os="Unknown" when a browser matches but no OS rule does', () => {
    const r = parseUserAgent('Firefox/121.0 on some-exotic-os');
    expect(r).not.toBeNull();
    expect(r?.browser).toBe('Firefox 121');
    expect(r?.os).toBe('Unknown');
  });

  it('keeps browser="Unknown" when an OS matches but no browser rule does', () => {
    const r = parseUserAgent('Some bot crawler (Windows NT 10.0)');
    expect(r).not.toBeNull();
    expect(r?.browser).toBe('Unknown');
    expect(r?.os).toBe('Windows 10/11');
  });

  it('trims the raw field and returns the cleaned input', () => {
    const r = parseUserAgent('   Firefox/121.0   ');
    expect(r?.raw).toBe('Firefox/121.0');
  });
});
