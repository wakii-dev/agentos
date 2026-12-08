/**
 * The sign-in half of the host door (R-7): the alias the person picked is what
 * reaches `auth_login`, and nothing is sent when they use the realm's own form.
 * The allow-list check itself is host-side (`ipc_auth.rs` tests).
 */
import { afterEach, describe, expect, it, vi } from "vitest";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@tauri-apps/api/core", () => ({ invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn() }));

import { authLogin, authLoginCancel, authProviders, isLoginCancelled } from "./ipc";

afterEach(() => invoke.mockReset());

describe("company SSO over IPC", () => {
  it("passes the chosen alias to auth_login", async () => {
    invoke.mockResolvedValue({ authenticated: true, username: "u", expires_in_s: 300, flow: "pkce" });
    await authLogin("frt-identity-lc");
    expect(invoke).toHaveBeenCalledWith("auth_login", { idp: "frt-identity-lc" });
  });

  it("sends no hint for the existing login", async () => {
    invoke.mockResolvedValue({ authenticated: true, username: "u", expires_in_s: 300, flow: "pkce" });
    await authLogin();
    expect(invoke).toHaveBeenCalledWith("auth_login", { idp: null });
  });

  it("surfaces the host's refusal of an unlisted alias", async () => {
    invoke.mockRejectedValue("invalid_request:idp_unknown:evil-idp");
    await expect(authLogin("evil-idp")).rejects.toBe("invalid_request:idp_unknown:evil-idp");
  });

  it("asks the host for the provider buttons", async () => {
    invoke.mockResolvedValue([{ alias: "frt-identity", label: "FPTShop" }]);
    await expect(authProviders()).resolves.toEqual([{ alias: "frt-identity", label: "FPTShop" }]);
    expect(invoke).toHaveBeenCalledWith("auth_providers");
  });

  it("cancels a waiting login through auth_login_cancel", async () => {
    invoke.mockResolvedValue(null);
    await authLoginCancel();
    expect(invoke).toHaveBeenCalledWith("auth_login_cancel");
  });

  it("tells a cancelled login from a failed one", () => {
    expect(isLoginCancelled("login_cancelled")).toBe(true);
    expect(isLoginCancelled("callback_timeout")).toBe(false);
    expect(isLoginCancelled("authorization_denied:login_cancelled")).toBe(false);
  });
});
