// S2 — Steady peak (perf plan S2). Hold the DESIGN arrival rate (≈24 turns/s, derived
// from 1,250 CCU — see lib/config.js) and gate on the SLOs. The thresholds ARE the
// pass/fail gate (k6 exits non-zero if breached), so this doubles as a CI acceptance.
//
//   k6 run perf/k6/s2-steady-peak.js                 # design, 30 min
//   k6 run -e RATE=49 -e DURATION=30m perf/k6/s2-steady-peak.js   # stress (2,500 CCU)
import { USERS, DESIGN_RATE, pick, QUESTIONS, INSECURE } from './lib/config.js';
import { login, kbTurn } from './lib/kb.js';

const RATE = parseFloat(__ENV.RATE || String(DESIGN_RATE));
const DURATION = __ENV.DURATION || '30m';

export const options = {
  insecureSkipTLSVerify: INSECURE,
  scenarios: {
    steady: {
      executor: 'constant-arrival-rate',
      rate: Math.round(RATE),
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: parseInt(__ENV.PREALLOC || '150', 10),
      maxVUs: parseInt(__ENV.MAX_VUS || '600', 10),
    },
  },
  thresholds: {
    kb_full_latency: ['p(95)<8000'], // R-2: T2 full answer ≤ 8s (blended p95)
    kb_error_rate: ['rate<0.005'], // R-4: < 0.5% errors
    kb_5xx_rate: ['rate<0.001'], // R-6: ~0 503 / 5xx
    kb_busy_rate: ['rate<0.01'], // R-6: "Em đang bận" < 1%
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
