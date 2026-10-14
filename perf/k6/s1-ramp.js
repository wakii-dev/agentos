// S1 — Ramp to saturation (perf plan S1). Open-model ramping-arrival-rate from a low
// rate up to beyond the stress point, to find the platform knee (first stage whose
// p95 > 2× baseline OR error rate > 1%). Deliberately NO abortOnFail: we want the full
// ramp so the knee is visible in the per-stage output + /metrics (inflight, rejects).
//
// Run (through the ingress, with llm-sim as the LLM tier):
//   k6 run perf/k6/s1-ramp.js
//   k6 run -e S1_MAX_RATE=80 -e S1_RAMP_MIN=12 perf/k6/s1-ramp.js
import { USERS, pick, QUESTIONS, INSECURE } from './lib/config.js';
import { login, kbTurn } from './lib/kb.js';

const MAX_RATE = parseInt(__ENV.S1_MAX_RATE || '60', 10); // turns/s at the top of ramp
const RAMP_MIN = parseInt(__ENV.S1_RAMP_MIN || '10', 10); // minutes to ramp up

export const options = {
  insecureSkipTLSVerify: INSECURE,
  scenarios: {
    ramp: {
      executor: 'ramping-arrival-rate',
      startRate: 1,
      timeUnit: '1s',
      preAllocatedVUs: parseInt(__ENV.S1_PREALLOC || '120', 10),
      maxVUs: parseInt(__ENV.S1_MAX_VUS || '500', 10),
      stages: [
        { target: 1, duration: '30s' }, // warm (baseline reference)
        { target: MAX_RATE, duration: `${RAMP_MIN}m` }, // ramp to saturation
        { target: MAX_RATE, duration: '1m' }, // hold at the top
        { target: 0, duration: '30s' }, // ramp down
      ],
    },
  },
  // Informational only — S1's purpose is to FIND the knee, not pass/fail at it.
  thresholds: {
    kb_full_latency: ['p(95)<60000'],
    kb_error_rate: ['rate<0.5'],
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
