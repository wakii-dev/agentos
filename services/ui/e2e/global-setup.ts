import { mkdirSync } from 'node:fs';
import { setDefaultResultOrder } from 'node:dns';

const BASE_URL = process.env.E2E_BASE_URL || 'https://agentops.test';

export default async function globalSetup() {
  mkdirSync('e2e/.auth', { recursive: true });

  // Allow self-signed certs for local kind cluster
  process.env.NODE_TLS_REJECT_UNAUTHORIZED = '0';

  // Force IPv4 first (kind binds to 0.0.0.0, not [::1])
  setDefaultResultOrder('ipv4first');

  try {
    const res = await fetch(`${BASE_URL}/api/healthz`, {
      signal: AbortSignal.timeout(10_000),
    });
    if (!res.ok) throw new Error(`Health check returned ${res.status}`);
  } catch (e: any) {
    throw new Error(
      `Cluster not reachable at ${BASE_URL}/api/healthz — ${e.message}\n` +
      'Ensure kind cluster is running: kubectl get pods -n ho-agentops'
    );
  }
}
