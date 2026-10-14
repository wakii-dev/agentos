// S5 — Fairness (perf plan S5 / R-5): tenant A bursts 3× while tenant B runs a steady
// baseline. The quota (R-8) must stop A from starving B: B's p95 may rise ≤ 20% vs its
// solo baseline. Two concurrent scenarios with per-tenant tags; k6 asserts an ABSOLUTE
// ceiling for B here, and the "≤20% vs baseline" check is done in the runbook by first
// running a B-only baseline (same steady rate) and comparing kb_full_latency{tenant:
// long_chau} p95.
//
//   # 1) baseline:  k6 run -e ONLY_B=1 perf/k6/s5-fairness.js
//   # 2) contended: k6 run perf/k6/s5-fairness.js   # A burst + B steady together
import { TENANT_A, TENANT_B, DESIGN_RATE, pick, QUESTIONS, INSECURE } from './lib/config.js';
import { login, kbTurn } from './lib/kb.js';

const B_RATE = Math.max(1, Math.round(parseFloat(__ENV.B_RATE || String(Math.round(DESIGN_RATE / 3)))));
const A_PEAK = Math.round(parseFloat(__ENV.A_PEAK || String(DESIGN_RATE))) * 3; // A bursts 3×
const B_P95_CEILING = parseInt(__ENV.B_P95_MS || '8000', 10); // absolute R-2 ceiling for B
const ONLY_B = __ENV.ONLY_B === '1'; // baseline run: B alone

const scenarios = {
  tenantB_steady: {
    executor: 'constant-arrival-rate',
    exec: 'steadyB',
    rate: B_RATE,
    timeUnit: '1s',
    duration: __ENV.DURATION || '6m',
    preAllocatedVUs: 40,
    maxVUs: 200,
  },
};
if (!ONLY_B) {
  scenarios.tenantA_burst = {
    executor: 'ramping-arrival-rate',
    exec: 'burstA',
    startRate: 1,
    timeUnit: '1s',
    preAllocatedVUs: 100,
    maxVUs: 500,
    stages: [
      { target: 1, duration: '1m' }, // let B settle first
      { target: A_PEAK, duration: '30s' }, // A bursts 3×
      { target: A_PEAK, duration: '3m' }, // sustained burst
      { target: 0, duration: '30s' },
    ],
  };
}

export const options = {
  insecureSkipTLSVerify: INSECURE,
  scenarios,
  thresholds: {
    // Fairness gate: tenant B stays within the SLO even while A bursts (R-5).
    'kb_full_latency{tenant:long_chau}': [`p(95)<${B_P95_CEILING}`],
    'kb_error_rate{tenant:long_chau}': ['rate<0.005'],
  },
};

export function setup() {
  return { tokens: login([TENANT_A, TENANT_B]) };
}

export function steadyB(data) {
  kbTurn(data.tokens[TENANT_B.key], pick(QUESTIONS, __ITER), TENANT_B.tenant);
}

export function burstA(data) {
  kbTurn(data.tokens[TENANT_A.key], pick(QUESTIONS, __ITER), TENANT_A.tenant);
}
