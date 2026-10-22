import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RunSummaryCard } from "@/components/runs/RunSummaryCard";
import { teachRunResultApi } from "@/lib/teachRunResultApi";

vi.mock("@/lib/teachRunResultApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/teachRunResultApi")>();
  return { ...actual, teachRunResultApi: { ...actual.teachRunResultApi, summary: vi.fn() } };
});

function renderCard(ready = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><RunSummaryCard runId="run_1" ready={ready} /></QueryClientProvider>);
}

beforeEach(() => vi.clearAllMocks());

describe("RunSummaryCard (R-14)", () => {
  it("câu kể bị giữ ⇒ KHÔNG hiện chữ, chỉ hiện bảng số tất định", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      run_id: "run_1", narrative: "Có 99 dòng lệch", narrative_status: "held",
      numbers: { counts: { matched: 120, mismatched: 3 }, rules: [{ rule_id: "r1", label: "Bỏ hoá đơn huỷ", rows_before: 480, rows_after: 468 }] },
    });
    renderCard();
    expect(await screen.findByText("120")).toBeTruthy();
    expect(screen.getByText("Khớp")).toBeTruthy();
    expect(screen.getByText("Bỏ hoá đơn huỷ: 480 → 468 dòng")).toBeTruthy();
    expect(screen.queryByText("Có 99 dòng lệch")).toBeNull();
    expect(screen.getByText(/đã bị giữ lại/)).toBeTruthy();
  });

  it("lượt chưa kết thúc ⇒ chưa gọi tóm tắt", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      run_id: "run_1", narrative: "Khớp 120 dòng.", narrative_status: "verified", numbers: { counts: { matched: 120 } },
    });
    renderCard(false);
    expect(teachRunResultApi.summary).not.toHaveBeenCalled();
  });
});
