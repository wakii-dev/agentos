/**
 * Portal session gate (spec R-33 "Portal entry"): only a signed-in portal user sees the app.
 *
 *   boot ──► GET /bff/auth/session (same origin, session cookie)
 *              ├─ 200 { authenticated: true } ──────────► render the app
 *              └─ anything else (200 false · 4xx · 5xx ·  ──► location.replace("/login?next=<this page>")
 *                 network · timeout · not JSON)
 *
 * Source contract (both sides read, G4.1.4): services/bff/src/authRoutes.ts `GET /auth/session` answers
 * `200 {authenticated:false}` without a session, `200 {authenticated:true, user}` with one, and 5xx when its
 * own store fails. Every answer except `authenticated === true` goes to the login: the gate fails closed.
 * The portal login (services/ui-v2/src/pages/Login.tsx) returns to `next` after a password or SSO sign-in;
 * the BFF accepts only an internal path there (services/bff/src/oidc.ts::safeNextPath).
 * Live Mode then reads /bff/api/* with the same cookie (liveAdapter.ts); this gate adds no second path.
 * A 401 from any of those reads mid-session (the cookie expired) takes the same way out: `redirectToLogin`.
 *
 * Dev bypass: `npm run dev` (and the e2e lane on it) has no BFF. main.tsx passes `import.meta.env.DEV`, and
 * `decideGate` ANDs it with `import.meta.env.DEV` again; Vite replaces that with the literal `false` in every
 * build, so the bypass is dead code in the portal image. session.test.ts proves `dev: false` never renders
 * without an authenticated answer; the built bundle carries no `dev_bypass` marker (checked in the R-33 handoff).
 */
import type { FetchLike } from "./liveSse";

export const SESSION_URL = "/bff/auth/session";
export const LOGIN_PATH = "/login";
/** A BFF that does not answer in this time counts as "no session" (fail closed), not as a blank page forever. */
export const SESSION_TIMEOUT_MS = 10_000;

export type GateVerdict =
  | { kind: "render"; reason: "authenticated" | "dev_bypass" }
  | { kind: "login"; url: string };

interface PageLocation { pathname: string; search: string; hash: string }

/** The portal login URL that comes back to `returnTo` (an internal path) after sign-in. */
export function loginUrl(returnTo: string): string {
  return `${LOGIN_PATH}?next=${encodeURIComponent(returnTo)}`;
}

/** Where to come back to: the current page when it is inside the app (under `base`), else the app root. */
export function returnPath(loc: PageLocation, base: string): string {
  const root = base.endsWith("/") ? base : `${base}/`;
  const inside = loc.pathname === root.slice(0, -1) || loc.pathname.startsWith(root);
  return inside ? `${loc.pathname}${loc.search}${loc.hash}` : root;
}

/** True only for `200` with a JSON body whose `authenticated` is exactly `true`. Never throws. */
export async function hasPortalSession(fetchImpl: FetchLike, timeoutMs = SESSION_TIMEOUT_MS): Promise<boolean> {
  try {
    const res = await fetchImpl(SESSION_URL, {
      method: "GET",
      headers: { Accept: "application/json" },
      credentials: "include",
      cache: "no-store",
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (res.status !== 200) return false;
    const body: unknown = await res.json();
    return typeof body === "object" && body !== null && (body as { authenticated?: unknown }).authenticated === true;
  } catch {
    return false; // network, timeout, body not JSON: no proof of a session ⇒ login (fail closed)
  }
}

/**
 * Pure decision; `dev` is true only on the Vite dev server (main.tsx passes `import.meta.env.DEV`). The bypass is
 * also ANDed with `import.meta.env.DEV` here, so a build (where Vite makes it `false`) drops the branch even if
 * a caller passed `true`.
 */
export async function decideGate(opts: { dev: boolean; fetchImpl: FetchLike; returnTo: string }): Promise<GateVerdict> {
  if (opts.dev && import.meta.env.DEV) return { kind: "render", reason: "dev_bypass" };
  return (await hasPortalSession(opts.fetchImpl))
    ? { kind: "render", reason: "authenticated" }
    : { kind: "login", url: loginUrl(opts.returnTo) };
}

export interface GateDeps {
  fetchImpl?: FetchLike;
  location?: PageLocation & { replace(url: string): void };
  base?: string;
}

/**
 * A Live source answered 401 mid-session: the same way out as at boot. Full-page `replace` to the portal login,
 * returning to the current page when it is inside the app (`returnPath`, which also keeps `next` an internal
 * path; the BFF re-checks it with `safeNextPath`). Demo Mode never reads the platform, so it never gets here.
 */
export function redirectToLogin(deps: Pick<GateDeps, "location" | "base"> = {}): void {
  const loc = deps.location ?? window.location;
  loc.replace(loginUrl(returnPath(loc, deps.base ?? import.meta.env.BASE_URL)));
}

/**
 * Boot entry: resolves `true` when the app may render. Otherwise it sends the browser to the portal login
 * (a different app, so a full-page `replace`: Back does not return to a blank gate) and resolves `false`.
 */
export async function requirePortalSession(dev: boolean, deps: GateDeps = {}): Promise<boolean> {
  const loc = deps.location ?? window.location;
  const verdict = await decideGate({
    dev,
    fetchImpl: deps.fetchImpl ?? ((input, init) => globalThis.fetch(input, init)),
    returnTo: returnPath(loc, deps.base ?? import.meta.env.BASE_URL),
  });
  if (verdict.kind === "render") return true;
  loc.replace(verdict.url);
  return false;
}
