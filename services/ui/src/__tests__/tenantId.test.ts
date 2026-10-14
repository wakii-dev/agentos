import { describe, it, expect, afterEach, vi } from 'vitest';
import { tenantId } from '@/lib/telemetry';

/**
 * TD-0071b — pin the single telemetry tenant-id resolver used by the `run.trigger`
 * (useRunNewStart) and `page.view` (App) spans, and by `readConfig`. `VITE_TENANT_ID`
 * with a `default` fallback — the exact resolution those spans previously inlined.
 */
describe('tenantId — single telemetry tenant resolver (TD-0071b)', () => {
  afterEach(() => vi.unstubAllEnvs());

  it('falls back to "default" when VITE_TENANT_ID is unset/empty', () => {
    vi.stubEnv('VITE_TENANT_ID', '');
    expect(tenantId()).toBe('default');
  });

  it('returns the configured VITE_TENANT_ID', () => {
    vi.stubEnv('VITE_TENANT_ID', 'acme');
    expect(tenantId()).toBe('acme');
  });
});
