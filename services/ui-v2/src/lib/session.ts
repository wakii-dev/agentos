/**
 * Phiên đăng nhập local (Phase 1 auth, spec company-live-map R-1).
 * Mọi call /auth/* đi qua đây — page/component không fetch trực tiếp.
 * Cookie `agentos_session` là httpOnly + SameSite=Strict; FE chỉ cần
 * `credentials: "include"` (same-origin qua Vite proxy `/api` → api).
 * Bất kỳ call nào 401 coi như hết phiên → trả null, App render Login.
 */

export type Me = { email: string; role: string };

const API_BASE = "/api";

async function parseMe(res: Response): Promise<Me | null> {
  if (res.status === 401) return null;
  if (!res.ok) throw new Error(`auth/me ${res.status}`);
  const body = (await res.json()) as Me;
  return body;
}

/** Hỏi phiên hiện tại. null = chưa đăng nhập / phiên hết hạn (7 ngày tuyệt đối). */
export async function fetchMe(): Promise<Me | null> {
  const res = await fetch(`${API_BASE}/auth/me`, { credentials: "include" });
  return parseMe(res);
}

export async function login(email: string, password: string): Promise<Me> {
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) throw new Error(res.status === 429 ? "rate_limited" : "bad_credentials");
  const body = (await res.json()) as { user: Me };
  return body.user;
}

export async function logout(): Promise<void> {
  await fetch(`${API_BASE}/auth/logout`, { method: "POST", credentials: "include" });
}
