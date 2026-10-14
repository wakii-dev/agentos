import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";

afterEach(() => vi.unstubAllGlobals());

describe("run file upload API", () => {
  it("sends multipart to the v2 BFF and returns the worker-readable object key", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      filename: "sales.csv", key: "tenants/t/uploads/u/sales.csv", path: "/tmp/sales.csv",
    }), { status: 200, headers: { "content-type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);

    const result = await api.uploadRunFile(new File(["a,b"], "sales.csv", { type: "text/csv" }));

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toMatch(/\/v2\/setup\/uploads$/);
    expect(options.method).toBe("POST");
    expect(options.body).toBeInstanceOf(FormData);
    expect((options.body as FormData).get("file")).toBeInstanceOf(File);
    expect((options.body as FormData).has("session_id")).toBe(false);
    expect(result.key).toBe("tenants/t/uploads/u/sales.csv");
  });
});
