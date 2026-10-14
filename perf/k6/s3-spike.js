// S3 — Spike (perf plan S3): a policy-rollout spike is MOSTLY the SAME question, so
// cache + singleflight should collapse it to ~1 composer compute — the spike is
// absorbed by cache/singleflight/backpressure, NOT by GPU. k6 drives the load (jump to
// 3× the design rate for 2 min); the compute-dedup + cache-hit evidence is read from
// /metrics in the runbook (ai_invocations / answer-cache counters), since k6 cannot see
// server-internal counters.
//
//   k6 run perf/k6/s3-spike.js
//   k6 run -e SPIKE_MULT=3 -e SPIKE_HOLD=2m perf/k6/s3-spike.js
import { USERS, DESIGN_RATE, SPIKE_QUESTION, pick, INSECURE } from './lib/config.js';
import { login, kbTurn } from './lib/kb.js';

const BASE_RATE = Math.round(parseFloat(__ENV.SPIKE_BASE || String(DESIGN_RATE)));
const MULT = parseFloat(__ENV.SPIKE_MULT || '3'); // task: spike = 3×
const SPIKE_RATE = Math.round(BASE_RATE * MULT);
const HOLD = __ENV.SPIKE_HOLD || '2m'; // task: for 2 min

export const options = {
  insecureSkipTLSVerify: INSECURE,
  scenarios: {
    spike: {
      executor: 'ramping-arrival-rate',
      startRate: BASE_RATE,
      timeUnit: '1s',
      preAllocatedVUs: parseInt(__ENV.PREALLOC || '200', 10),
      maxVUs: parseInt(__ENV.MAX_VUS || '800', 10),
      stages: [
        { target: BASE_RATE, duration: '1m' }, // warm baseline (fills cache)
        { target: SPIKE_RATE, duration: '30s' }, // jump to 3×
        { target: SPIKE_RATE, duration: HOLD }, // hold the spike
        { target: BASE_RATE, duration: '30s' }, // recover
      ],
    },
  },
  thresholds: {
    kb_5xx_rate: ['rate<0.001'], // R-13: 0 lượt 503 under spike
    kb_busy_rate: ['rate<0.01'], // R-6: busy < 1%
  },
};

export function setup() {
  return { tokens: login(USERS) };
}

export default function (data) {
  const user = pick(USERS, __ITER);
  kbTurn(data.tokens[user.key], SPIKE_QUESTION, user.tenant); // mostly the same question
}
