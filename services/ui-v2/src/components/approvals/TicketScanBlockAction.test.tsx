import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { TicketScanBlockAction } from "@/components/approvals/TicketScanBlockAction";
import { approvalsApi, type Approval, type ApprovalScanBlock } from "@/lib/approvalsApi";
import { ApiError } from "@/lib/http";
import { fmtDateTime } from "@/lib/format";

vi.mock("@/lib/approvalsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalsApi")>();
  return { ...actual, approvalsApi: { list: vi.fn(), decide: vi.fn(), facets: vi.fn(), releaseScanBlock: vi.fn() } };
});

const ACTIVE: ApprovalScanBlock = {
  status: "active", item_key: "TADS-67139", blocked_at: "2026-11-19T08:00:00Z", can_release: true,
};

function approvalWith(scan_block?: ApprovalScanBlock): Approval {
  return { approval_id: "ap_9", run_id: "run_9", step_id: "s05", status: "rejected", scan_block };
}

function renderAction(approval: Approval) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const utils = render(
    <QueryClientProvider client={client}><TicketScanBlockAction approval={approval} /></QueryClientProvider>,
  );
  return { ...utils, invalidate };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(approvalsApi.releaseScanBlock).mockResolvedValue({
    status: "released", released_by: "lead", released_at: "2026-11-20T10:00:00Z",
  });
});

describe("TicketScanBlockAction — nhãn + nút «Cho quét lại» (R-2)", () => {
  it("không có scan_block ⇒ không render gì", () => {
    const { container } = renderAction(approvalWith(undefined));
    expect(container.textContent).toBe("");
  });

  it("active + can_release ⇒ nhãn «Đang dừng quét ticket» + nút Cho quét lại", () => {
    renderAction(approvalWith(ACTIVE));
    expect(screen.getByText("Đang dừng quét ticket")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Cho quét lại ticket TADS-67139" })).toBeTruthy();
  });

  it("active + can_release=false ⇒ chỉ nhãn, KHÔNG có nút (ai thấy phiếu cũng thấy nhãn)", () => {
    renderAction(approvalWith({ ...ACTIVE, can_release: false }));
    expect(screen.getByText("Đang dừng quét ticket")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("released ⇒ «Đã cho quét lại bởi … lúc …», không nút", () => {
    renderAction(approvalWith({
      ...ACTIVE, status: "released", can_release: false, released_by: "lead.ams", released_at: "2026-11-20T10:00:00Z",
    }));
    const label = screen.getByText(/Đã cho quét lại bởi/);
    expect(label.textContent).toBe(`Đã cho quét lại bởi lead.ams lúc ${fmtDateTime("2026-11-20T10:00:00Z")}`);
    expect(within(label).getByText("lead.ams").tagName).toBe("STRONG");
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByText("Đang dừng quét ticket")).toBeNull();
  });
});

describe("TicketScanBlockAction — hộp Cho quét lại", () => {
  it("hộp modal nói rõ chỉ mở chặn, không chạy ngay; ghi chú không bắt buộc", () => {
    renderAction(approvalWith(ACTIVE));
    fireEvent.click(screen.getByRole("button", { name: "Cho quét lại ticket TADS-67139" }));
    const dialog = screen.getByRole("dialog", { name: "Cho quét lại ticket TADS-67139" });
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(within(dialog).getByText(/chỉ mở chặn/)).toBeTruthy();
    expect(within(dialog).getByText(/không chạy ngay/)).toBeTruthy();
    expect(within(dialog).getByRole("textbox", { name: "Ghi chú (không bắt buộc)" })).toBeTruthy();
  });

  it("xác nhận không ghi chú ⇒ gọi release(approval_id, '') rồi đóng hộp và đọc lại phiếu", async () => {
    const { invalidate } = renderAction(approvalWith(ACTIVE));
    fireEvent.click(screen.getByRole("button", { name: "Cho quét lại ticket TADS-67139" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cho quét lại" }));
    await waitFor(() => expect(approvalsApi.releaseScanBlock).toHaveBeenCalledWith("ap_9", ""));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["approvals"] });
  });

  it("có ghi chú ⇒ gửi đúng ghi chú", async () => {
    renderAction(approvalWith(ACTIVE));
    fireEvent.click(screen.getByRole("button", { name: "Cho quét lại ticket TADS-67139" }));
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Khách đã bổ sung chứng từ" } });
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cho quét lại" }));
    await waitFor(() =>
      expect(approvalsApi.releaseScanBlock).toHaveBeenCalledWith("ap_9", "Khách đã bổ sung chứng từ"));
  });

  it("403 (backend từ chối) ⇒ lỗi hiện trong hộp, hộp mở, nhãn không đổi", async () => {
    vi.mocked(approvalsApi.releaseScanBlock).mockRejectedValue(new ApiError(403, "Forbidden", JSON.stringify({
      code: "PERMISSION_DENIED", reason: "scan_block_release_forbidden",
      detail: "Anh chị không có quyền cho quét lại ticket này.",
    })));
    renderAction(approvalWith(ACTIVE));
    fireEvent.click(screen.getByRole("button", { name: "Cho quét lại ticket TADS-67139" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cho quét lại" }));
    expect((await screen.findByRole("alert")).textContent).toContain("không có quyền cho quét lại ticket này");
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("409 (phiếu không còn bị từ chối / chặn đã đổi) ⇒ lỗi + đọc lại danh sách", async () => {
    vi.mocked(approvalsApi.releaseScanBlock).mockRejectedValue(new ApiError(409, "Conflict", "{}"));
    const { invalidate } = renderAction(approvalWith(ACTIVE));
    fireEvent.click(screen.getByRole("button", { name: "Cho quét lại ticket TADS-67139" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cho quét lại" }));
    expect((await screen.findByRole("alert")).textContent).toContain("đã được xử lý hoặc đã có lần mới thay thế");
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["approvals"] });
  });

  it("Huỷ ⇒ đóng hộp, không gọi API", () => {
    renderAction(approvalWith(ACTIVE));
    fireEvent.click(screen.getByRole("button", { name: "Cho quét lại ticket TADS-67139" }));
    fireEvent.click(screen.getByRole("button", { name: "Huỷ" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(approvalsApi.releaseScanBlock).not.toHaveBeenCalled();
  });
});
