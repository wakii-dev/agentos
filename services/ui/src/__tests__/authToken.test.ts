import { describe, it, expect, beforeEach } from 'vitest';
import { authToken, AUTH_TOKEN_KEY } from '@/lib/authToken';

/**
 * TD-0071a — pin the single bearer reader. The api client, SSE connector, tenant context and
 * the session surfaces all route their `localStorage.getItem('agentops.token')` read through
 * this one accessor (each keeps its own '' fallback), so behavior is unchanged.
 */
describe('authToken — single bearer accessor (TD-0071a)', () => {
  beforeEach(() => localStorage.clear());

  it('returns null when no token is stored', () => {
    expect(authToken()).toBeNull();
  });

  it('returns the stored bearer', () => {
    localStorage.setItem(AUTH_TOKEN_KEY, 'tok_abc');
    expect(authToken()).toBe('tok_abc');
  });

  it('reads the canonical `agentops.token` key', () => {
    expect(AUTH_TOKEN_KEY).toBe('agentops.token');
    localStorage.setItem('agentops.token', 'legacy');
    expect(authToken()).toBe('legacy');
  });
});
