/**
 * The ONE place the Playwright lanes resolve WHO logs in and HOW the browser reaches the
 * ingress (spec dev-env-eks T-5). Twins: `scripts/e2e/e2e_target.py` (Python lanes) and
 * `scripts/lib/e2e-target.sh` (shell; it exports the env read here).
 *
 * - No `E2E_PASSWORD_FILE` (kind): persona = login name, password `E2E_PASS` || `demo` —
 *   the seeded local roster, exactly as before.
 * - `E2E_PASSWORD_FILE` (JSON, 0600): `{"<user>": "<password>"}` or
 *   `{"users": {"<persona>": {"username": "...", "password": "..."}}}`. A persona the file
 *   does not list fails loud; a realm login name is accepted too (reverse lookup).
 * - `E2E_HOST_RESOLVER_RULES` (set by `e2e-local.sh --target eks`): Chromium maps the
 *   PUBLIC host:443 to the local ingress port-forward, URLs unchanged.
 */
import { readFileSync, statSync } from "node:fs";

export interface Account {
  username: string;
  password: string;
}

let cache: Map<string, Account> | null | undefined;

function fail(message: string): never {
  throw new Error(`E2E_PASSWORD_FILE: ${message}`);
}

function load(): Map<string, Account> | null {
  if (cache !== undefined) return cache;
  const path = (process.env.E2E_PASSWORD_FILE ?? "").trim();
  if (!path) return (cache = null);
  if ((statSync(path).mode & 0o077) !== 0) fail(`${path} is readable by group/other — chmod 600 it`);
  const data: unknown = JSON.parse(readFileSync(path, "utf-8"));
  const out = new Map<string, Account>();
  if (typeof data !== "object" || data === null) fail("expected a JSON object");
  const users = (data as { users?: unknown }).users;
  if (typeof users === "object" && users !== null) {
    for (const [name, entry] of Object.entries(users as Record<string, unknown>)) {
      const e = entry as { username?: unknown; password?: unknown };
      if (typeof e?.password !== "string" || !e.password) fail(`users[${name}] needs a password`);
      const username = typeof e.username === "string" && e.username.trim() ? e.username.trim() : name;
      out.set(name, { username, password: e.password });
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
  if (accounts === null) return { username: name, password: process.env.E2E_PASS || "demo" };
  const direct = accounts.get(name);
  if (direct) return direct;
  for (const a of accounts.values()) if (a.username === name) return a;
  return fail(`no account for "${name}" (personas: ${[...accounts.keys()].sort().join(", ")})`);
}

/** The target's kube context (kind default; `e2e-local.sh --target eks` exports E2E_KCTX). */
export function kubeContext(): string {
  const ctx = (process.env.E2E_KCTX ?? "").trim() || "kind-agentos";
  if (ctx !== "kind-agentos" && ctx !== "eks-agentos-dev") throw new Error(`E2E_KCTX ${ctx} is not a v3 sandbox`);
  return ctx;
}

/** kubectl argv running `cmd` in the PG pod; PGPASSWORD is read INSIDE the pod from the
 *  chart's secret file (kind dev pair / EKS generated) — never on argv. */
export function pgInPod(...cmd: string[]): string[] {
  const body = 'PGPASSWORD="$(cat "${POSTGRES_PASSWORD_FILE:-/dev/null}" 2>/dev/null)"; ' +
    'PGPASSWORD="${PGPASSWORD:-${POSTGRES_PASSWORD:-}}"; export PGPASSWORD; exec "$@"';
  return ["--context", kubeContext(), "exec", "-n", "agentos-infra", "postgres-postgresql-0", "--",
    "sh", "-c", body, "sh", ...cmd];
}

/** Chromium args that pin the ingress host for `baseUrl` (empty when none is needed). */
export function hostResolverArgs(baseUrl: string): string[] {
  const rules = (process.env.E2E_HOST_RESOLVER_RULES ?? "").trim();
  if (rules) return [`--host-resolver-rules=${rules}`];
  // kind: `agentos.test` is not in /etc/hosts on a machine bootstrapped without sudo.
  return baseUrl.includes("agentos.test") ? ["--host-resolver-rules=MAP agentos.test 127.0.0.1"] : [];
}
