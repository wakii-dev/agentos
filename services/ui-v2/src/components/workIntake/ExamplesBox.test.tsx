/**
 * work-intake — khối ví dụ mẫu: hiện chip ví dụ của chế độ; chế độ không có ví dụ seed (Tiêm chủng, Lab) ⇒ ẩn cả khối.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { WorkIntakeWorkplaceMode } from "@/lib/workIntakeTypes";
vi.mock("@/lib/workIntakeApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workIntakeApi")>();
  return { ...actual, workIntakeApi: { ...actual.workIntakeApi, examples: vi.fn() } };
});
const { workIntakeApi } = await import("@/lib/workIntakeApi");
const { ExamplesBox } = await import("@/components/workIntake/ExamplesBox");
function renderBox(mode: WorkIntakeWorkplaceMode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ExamplesBox mode={mode} selected={null} onPick={() => {}} />
    </QueryClientProvider>,
  );
}
beforeEach(() => vi.mocked(workIntakeApi.examples).mockReset());
describe("ExamplesBox", () => {
  it("hiện chip ví dụ của chế độ", async () => {
    vi.mocked(workIntakeApi.examples).mockResolvedValueOnce({
      version: "v", mode: "fptshop", items: [{ index: 0, dept: "Kiểm kê", title: "Kiểm kê tồn", story: {} }],
    });
    renderBox("fptshop");
    expect(await screen.findByRole("button", { name: "Kiểm kê" })).toBeTruthy();
  });
  it("chế độ không có ví dụ ⇒ không hiện khối", async () => {
    vi.mocked(workIntakeApi.examples).mockResolvedValueOnce({ version: "v", mode: "vaccine", items: [] });
    const { container } = renderBox("vaccine");
    await waitFor(() => expect(workIntakeApi.examples).toHaveBeenCalledWith("vaccine"));
    await waitFor(() => expect(container.querySelector(".wi-exbox")).toBeNull());
  });
});
