/**
 * Thẻ sức khoẻ thành phần (spec kb-learning-loop R-6): cấu hình sai ⇒ đỏ + câu theo `reason`;
 * "Kiểm tra lại" gửi `refresh=true` và thay số đang hiện. Mock ở biên `lib/http.call`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ComponentHealthCard } from "@/components/kb/ComponentHealthCard";
import { call } from "@/lib/http";

vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: vi.fn() };
});

const BAD = {
  status: "degraded", ttl_s: 60,
  components: [
    { component: "rerank", status: "misconfigured", reason: "config", backend: "tei", model: "bge", source: "probe",
      checked_at: "2026-10-29T09:00:00Z", last_ok_at: null, consecutive_failures: 3 },
    { component: "embedding", status: "ok", reason: "ok", backend: "openai_compat", model: "e5" },
  ],
};
const GOOD = { status: "ok", ttl_s: 60, components: [{ ...BAD.components[0], status: "ok", reason: "ok", consecutive_failures: 0 }] };

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ComponentHealthCard /></QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(call).mockImplementation(async (path: string) => (path.includes("refresh=true") ? GOOD : BAD) as never);
});

describe("R-6 — sức khoẻ thành phần", () => {
  it("cấu hình sai ⇒ 'Có thành phần lỗi' + câu theo reason", async () => {
    renderCard();
    expect(await screen.findByText("Có thành phần lỗi")).toBeTruthy();
    expect(screen.getByText(/Cấu hình máy chủ xếp hạng sai/)).toBeTruthy();
    expect(screen.getByText(/kiểm lại cấu hình triển khai/)).toBeTruthy();
    expect(screen.getByText(/lỗi liên tiếp 3/)).toBeTruthy();
    expect(vi.mocked(call).mock.calls[0]?.[0]).toBe("/kb/quality/health");
  });

  it("Kiểm tra lại ⇒ refresh=true, thẻ cập nhật", async () => {
    renderCard();
    await screen.findByText("Có thành phần lỗi");
    fireEvent.click(screen.getByRole("button", { name: /Kiểm tra lại/ }));
    await waitFor(() => expect(screen.queryByText("Có thành phần lỗi")).toBeNull());
    expect(vi.mocked(call).mock.calls.some(([p]) => p === "/kb/quality/health?refresh=true")).toBe(true);
  });
});
