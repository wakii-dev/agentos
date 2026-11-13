// Shared config for the enterprise-scale k6 perf scripts (perf plan S1–S5).
//
// ── Arrival-rate derivation (OQ-1 / capacity model, docs/specs/enterprise-scale-25k.html) ──
// B fixed the DESIGN point at 5% CCU = 1,250 concurrent users (chat open), STRESS at
// 10% = 2,500. Traffic is OPEN-MODEL (users do not "wait their turn"), so k6 drives an
// ARRIVAL RATE (turns/sec), not VUs. Converting CCU → turns/sec by Little's Law on the
// user cycle "server turn + think time":
//
//     per-user turn rate  r = 1 / (W_turn + Z)
//     arrival rate        λ = CCU · r
//
// with the spec's own numbers: W_turn ≈ 1.3 s (blended per-turn latency target) and
// Z ≈ 50 s (think time between turns, spec range 45–60 s) ⇒
//
//     r      = 1 / (1.3 + 50)  = 0.0195 turns/s/user
//     DESIGN λ = 1250 · r      ≈ 24.4 turns/s   (sensitivity Z=45→27, Z=60→20)
//     STRESS λ = 2500 · r      ≈ 48.7 turns/s
//
// So S2 steady design ≈ 24/s, stress ≈ 49/s. Every rate is env-overridable (tune Z/W
// after 2 weeks of real traffic, OQ-1). Rounded planning values below.
export const DESIGN_RATE = num(__ENV.DESIGN_RATE, 24); // turns/s @ 1,250 CCU
export const STRESS_RATE = num(__ENV.STRESS_RATE, 49); // turns/s @ 2,500 CCU
export const SOAK_RATE = num(__ENV.SOAK_RATE, 2); // turns/s, 4h soak (spec S4)

// Through the ingress, never a dev server (rules.md §5.8). Self-signed locally.
//
// DEFAULT = the AgentOS v3 kind ingress, which listens on 8443 (the v2 cluster keeps
// 80/443 — README "Quick start"). k6 has no `--resolve`, and the bootstrap is
// deliberately sudo-free, so /etc/hosts may have no entry; run it with a config file
// that maps the host + accepts the self-signed cert (verified 2026-10-16, 3/3 checks 200):
//
//   cat > /tmp/k6.json <<'JSON'
//   { "hosts": { "agentos.test:8443": "127.0.0.1:8443" }, "insecureSkipTLSVerify": true }
//   JSON
//   k6 run --config /tmp/k6.json perf/k6/s1-ramp.js
//
// Override BASE_URL for any other environment.
export const BASE = __ENV.BASE_URL || 'https://agentos.test:8443/api';
export const PASSWORD = __ENV.KB_PASSWORD || 'demo'; // seeded local demo realm
export const INSECURE = (__ENV.K6_INSECURE || 'true') === 'true'; // local self-signed

// Seed users per tenant (realm users; see README / infra/keycloak). Override with
// KB_USER_A / KB_USER_B to point at a staging realm.
//
// Both defaults are REAL accounts in realm `agentos` and were verified by logging in
// through the ingress (POST /api/auth/login → 200) on 2026-10-16. Tenant B is
// `admin.platform` because it is the only seeded user whose `chain` attribute is
// long_chau — which is what makes S5 a cross-TENANT fairness test rather than two
// users of one tenant. (The previous default, `finance.staff`, does not exist in this
// realm: setup() threw on every run — perf IR-5.)
export const TENANT_A = { key: 'A', tenant: 'fptshop', user: __ENV.KB_USER_A || 'finance.lead' };
export const TENANT_B = { key: 'B', tenant: 'long_chau', user: __ENV.KB_USER_B || 'admin.platform' };
export const USERS = [TENANT_A, TENANT_B];

// A small pool of policy questions that retrieve real chunks (so the composer path
// runs and the sim returns a citation-valid answer). Tune KB_QUESTIONS (JSON array) to
// your KB; the quality lane (kb_load_test.py) uses the golden file instead.
export const QUESTIONS = parseList(__ENV.KB_QUESTIONS, [
  'Nghỉ phép năm được bao nhiêu ngày?',
  'Phụ cấp ăn trưa là bao nhiêu?',
  'Chính sách làm thêm giờ quy định thế nào?',
  'Quy trình xin nghỉ không lương ra sao?',
  'Chế độ bảo hiểm cho nhân viên chính thức?',
  'Thời gian thử việc tối đa là bao lâu?',
  'Quy định về công tác phí thế nào?',
  'Thưởng Tết được tính ra sao?',
]);

// A single shared question for the spike (S3): a policy rollout spike is MOSTLY the
// same question, so cache + singleflight should absorb it (spec S3 pass gate).
export const SPIKE_QUESTION = __ENV.KB_SPIKE_QUESTION || QUESTIONS[0];

export function pick(arr, i) {
  return arr[i % arr.length];
}

function num(v, dflt) {
  const n = parseFloat(v);
  return Number.isFinite(n) && n > 0 ? n : dflt;
}

function parseList(raw, dflt) {
  if (!raw) return dflt;
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) && parsed.length ? parsed : dflt;
  } catch (_e) {
    return dflt;
  }
}
