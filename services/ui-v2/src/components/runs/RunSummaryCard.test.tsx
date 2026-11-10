import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RunSummaryCard } from "@/components/runs/RunSummaryCard";
import { teachRunResultApi } from "@/lib/teachRunResultApi";

vi.mock("@/lib/teachRunResultApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/teachRunResultApi")>();
  return { ...actual, teachRunResultApi: { ...actual.teachRunResultApi, summary: vi.fn() } };
});

function renderCard(ready = true, emptyNote?: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <RunSummaryCard runId="run_1" ready={ready} emptyNote={emptyNote} />
    </QueryClientProvider>,
  );
  return client;
}

const EMPTY = { run_id: "run_1", narrative: null, narrative_status: "none" as const, numbers: { counts: {} } };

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

  it("tóm tắt RỖNG ⇒ thẻ hiện câu trạng thái thay vì khung trống (R-13)", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue(EMPTY);
    renderCard(true, "Hoàn thành — 9/9 bước đã xong.");
    expect(await screen.findByText("Hoàn thành — 9/9 bước đã xong.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Tóm tắt kết quả" })).toBeTruthy();
  });

  it("tóm tắt rỗng và không có câu trạng thái ⇒ không vẽ thẻ trống", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue(EMPTY);
    const client = renderCard(true);
    await waitFor(() => expect(client.getQueryState(["run-summary", "run_1"])?.status).toBe("success"));
    expect(screen.queryByText("Tóm tắt kết quả")).toBeNull();
  });

  it("lưu ý của các bước hiện cạnh số liệu, kể cả khi bảng số rỗng (AD-13, #1931)", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      ...EMPTY, notes: ["Không có dữ liệu đầu vào nên bước này được bỏ qua."],
    });
    renderCard(true);
    expect(await screen.findByText("Không có dữ liệu đầu vào nên bước này được bỏ qua.")).toBeTruthy();
    expect(screen.getByRole("list", { name: "Lưu ý của các bước" })).toBeTruthy();
  });

  it("lượt chưa kết thúc ⇒ chưa gọi tóm tắt", async () => {
    vi.mocked(teachRunResultApi.summary).mockResolvedValue({
      run_id: "run_1", narrative: "Khớp 120 dòng.", narrative_status: "verified", numbers: { counts: { matched: 120 } },
    });
    renderCard(false);
    expect(teachRunResultApi.summary).not.toHaveBeenCalled();
  });
});
