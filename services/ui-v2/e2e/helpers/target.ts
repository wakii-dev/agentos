/**
 * The ONE place the Playwright lanes resolve WHO logs in and HOW the browser reaches the
 * ingress (spec dev-env-eks T-5). Twins: `scripts/e2e/e2e_target.py` (Python lanes) and
 * `scripts/lib/e2e-target.sh` (shell; it exports the env read here).
 *
 * - `E2E_PASSWORD_FILE` (JSON, 0600, REQUIRED — set by `scripts/e2e-local.sh`; there is no
 *   default password since the kind sandbox was removed, GitLab #1588): `{"<user>": "<password>"}` or
 *   `{"users": {"<persona>": {"username": "...", "password": "..."}}}`. A persona the file
 *   does not list fails loud; a realm login name is accepted too (reverse lookup). A company-SSO
 *   persona adds `"idp": "<alias>", "tenant": "<tenant>"` (`ssoAccount`, lane `sso`).
 * - `E2E_DIAL` (spec e2e-public-dial; exported by `scripts/lib/e2e-target.sh`): `public` (default)
 *   = Chromium resolves the public host by real DNS, no resolver rules; `nginx` (rollback window)
 *   = `E2E_HOST_RESOLVER_RULES` maps the PUBLIC host:443 to the local ingress port-forward, URLs
 *   unchanged — required in that mode.
 */
import { readFileSync, statSync } from "node:fs";

export interface Account {
  username: string;
  password: string;
  /** Mapped shape only: the company IdP alias this account signs in through (`sso.*`). */
  idp?: string;
  /** Mapped shape only: the tenant its company identity carries (`tenantid` claim). */
  tenant?: string;
}

let cache: Map<string, Account> | undefined;

function fail(message: string): never {
  throw new Error(`E2E_PASSWORD_FILE: ${message}`);
}

function load(): Map<string, Account> {
  if (cache !== undefined) return cache;
  const path = (process.env.E2E_PASSWORD_FILE ?? "").trim();
  if (!path) fail("not set — run the lanes through scripts/e2e-local.sh");
  if ((statSync(path).mode & 0o077) !== 0) fail(`${path} is readable by group/other — chmod 600 it`);
  const data: unknown = JSON.parse(readFileSync(path, "utf-8"));
  const out = new Map<string, Account>();
  if (typeof data !== "object" || data === null) fail("expected a JSON object");
  const users = (data as { users?: unknown }).users;
  if (typeof users === "object" && users !== null) {
    for (const [name, entry] of Object.entries(users as Record<string, unknown>)) {
      const e = entry as { username?: unknown; password?: unknown; idp?: unknown; tenant?: unknown };
      if (typeof e?.password !== "string" || !e.password) fail(`users[${name}] needs a password`);
      const username = typeof e.username === "string" && e.username.trim() ? e.username.trim() : name;
      const extra: Pick<Account, "idp" | "tenant"> = {};
      if (typeof e.idp === "string" && e.idp.trim()) extra.idp = e.idp.trim();
      if (typeof e.tenant === "string" && e.tenant.trim()) extra.tenant = e.tenant.trim();
      out.set(name, { username, password: e.password, ...extra });
    }
  } else {
    for (const [name, password] of Object.entries(data as Record<string, unknown>)) {
      if (typeof password !== "string" || !password) fail(`${name} needs a string password`);
      out.set(name, { username: name, password });
    }
  }
  return (cache = out);
}

/** The realm account behind persona (or login name) `name`. */
export function account(name: string): Account {
  const accounts = load();
  const direct = accounts.get(name);
  if (direct) return direct;
  for (const a of accounts.values()) if (a.username === name) return a;
  return fail(`no account for "${name}" (personas: ${[...accounts.keys()].sort().join(", ")})`);
}

/**
 * A company-SSO account (persona `sso.<x>` with `idp` + `tenant`), or `undefined` when the
 * accounts file has none — the caller SKIPS with the reason (#1596), it never passes. An entry
 * that exists without `idp`/`tenant` fails loud: it is a broken file, not a missing account.
 */
export function ssoAccount(name: string): Account | undefined {
  const found = load().get(name);
  if (found === undefined) return undefined;
  if (!found.idp || !found.tenant) fail(`users[${name}] is an SSO persona: it needs "idp" and "tenant"`);
  return found;
}

/** The ONE sandbox context (scripts/lib/sandbox-targets.sh); `e2e-local.sh` exports E2E_KCTX. */
const SANDBOX_KCTX = "eks-agentos-dev";

export type Target = "eks" | "preprod";

/**
 * Where the lanes run — the same `E2E_TARGET` the shell + Python twins read: `eks` (default) or
 * `preprod` (GitLab #2292: the prod cluster before go-live, explicit only — `E2E_CONFIRM_TARGET`
 * must equal `E2E_HOST`, exactly as the twins refuse).
 */
export function target(): Target {
  const t = process.env.E2E_TARGET || "eks";  // not trimmed: same as the shell + Python twins
  if (t !== "eks" && t !== "preprod") throw new Error(`E2E_TARGET must be eks or preprod, got "${t}"`);
  if (t === "preprod") {
    const host = (process.env.E2E_HOST ?? "").trim();
    if (!host || (process.env.E2E_CONFIRM_TARGET ?? "").trim() !== host) {
      throw new Error("E2E_TARGET=preprod is the prod cluster: E2E_HOST and E2E_CONFIRM_TARGET must name the same host");
    }
  }
  return t;
}

/** The target's kube context — dev EKS only (the kind sandbox was removed, GitLab #1588). The
 *  pre-prod target (`E2E_TARGET=preprod`, GitLab #2292) has NO kube access from the runner:
 *  a step that needs the cluster throws instead of passing without it. */
export function kubeContext(): string {
  if (target() === "preprod") {
    throw new Error("E2E_TARGET=preprod has no kube context from the runner (run that check on the jump)");
  }
  const ctx = (process.env.E2E_KCTX ?? "").trim() || SANDBOX_KCTX;
  if (ctx !== SANDBOX_KCTX) throw new Error(`E2E_KCTX ${ctx} is not the v3 sandbox ${SANDBOX_KCTX}`);
  return ctx;
}

/** kubectl argv running `cmd` in the PG pod; PGPASSWORD is read INSIDE the pod from the
 *  chart's secret file (generated by install-all) — never on argv. */
export function pgInPod(...cmd: string[]): string[] {
  const body = 'PGPASSWORD="$(cat "${POSTGRES_PASSWORD_FILE:-/dev/null}" 2>/dev/null)"; ' +
    'PGPASSWORD="${PGPASSWORD:-${POSTGRES_PASSWORD:-}}"; export PGPASSWORD; exec "$@"';
  return ["--context", kubeContext(), "exec", "-n", "agentos-infra", "postgres-postgresql-0", "--",
    "sh", "-c", body, "sh", ...cmd];
}

export type DialMode = "public" | "nginx";

/** How the browser reaches the target — the same `E2E_DIAL` the shell + Python twins read. */
export function dialMode(): DialMode {
  const mode = (process.env.E2E_DIAL ?? "").trim() || "public";
  if (mode !== "public" && mode !== "nginx") throw new Error(`E2E_DIAL must be public or nginx, got "${mode}"`);
  if (target() === "preprod" && mode !== "public") throw new Error(`E2E_TARGET=preprod dials public only, got E2E_DIAL="${mode}"`);
  return mode;
}

/** Chromium args for the dial: none on `public`; on `nginx` the rules that pin the public
 *  ingress host to the local port-forward (missing rules fail loud — the run would otherwise
 *  silently take the public path while claiming nginx). */
export function hostResolverArgs(): string[] {
  if (dialMode() === "public") return [];
  const rules = (process.env.E2E_HOST_RESOLVER_RULES ?? "").trim();
  if (!rules) throw new Error("E2E_DIAL=nginx needs E2E_HOST_RESOLVER_RULES (run via scripts/e2e-local.sh)");
  return [`--host-resolver-rules=${rules}`];
}
