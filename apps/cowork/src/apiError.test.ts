import { describe, expect, it } from "vitest";

import { ApiError, problemError } from "./apiError";
import { messageFor } from "./ui/useCoworkChat";

const SSO = "Hệ thống công ty chỉ nhận yêu cầu từ tài khoản công ty… «FRT ID - Long Châu».";

function problem(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/problem+json" },
  });
}

describe("problemError", () => {
  it("carries the server's detail (+ resolution) as a server-written message", async () => {
    const err = await problemError(
      problem(409, { code: "RESOURCE_CONFLICT", detail: SSO, resolution: { detail: "Đăng nhập lại." } }),
      "fallback",
    );
    expect(err.status).toBe(409);
    expect(err.fromServer).toBe(true);
    expect(err.message).toBe(`${SSO} Đăng nhập lại.`);
  });

  it("keeps the caller's sentence when the body is not a readable problem", async () => {
    const err = await problemError(new Response("<html>", { status: 502 }), "Lượt chat bị từ chối (502).");
    expect(err.fromServer).toBe(false);
    expect(err.message).toBe("Lượt chat bị từ chối (502).");
  });
});

describe("messageFor", () => {
  it("shows a server-written refusal instead of the generic 409 copy", () => {
    expect(messageFor(new ApiError(409, SSO, true))).toBe(SSO);
  });

  it("keeps the generic copy for a bare 409", () => {
    expect(messageFor(new ApiError(409, "x"))).toContain("đã được xử lý trước đó");
  });
});
