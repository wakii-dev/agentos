// Shared KB-chat request + metrics for the k6 perf scripts.
//
// k6's native http is NOT streaming-native (no per-event callback), so we use the
// FULL-RESPONSE approach: http.post to /kb/chat blocks until the SSE stream closes
// (the API ends the stream after the `done` frame), giving TOTAL latency + the final
// verdict. That covers R-2 (p95 full answer), R-4 (error rate) and R-6 (busy/503).
// TIME-TO-FIRST-TOKEN (R-1) is NOT observable this way — it is measured by the
// closed-loop quality lane `services/runtime/ai/eval/kb_load_test.py` (first-frame
// stopwatch). This is the two-layer split the spec's Verification section documents.
// (A true per-event timing in k6 needs the xk6-sse extension + a custom binary, which
// would break `k6 inspect` on the vanilla binary — intentionally avoided.)
import http from 'k6/http';
import { check } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

import { BASE, PASSWORD } from './config.js';

// ── SLO metrics (tagged by tenant so S5 fairness compares A vs B) ──
export const kbLatency = new Trend('kb_full_latency', true); // ms, full answer (R-2)
export const kbErrorRate = new Rate('kb_error_rate'); // non-2xx or stream error (R-4)
export const kb5xxRate = new Rate('kb_5xx_rate'); // 5xx incl. 503 (R-6: want ~0)
export const kbBusyRate = new Rate('kb_busy_rate'); // "Em đang bận" backpressure (R-6)
export const kbVerifyFailed = new Counter('kb_verify_failed'); // answers discarded by verifier
export const kbVerdicts = new Counter('kb_verdicts'); // by verdict label

// Backpressure copy marker (E1-bp owns the exact persona string; detect tolerantly).
const BUSY_MARKER = __ENV.KB_BUSY_MARKER || 'bận';

// Log in each configured user once (call from setup()); returns {userKey: token}.
export function login(users) {
  const tokens = {};
  for (const u of users) {
    const res = http.post(`${BASE}/auth/login`,
      JSON.stringify({ username: u.user, password: PASSWORD }),
      { headers: { 'Content-Type': 'application/json' }, tags: { op: 'login' } });
    const ok = check(res, { [`login ${u.user} 200`]: (r) => r.status === 200 });
    if (!ok) throw new Error(`login failed for ${u.user}: HTTP ${res.status}`);
    const body = res.json();
    tokens[u.key] = body.access_token || body.token;
  }
  return tokens;
}

// Parse the LAST `done` (or `error`) frame out of a buffered SSE body.
export function parseDone(body) {
  if (!body) return null;
  const lines = String(body).split('\n');
  let event = '';
  let done = null;
  for (const raw of lines) {
    const line = raw.replace(/\r$/, '');
    if (line === '') { event = ''; continue; }
    if (line.startsWith('event:')) { event = line.slice(6).trim(); continue; }
    if (line.startsWith('data:') && (event === 'done' || event === 'error')) {
      try { done = { event, data: JSON.parse(line.slice(5).trim()) }; } catch (_e) { /* keep */ }
    }
  }
  return done;
}

// One stateless KB turn. Records SLO metrics tagged by tenant and returns the response.
export function kbTurn(token, message, tenant) {
  const tags = { tenant };
  const res = http.post(`${BASE}/kb/chat`,
    JSON.stringify({ message }),
    {
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      tags,
      timeout: __ENV.KB_TIMEOUT || '120s',
    });

  kbLatency.add(res.timings.duration, tags);
  const transportOk = res.status === 200;
  kb5xxRate.add(res.status >= 500, tags);

  let streamErr = false;
  let busy = false;
  if (transportOk) {
    const frame = parseDone(res.body);
    if (frame && frame.event === 'done') {
      const verdict = (frame.data && frame.data.verdict) || 'none';
      kbVerdicts.add(1, { verdict });
      if (verdict === 'verify_failed') kbVerifyFailed.add(1);
      const reply = (frame.data && frame.data.reply) || '';
      busy = reply.indexOf(BUSY_MARKER) !== -1;
    } else {
      streamErr = true; // 200 but no done frame = a broken stream
    }
    kbBusyRate.add(busy, tags);
  }
  // An error is a 5xx/transport failure or a 200 that never produced a done frame,
  // but NOT a polite "busy" (that is a product response, R-4 excludes it).
  kbErrorRate.add((!transportOk || streamErr) && !busy, tags);
  return res;
}
