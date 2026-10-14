// F5 — SSO login storm (failure-injection, perf plan F5 / R-16). Unlike S1–S5 (which
// log in ONCE in setup and reuse the token), this DELIBERATELY logs in every iteration
// to stress Keycloak's token endpoint — the 25k morning login peak. Pass gate: p95
// token issue within budget and the API's JWKS cache means a protected call does NOT
// re-hit Keycloak per request (verified separately via /metrics + Keycloak logs in the
// runbook).
//
//   k6 run perf/k6/f5-login-storm.js
//   k6 run -e LOGIN_PEAK=120 -e RAMP=30s perf/k6/f5-login-storm.js
import http from 'k6/http';
import { check } from 'k6';
import { Rate, Trend } from 'k6/metrics';

import { BASE, PASSWORD, USERS, pick, INSECURE } from './lib/config.js';

const LOGIN_PEAK = parseInt(__ENV.LOGIN_PEAK || '80', 10); // logins/s at peak
const RAMP = __ENV.RAMP || '1m';

const loginLatency = new Trend('sso_login_latency', true);
const loginErrors = new Rate('sso_login_errors');

export const options = {
  insecureSkipTLSVerify: INSECURE,
  scenarios: {
    login_storm: {
      executor: 'ramping-arrival-rate',
      startRate: 5,
      timeUnit: '1s',
      preAllocatedVUs: parseInt(__ENV.PREALLOC || '100', 10),
      maxVUs: parseInt(__ENV.MAX_VUS || '600', 10),
      stages: [
        { target: LOGIN_PEAK, duration: RAMP },
        { target: LOGIN_PEAK, duration: __ENV.HOLD || '2m' },
        { target: 0, duration: '30s' },
      ],
    },
  },
  thresholds: {
    sso_login_latency: [`p(95)<${__ENV.LOGIN_P95_MS || '2000'}`], // R-16 token issue budget
    sso_login_errors: ['rate<0.01'],
  },
};

export default function () {
  const u = pick(USERS, __ITER);
  const res = http.post(`${BASE}/auth/login`,
    JSON.stringify({ username: u.user, password: PASSWORD }),
    { headers: { 'Content-Type': 'application/json' }, tags: { op: 'login' } });
  loginLatency.add(res.timings.duration);
  const ok = check(res, { 'login 200': (r) => r.status === 200 });
  loginErrors.add(!ok);
}
