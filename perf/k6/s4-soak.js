// S4 — Soak (perf plan S4): a steady, modest rate held for a long window to catch
// memory leaks (flat RSS), p95 drift, pool exhaustion and cache-hit convergence. The
// full soak is 4h (`-e DURATION=4h`); the LOCAL shortened run is 30 min (default) so
// the kind loop stays practical. RSS/pool/restart stability is read from kubectl +
// /metrics in the runbook (k6 only asserts the request-side SLOs stay flat).
//
//   k6 run perf/k6/s4-soak.js                 # local shortened: 30 min
//   k6 run -e DURATION=4h perf/k6/s4-soak.js  # full soak (documented)
import { USERS, SOAK_RATE, pick, QUESTIONS, INSECURE } from './lib/config.js';
import { login, kbTurn } from './lib/kb.js';

const RATE = Math.max(1, Math.round(parseFloat(__ENV.RATE || String(SOAK_RATE))));
const DURATION = __ENV.DURATION || '30m'; // local shortened; full = 4h

export const options = {
  insecureSkipTLSVerify: INSECURE,
  scenarios: {
    soak: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: parseInt(__ENV.PREALLOC || '20', 10),
      maxVUs: parseInt(__ENV.MAX_VUS || '100', 10),
    },
  },
  thresholds: {
    kb_full_latency: ['p(95)<8000'], // must not drift above the R-2 SLO over time
    kb_error_rate: ['rate<0.005'],
    kb_5xx_rate: ['rate<0.001'],
  },
};

export function setup() {
  return { tokens: login(USERS) };
}

export default function (data) {
  const user = pick(USERS, __ITER);
  const q = pick(QUESTIONS, __ITER);
  kbTurn(data.tokens[user.key], q, user.tenant);
}
