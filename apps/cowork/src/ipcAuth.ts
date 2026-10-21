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

/** Company-SSO buttons: the core's public `GET /auth/providers`, fetched by the host. */
export async function authProviders(): Promise<readonly SsoProvider[]> {
  return await invoke<SsoProvider[]>("auth_providers");
}

export async function authStatus(): Promise<AuthStatus> {
  return await invoke<AuthStatus>("auth_status");
}

export async function authSignOut(): Promise<AuthStatus> {
  return await invoke<AuthStatus>("auth_sign_out");
}

/** Background session changes: a silent renewal, or a session that ended. */
export async function onAuthEvent(
  handler: (event: AuthEvent) => void,
): Promise<UnlistenFn> {
  return await listen<AuthEvent>(AUTH_EVENT, (event) => handler(event.payload));
}
