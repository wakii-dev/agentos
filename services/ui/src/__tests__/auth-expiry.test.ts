// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

// Auth session expiry → /login redirect.
// Covers: api.js `call()` 401 branch + the redirectToLogin helper.
// Plan: docs/plans/auth-session-expiry-redirect-plan.html §7 / §9.1.

describe("auth expiry redirect", () => {
  let assignSpy: ReturnType<typeof vi.fn>;
  let originalLocation: Location;
  let api: typeof import("@/lib/api").api;
  let queryClient: typeof import("@/lib/queryClient").queryClient;

  function seedIdentityCaches() {
    queryClient.setQueryData(["sessions"], [{ session_id: "sess_old" }]);
    queryClient.setQueryData(["session", "sess_old"], { session_id: "sess_old" });
    queryClient.getMutationCache().build(queryClient, {
      mutationKey: ["session", "rename"],
      mutationFn: async () => ({ ok: true }),
    });
    expect(queryClient.getQueryCache().getAll()).toHaveLength(2);
    expect(queryClient.getMutationCache().getAll()).toHaveLength(1);
  }

  function expectIdentityCachesCleared() {
    expect(queryClient.getQueryData(["sessions"])).toBeUndefined();
    expect(queryClient.getQueryData(["session", "sess_old"])).toBeUndefined();
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
    expect(queryClient.getMutationCache().getAll()).toHaveLength(0);
  }

  function fakeJwt(chain = "fptshop"): string {
    const b64url = (value: unknown) =>
      btoa(JSON.stringify(value)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    return `${b64url({ alg: "none" })}.${b64url({ chain })}.sig`;
  }

  // Helper — install a mock `window.location` with the given pathname and a
  // spy `assign`. JSDOM's default location is read-only via assignment, so we
  // redefine the property.
  function installLocation(pathname: string, search = "") {
    assignSpy = vi.fn();
    Object.defineProperty(window, "location", {
      configurable: true,
      value: {
        pathname,
        search,
        href: `http://localhost${pathname}${search}`,
        assign: assignSpy,
        replace: vi.fn(),
        reload: vi.fn(),
        origin: "http://localhost",
      } as unknown as Location,
    });
  }

  beforeEach(async () => {
    originalLocation = window.location;
    localStorage.clear();
    localStorage.setItem("agentops.token", "stale-token");
    localStorage.setItem("agentops.user", JSON.stringify({ id: "u1", username: "alice" }));
    vi.resetModules();
    // Re-import after resetModules so api.ts and the assertions share one clean singleton.
    const [apiModule, queryClientModule] = await Promise.all([
      import("@/lib/api"),
      import("@/lib/queryClient"),
    ]);
    api = apiModule.api;
    queryClient = queryClientModule.queryClient;
    queryClient.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    queryClient.clear();
    Object.defineProperty(window, "location", {
      configurable: true,
      value: originalLocation,
    });
    vi.unstubAllGlobals();
  });

  it("on 401 from any path: clears identity caches + credentials and assigns /login?next=…&reason=expired", async () => {
    installLocation("/runs", "?status=running");
    seedIdentityCaches();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response("Unauthorized", {
          status: 401,
          statusText: "Unauthorized",
          headers: { "content-type": "text/plain" },
        }),
      ),
    );

    await expect(api.workflows()).rejects.toThrow(/401/);

    expect(localStorage.getItem("agentops.token")).toBeNull();
    expect(localStorage.getItem("agentops.user")).toBeNull();
    expectIdentityCachesCleared();
    expect(assignSpy).toHaveBeenCalledTimes(1);
    const url = assignSpy.mock.calls[0][0] as string;
    expect(url).toMatch(/^\/login\?next=/);
    expect(url).toContain(`next=${encodeURIComponent("/runs?status=running")}`);
    expect(url).toContain("reason=expired");
  });

  it("when already on /login: clears storage and identity caches but does NOT assign (idempotent)", async () => {
    installLocation("/login", "");
    seedIdentityCaches();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response("Unauthorized", {
          status: 401,
          statusText: "Unauthorized",
          headers: { "content-type": "text/plain" },
        }),
      ),
    );

    await expect(api.workflows()).rejects.toThrow(/401/);

    expect(localStorage.getItem("agentops.token")).toBeNull();
    expect(localStorage.getItem("agentops.user")).toBeNull();
    expectIdentityCachesCleared();
    expect(assignSpy).not.toHaveBeenCalled();
  });

  it("on automatic NO_TENANT re-auth: clears identity caches before redirecting", async () => {
    installLocation("/agents", "");
    seedIdentityCaches();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response("forbidden: NO_TENANT for caller", {
          status: 403,
          statusText: "Forbidden",
          headers: { "content-type": "text/plain" },
        }),
      ),
    );

    await expect(api.getAgents()).rejects.toMatchObject({ status: 403 });

    expectIdentityCachesCleared();
    expect(localStorage.getItem("agentops.token")).toBeNull();
    expect(localStorage.getItem("agentops.user")).toBeNull();
    expect(assignSpy).toHaveBeenCalledWith(expect.stringContaining("reason=tenant"));
  });

  it("on a noAuthRedirect 401: clears identity caches without navigating", async () => {
    installLocation("/runs/run-1", "");
    seedIdentityCaches();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response("Unauthorized", {
          status: 401,
          statusText: "Unauthorized",
          headers: { "content-type": "text/plain" },
        }),
      ),
    );

    await expect(api.artifactDownloadInfo(66)).rejects.toMatchObject({ status: 401 });

    expect(localStorage.getItem("agentops.token")).toBeNull();
    expect(localStorage.getItem("agentops.user")).toBeNull();
    expectIdentityCachesCleared();
    expect(assignSpy).not.toHaveBeenCalled();
  });

  it("on a noAuthRedirect NO_TENANT: clears identity caches without navigating", async () => {
    installLocation("/runs/run-1", "");
    seedIdentityCaches();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response("forbidden: NO_TENANT for caller", {
          status: 403,
          statusText: "Forbidden",
          headers: { "content-type": "text/plain" },
        }),
      ),
    );

    await expect(api.artifactDownloadInfo(66)).rejects.toMatchObject({ status: 403 });

    expect(localStorage.getItem("agentops.token")).toBeNull();
    expect(localStorage.getItem("agentops.user")).toBeNull();
    expectIdentityCachesCleared();
    expect(assignSpy).not.toHaveBeenCalled();
  });

  it("clears the previous identity when a successful login returns no tenant claim", async () => {
    installLocation("/login", "");
    seedIdentityCaches();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({
          access_token: fakeJwt(""),
          user: { id: "u2", username: "bob" },
        }), {
          status: 200,
          statusText: "OK",
          headers: { "content-type": "application/json" },
        }),
      ),
    );

    await expect(api.login("bob", "pw")).rejects.toMatchObject({ status: 403 });

    expect(localStorage.getItem("agentops.token")).toBeNull();
    expect(localStorage.getItem("agentops.user")).toBeNull();
    expectIdentityCachesCleared();
    expect(assignSpy).not.toHaveBeenCalled();
  });

  it("clears the previous identity caches before accepting a fresh login", async () => {
    installLocation("/login", "");
    seedIdentityCaches();
    const originalClear = queryClient.clear.bind(queryClient);
    const clearSpy = vi.spyOn(queryClient, "clear").mockImplementation(() => {
      // Credentials are removed before TanStack notifies active observers, and the
      // cache purge still happens before the fresh identity is accepted.
      expect(localStorage.getItem("agentops.token")).toBeNull();
      expect(localStorage.getItem("agentops.user")).toBeNull();
      originalClear();
    });
    const jwt = fakeJwt();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({
          access_token: jwt,
          user: { id: "u2", username: "bob" },
        }), {
          status: 200,
          statusText: "OK",
          headers: { "content-type": "application/json" },
        }),
      ),
    );

    await api.login("bob", "pw");

    expectIdentityCachesCleared();
    expect(localStorage.getItem("agentops.token")).toBe(jwt);
    expect(JSON.parse(localStorage.getItem("agentops.user")!)).toMatchObject({ id: "u2" });
    expect(clearSpy).toHaveBeenCalledTimes(1);
  });

  it("on 200: does NOT clear storage and does NOT redirect", async () => {
    installLocation("/dashboard", "");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify([{ id: "wf-1" }]), {
          status: 200,
          statusText: "OK",
          headers: { "content-type": "application/json" },
        }),
      ),
    );

    const result = await api.workflows();
    expect(result).toEqual([{ id: "wf-1" }]);
    expect(localStorage.getItem("agentops.token")).toBe("stale-token");
    expect(localStorage.getItem("agentops.user")).not.toBeNull();
    expect(assignSpy).not.toHaveBeenCalled();
  });

  // task6: logout must also clear the tenant branding pin + selection so the NEXT
  // user on this device does not inherit a previous user's pinned tenant view.
  it("logout() clears identity caches, token, user, AND the tenant pin + selection keys", () => {
    localStorage.setItem("aops.tenant", "long_chau");
    localStorage.setItem("aops.tenant.pinned", "1");
    seedIdentityCaches();

    api.logout();

    expect(localStorage.getItem("agentops.token")).toBeNull();
    expect(localStorage.getItem("agentops.user")).toBeNull();
    expect(localStorage.getItem("aops.tenant")).toBeNull();
    expect(localStorage.getItem("aops.tenant.pinned")).toBeNull();
    expectIdentityCachesCleared();
  });
});
