/**
 * The session copy. Two of these messages are the whole of D-5's "không im
 * lặng" requirement, so they are pinned rather than left to review.
 */
import { describe, expect, it } from "vitest";

import { describeAuthError, describeDecisionError, describeSession } from "./session";

describe("describeDecisionError", () => {
  it("tells the requester why a 403 happened and how to fix it", () => {
    const message = describeDecisionError("status_403:Forbidden");
    expect(message).toMatch(/không tự duyệt/);
    expect(message).toMatch(/đăng nhập bằng tài khoản quản lý/);
    // The raw host code is not what a person should read.
    expect(message).not.toContain("status_403");
  });

  it("points to a reload when the row is gone", () => {
    expect(describeDecisionError("status_404:Not Found")).toMatch(/tải lại/);
  });
});

describe("describeAuthError", () => {
  it("sends an expired session back to login with a reason", () => {
    // RED when the branch is removed: an invalid_grant would fall through to the
    // generic message, which reads like a bug rather than "sign in again".
    const message = describeAuthError("session_expired:invalid_grant");
    expect(message).toMatch(/hết hạn/);
    expect(message).toMatch(/đăng nhập lại/);
    // The raw code must not be the message the user reads.
    expect(message).not.toContain("invalid_grant");
  });

  it("names the exact /etc/hosts line when the realm host does not resolve", () => {
    // The only action available to the user, and it needs admin rights — so the
    // message has to spell it out instead of saying "network error".
    const message = describeAuthError("browser_dns:agentos.test:add_hosts_entry:127.0.0.1 agentos.test");
    expect(message).toContain("agentos.test");
    expect(message).toContain("127.0.0.1 agentos.test");
    expect(message).toContain("file hosts");
  });

  it("uses the hosts line the host sent, e.g. a LAN ingress (R-8)", () => {
    const message = describeAuthError("browser_dns:agentos.test:add_hosts_entry:10.97.57.5 agentos.test");
    expect(message).toContain('"10.97.57.5 agentos.test"');
  });

  it("never offers a hosts line for a real host", () => {
    const message = describeAuthError("browser_dns:sso.example.com:unresolvable");
    expect(message).toContain("sso.example.com");
    expect(message).not.toContain("hosts");
  });

  it("shows the raw code instead of inventing a host", () => {
    const message = describeAuthError("browser_dns:");
    expect(message).toContain("browser_dns:");
    expect(message).not.toContain("agentos");
  });

  it("points a mis-configured realm at operations, not at the user", () => {
    expect(describeAuthError("oidc_not_configured:AGENTOS_COWORK_OIDC_ISSUER")).toMatch(
      /vận hành/,
    );
  });

  it("keeps an unknown code visible instead of swallowing it", () => {
    // An error nobody anticipated must still be reportable.
    const message = describeAuthError("status_503:Service Unavailable");
    expect(message).toContain("status_503");
  });

  it("handles a thrown Error object as well as a string", () => {
    expect(describeAuthError(new Error("session_expired:invalid_grant"))).toMatch(/hết hạn/);
  });
});

describe("describeSession", () => {
  it("states who is signed in", () => {
    expect(describeSession(true, "finance.lead")).toContain("finance.lead");
    expect(describeSession(false, null)).toBe("Chưa đăng nhập.");
  });

  it("does not print null when the realm gave no username", () => {
    expect(describeSession(true, null)).not.toContain("null");
  });
});
