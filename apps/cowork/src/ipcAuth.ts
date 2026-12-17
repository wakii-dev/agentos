/**
 * The sign-in half of the host door (`ipc.ts` re-exports it), mirroring
 * `src-tauri/src/ipc_auth.rs`. Same rule as `ipc.ts`: no token ever crosses
 * this boundary — [`authStatus`] returns facts about the session, never the
 * bearer.
 *
 * Company SSO (spec `v3-sso-login` R-7): [`authProviders`] lists the buttons,
 * [`authLogin`] takes the chosen alias. The webview only NAMES an alias; the
 * host refuses one that is not on the allow-list before a browser tab opens.
 */
import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";

/** Mirror of `cowork::keychain::AuthStatus` — session facts, never a token. */
export type AuthStatus = {
  readonly authenticated: boolean;
  readonly username: string | null;
  readonly expires_in_s: number | null;
  readonly flow: "pkce" | "none";
};

/**
 * Mirror of `cowork::AuthEvent` — a session change the webview did not ask for.
 *
 * `error` is set when the change was a LOSS (a refresh the realm refused), which
 * is what makes an expired session visible instead of the UI going quiet.
 */
export type AuthEvent = {
  /** `restore`, `renew`, `renew_failed`, `sign_in_again`, `ended`: a renewal is not a new sign-in. */
  readonly event: string;
  readonly status: AuthStatus;
  readonly error: string | null;
};

/** Mirror of `cowork::ipc_auth::SsoProvider` — one company-SSO button. */
export type SsoProvider = { readonly alias: string; readonly label: string };

/** Host → main window: a session renewed or lost in the background. */
export const AUTH_EVENT = "cowork://auth";

/**
 * Starts the PKCE flow in the system browser. `idp` is an alias from
 * [`authProviders`]; the host re-checks it against the allow-list and adds
 * `kc_idp_hint`. Without it the realm's own form is shown (the existing login).
 */
export async function authLogin(idp?: string): Promise<AuthStatus> {
  return await invoke<AuthStatus>("auth_login", { idp: idp ?? null });
}

/** What `auth_login` rejects with when the wait was cancelled ("Huỷ" or a newer login). */
export const LOGIN_CANCELLED = "login_cancelled";

/** `true` for a login the person cancelled — not a failure, so no error is shown. */
export function isLoginCancelled(error: unknown): boolean {
  return String(error) === LOGIN_CANCELLED;
}

/**
 * Ends a login still waiting for the browser (the tab was closed, or Keycloak
 * showed an error page). The pending [`authLogin`] then rejects with
 * [`LOGIN_CANCELLED`] and the host closes its loopback listener.
 */
export async function authLoginCancel(): Promise<void> {
  await invoke<null>("auth_login_cancel");
}

/** Company-SSO buttons: the core's public `GET /auth/providers`, fetched by the host. */
export async function authProviders(): Promise<readonly SsoProvider[]> {
  return await invoke<SsoProvider[]>("auth_providers");
}

export async function authStatus(): Promise<AuthStatus> {
  return await invoke<AuthStatus>("auth_status");
}

/**
 * Forgets the session on this machine, then the host opens the realm's logout
 * page in the system browser so the next sign-in can be someone else. Offline,
 * the local sign-out still happens.
 */
export async function authSignOut(): Promise<AuthStatus> {
  return await invoke<AuthStatus>("auth_sign_out");
}

/** Mirror of `cowork::auth::CompanySignIn`. `unknown` asks the person nothing. */
export type CompanySignIn = "usable" | "sign_in_again" | "unknown";

/** Would a call to a company system be let through now? (#3301) */
export async function companySignIn(): Promise<CompanySignIn> {
  return await invoke<CompanySignIn>("company_sign_in");
}

/**
 * The company login page again, although this app is still signed in. Rejects with
 * [`LOGIN_CANCELLED`] like [`authLogin`]; the new status also comes as [`AUTH_EVENT`].
 */
export async function companySignInAgain(): Promise<AuthStatus> {
  return await invoke<AuthStatus>("company_sign_in_again");
}

/** Background session changes: a silent renewal, or a session that ended. */
export async function onAuthEvent(
  handler: (event: AuthEvent) => void,
): Promise<UnlistenFn> {
  return await listen<AuthEvent>(AUTH_EVENT, (event) => handler(event.payload));
}
