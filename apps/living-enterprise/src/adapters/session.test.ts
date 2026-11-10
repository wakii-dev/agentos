import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it, vi } from "vitest";
import { SESSION_URL, decideGate, hasPortalSession, loginUrl, redirectToLogin, requirePortalSession, returnPath } from "./session";
import type { FetchLike } from "./liveSse";

const BASE = "/living-enterprise/";
const HERE = "/living-enterprise/office";
const LOGIN = "/login?next=%2Fliving-enterprise%2Foffice";

function json(status: number, body: unknown): FetchLike {
  return vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

/** Every answer that is not proof of a session (spec R-33: the gate fails closed). */
const NOT_AUTHENTICATED: Record<string, FetchLike> = {
  "200 authenticated:false": json(200, { authenticated: false }),
  "200 authenticated:\"true\" (string)": json(200, { authenticated: "true" }),
  "200 empty object": json(200, {}),
  "200 null": json(200, null),
  "200 not JSON": vi.fn(async () => new Response("<html>login</html>", { status: 200 })),
  "201 authenticated:true": json(201, { authenticated: true }),
  "401": json(401, { error: "unauthorized" }),
  "403": json(403, { error: "forbidden" }),
  "500 store error": json(500, { error: "session_store_unavailable" }),
  "503": json(503, {}),
  "network error": vi.fn(async () => { throw new TypeError("Failed to fetch"); }),
  "timeout": vi.fn(async () => { throw new DOMException("signal timed out", "TimeoutError"); }),
};

describe("session gate — production path (dev: false) never bypasses", () => {
  for (const [name, fetchImpl] of Object.entries(NOT_AUTHENTICATED)) {
    it(`${name} ⇒ portal login with return-to`, async () => {
      expect(await decideGate({ dev: false, fetchImpl, returnTo: HERE })).toEqual({ kind: "login", url: LOGIN });
    });
  }

  it("200 { authenticated: true } ⇒ render", async () => {
    const fetchImpl = json(200, { authenticated: true, user: { username: "lead" } });
    expect(await decideGate({ dev: false, fetchImpl, returnTo: HERE })).toEqual({ kind: "render", reason: "authenticated" });
  });

  it("asks the BFF session route of the same origin, GET with the cookie, uncached", async () => {
    const fetchImpl = json(200, { authenticated: true });
    await hasPortalSession(fetchImpl);
    expect(fetchImpl).toHaveBeenCalledTimes(1);
    const [url, init] = vi.mocked(fetchImpl).mock.calls[0];
    expect(url).toBe(SESSION_URL);
    expect(SESSION_URL).toBe("/bff/auth/session");
    expect(init).toMatchObject({ method: "GET", credentials: "include", cache: "no-store" });
    expect(init?.signal).toBeInstanceOf(AbortSignal);
  });
});

describe("session gate — dev server bypass", () => {
  it("dev: true renders without calling the BFF (no BFF on `npm run dev`)", async () => {
    const fetchImpl = vi.fn<FetchLike>();
    expect(await decideGate({ dev: true, fetchImpl, returnTo: HERE })).toEqual({ kind: "render", reason: "dev_bypass" });
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it("main.tsx feeds the gate import.meta.env.DEV (the literal false in a build), never a constant", () => {
    const main = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "..", "main.tsx"), "utf8");
    expect(main).toMatch(/requirePortalSession\(import\.meta\.env\.DEV\)/);
    expect(main.match(/requirePortalSession\(/g)).toHaveLength(1);
  });
});

describe("requirePortalSession (boot)", () => {
  const at = (pathname: string, search = "", hash = "") => ({ pathname, search, hash, replace: vi.fn() });

  it("no session ⇒ replaces the page with the portal login and does not render", async () => {
    const location = at(HERE, "?view=x", "#k");
    const ok = await requirePortalSession(false, { fetchImpl: json(200, { authenticated: false }), location, base: BASE });
    expect(ok).toBe(false);
    expect(location.replace).toHaveBeenCalledWith(loginUrl("/living-enterprise/office?view=x#k"));
  });

  it("session ⇒ renders, no redirect", async () => {
    const location = at(HERE);
    expect(await requirePortalSession(false, { fetchImpl: json(200, { authenticated: true }), location, base: BASE })).toBe(true);
    expect(location.replace).not.toHaveBeenCalled();
  });
});

describe("returnPath / loginUrl", () => {
  it("keeps a page inside the app, with query and hash", () => {
    expect(returnPath({ pathname: "/living-enterprise/economy", search: "?a=1", hash: "#b" }, BASE)).toBe("/living-enterprise/economy?a=1#b");
    expect(returnPath({ pathname: "/living-enterprise", search: "", hash: "" }, BASE)).toBe("/living-enterprise");
  });

  it("anything outside the app base returns to the app root", () => {
    expect(returnPath({ pathname: "/living-enterprise-x/", search: "", hash: "" }, BASE)).toBe(BASE);
    expect(returnPath({ pathname: "/workflows", search: "", hash: "" }, BASE)).toBe(BASE);
  });

  it("encodes next as one query value (an internal path, as the portal login and BFF expect)", () => {
    expect(loginUrl("/living-enterprise/office?a=1&b=2")).toBe("/login?next=%2Fliving-enterprise%2Foffice%3Fa%3D1%26b%3D2");
  });
});

describe("redirectToLogin (a Live source answered 401 mid-session)", () => {
  const at = (pathname: string, search = "", hash = "") => ({ pathname, search, hash, replace: vi.fn() });

  it("replaces the page with the login, returning to the current page inside the app (query and hash kept)", () => {
    const loc = at("/living-enterprise/economy", "?a=1", "#b");
    redirectToLogin({ location: loc, base: BASE });
    expect(loc.replace).toHaveBeenCalledTimes(1);
    expect(loc.replace).toHaveBeenCalledWith(loginUrl("/living-enterprise/economy?a=1#b"));
  });

  it("the same open-redirect guard as boot: outside the app base it returns to the app root, never to another path", () => {
    for (const path of ["/workflows", "/living-enterprise-x/", "//evil.example/living-enterprise/"]) {
      const loc = at(path);
      redirectToLogin({ location: loc, base: BASE });
      expect(loc.replace).toHaveBeenCalledWith(loginUrl(BASE));
    }
  });

  it("goes to the same URL as the boot gate for the same page", async () => {
    const loc = at("/living-enterprise/office", "?x=1");
    await requirePortalSession(false, { fetchImpl: async () => new Response(JSON.stringify({ authenticated: false }), { status: 200 }), location: loc, base: BASE });
    const bootUrl = loc.replace.mock.calls[0][0];
    const mid = at("/living-enterprise/office", "?x=1");
    redirectToLogin({ location: mid, base: BASE });
    expect(mid.replace).toHaveBeenCalledWith(bootUrl);
  });
});