/**
 * Thẻ «Đối soát» trên trang lượt chạy (GitLab #2278): quy trình không bật đối soát
 * (`projection_status = not_available`) thì KHÔNG vẽ thẻ; đang tính / lỗi / sẵn sàng vẫn hiện.
 * The reconciliation card is not rendered for workflows without reconciliation; building,
 * failed and ready stay visible so a failing reconciliation is never hidden.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { TrustReconciliation } from "@/components/trust/TrustReconciliation";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({ api: { getReconciliation: vi.fn() } }));

// Render with a fresh query client / Dựng với query client mới, không retry
function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <div data-testid="host"><TrustReconciliation runId="run_1" /></div>
    </QueryClientProvider>,
  );
}

// Minimal response shape for a given status / Dữ liệu tối thiểu theo trạng thái
function response(status: string) {
  return { run_id: "run_1", projection_status: status, reconciliations: [], rows: [] } as never;
}

beforeEach(() => vi.clearAllMocks());

describe("TrustReconciliation", () => {
  it("không vẽ thẻ khi quy trình không bật đối soát (not_available)", async () => {
    vi.mocked(api.getReconciliation).mockResolvedValue(response("not_available"));
    renderCard();
    await waitFor(() => expect(api.getReconciliation).toHaveBeenCalled());
    // Wait one tick for the query to settle / Chờ query xong rồi mới khẳng định thẻ vắng
    await waitFor(() => expect(screen.queryByText("Đang tải đối soát…")).toBeNull());
    expect(screen.queryByText("Đối soát")).toBeNull();
    expect(screen.queryByText("Quy trình này chưa bật đối soát.")).toBeNull();
    expect(screen.getByTestId("host").childElementCount).toBe(0);
  });

  it("vẫn hiện thẻ khi đang tính đối soát (building)", async () => {
    vi.mocked(api.getReconciliation).mockResolvedValue(response("building"));
    renderCard();
    expect(await screen.findByText("Đối soát")).toBeTruthy();
    expect(screen.getByText("Đang tính đối soát…")).toBeTruthy();
  });

  it("vẫn hiện thẻ khi tính đối soát thất bại (failed) để không giấu lỗi", async () => {
    vi.mocked(api.getReconciliation).mockResolvedValue(response("failed"));
    renderCard();
    expect(await screen.findByText("Đối soát")).toBeTruthy();
    expect(screen.getByText("Tính đối soát thất bại.")).toBeTruthy();
  });

  it("hiện thẻ và huy hiệu Khớp khi đối soát sẵn sàng (ready)", async () => {
    vi.mocked(api.getReconciliation).mockResolvedValue(response("ready"));
    renderCard();
    expect(await screen.findByText("Đối soát")).toBeTruthy();
    expect(screen.getByText("Khớp")).toBeTruthy();
  });
});
