/**
 * Khu "Xác nhận gửi biểu mẫu trên máy" (spec mcp-enablement R-13). Mỗi case khoá
 * một hành vi ở ranh giới với `POST /devices/write-confirmations/{id}/decide`:
 *
 *  • tóm tắt hiện ĐỦ (quy trình, bước, trang, máy, mọi ô) và ô nhạy cảm bị che;
 *  • Xác nhận gửi đúng `{decision:"confirm", standing:false}`;
 *  • ô "Tự duyệt các lần sau" gửi `standing:true` và CHỈ hiện khi `standing_allowed`;
 *  • Huỷ gửi `{decision:"cancel"}`;
 *  • chỉ xin danh sách đang chờ của máy mình.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { WriteConfirmationsSection } from "@/components/devices/WriteConfirmationsSection";
import { deviceWriteApi, type DeviceWriteConfirmation } from "@/lib/deviceWriteApi";

vi.mock("@/lib/deviceWriteApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/deviceWriteApi")>();
  return {
    ...actual,
    deviceWriteApi: {
      listConfirmations: vi.fn(), decide: vi.fn(), listStanding: vi.fn(), revokeStanding: vi.fn(),
    },
  };
});

function confirmation(over: Partial<DeviceWriteConfirmation> = {}): DeviceWriteConfirmation {
  return {
    confirmation_id: "dwc_0123abcd",
    job_id: "ej_1",
    run_id: "run_1",
    step_id: "submit_invoice",
    device_id: "dev_1",
    device_name: "Laptop công ty",
    user_sub: "finance.lead",
    workflow_id: "wf_1",
    level: 3,
    status: "pending",
    mode: "manual",
    standing_id: null,
    summary: {
      workflow_id: "wf_1",
      workflow_name: "Nộp hoá đơn đầu vào",
      step_name: "Gửi biểu mẫu kê khai",
      origin: "https://portal.example.test",
      page_url: "https://portal.example.test/form",
      fields: [
        { seq: 3, label: "Mã số thuế", value: "0101234567", sensitive: false },
        { seq: 4, label: "Mật khẩu ký số", value: null, sensitive: true },
        { seq: 5, label: "Ghi chú", value: "", sensitive: false },
      ],
    },
    summary_hash: "a".repeat(64),
    decided_by: null,
    decided_at: null,
    reason: null,
    expires_at: "2026-10-21T10:10:00Z",
    created_at: "2026-10-21T10:00:00Z",
    standing_allowed: true,
    ...over,
  };
}

function renderSection() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <WriteConfirmationsSection />
    </QueryClientProvider>,
  );
}

const card = () => screen.findByRole("region", { name: /Nộp hoá đơn đầu vào · Gửi biểu mẫu kê khai/ });

beforeEach(() => {
  vi.mocked(deviceWriteApi.listConfirmations).mockReset().mockResolvedValue({ items: [confirmation()] });
  vi.mocked(deviceWriteApi.decide).mockReset().mockResolvedValue(confirmation({ status: "confirmed" }));
});

describe("Xác nhận gửi biểu mẫu trên máy", () => {
  it("chỉ xin các lần đang chờ của máy mình", async () => {
    renderSection();
    await card();
    expect(deviceWriteApi.listConfirmations).toHaveBeenCalledWith({ status: "pending", scope: "mine" });
  });

  it("hiện đủ tóm tắt: trang, máy, hạn, từng ô → giá trị; ô nhạy cảm bị che", async () => {
    renderSection();
    const c = await card();
    expect(within(c).getByText("https://portal.example.test")).toBeTruthy();
    expect(within(c).getByText("Laptop công ty")).toBeTruthy();
    expect(within(c).getByText(/Hết giờ chờ lúc/)).toBeTruthy();
    const rows = within(c).getAllByRole("row");
    expect(rows).toHaveLength(4); // header + 3 ô
    expect(within(rows[1]).getByText("Mã số thuế")).toBeTruthy();
    expect(within(rows[1]).getByText("0101234567")).toBeTruthy();
    expect(within(rows[2]).getByText("Mật khẩu ký số")).toBeTruthy();
    expect(within(rows[2]).getByText("•••• (ẩn)")).toBeTruthy();
    expect(within(rows[3]).getByText("(để trống)")).toBeTruthy();
  });

  it("Xác nhận gửi {decision:'confirm', standing:false}", async () => {
    renderSection();
    const c = await card();
    await userEvent.click(within(c).getByRole("button", { name: /^Xác nhận gửi biểu mẫu/ }));
    await waitFor(() =>
      expect(deviceWriteApi.decide).toHaveBeenCalledWith("dwc_0123abcd", { decision: "confirm", standing: false }));
    expect(await screen.findByText("Đã xác nhận — máy đang gửi biểu mẫu.")).toBeTruthy();
  });

  it("chọn 'Tự duyệt các lần sau' ⇒ standing:true + nhắc thu hồi ở Thiết bị", async () => {
    renderSection();
    const c = await card();
    await userEvent.click(within(c).getByRole("checkbox", { name: "Tự duyệt các lần sau cho quy trình này" }));
    expect(within(c).getByText(/Thu hồi bất cứ lúc nào ở trang “Thiết bị”/)).toBeTruthy();
    await userEvent.click(within(c).getByRole("button", { name: /^Xác nhận gửi biểu mẫu/ }));
    await waitFor(() =>
      expect(deviceWriteApi.decide).toHaveBeenCalledWith("dwc_0123abcd", { decision: "confirm", standing: true }));
  });

  it("standing_allowed=false ⇒ không có ô tự duyệt", async () => {
    vi.mocked(deviceWriteApi.listConfirmations).mockResolvedValue({
      items: [confirmation({ standing_allowed: false })],
    });
    renderSection();
    const c = await card();
    expect(within(c).queryByRole("checkbox")).toBeNull();
  });

  it("Huỷ gửi {decision:'cancel'}", async () => {
    renderSection();
    const c = await card();
    await userEvent.click(within(c).getByRole("button", { name: /^Huỷ gửi biểu mẫu/ }));
    await waitFor(() =>
      expect(deviceWriteApi.decide).toHaveBeenCalledWith("dwc_0123abcd", { decision: "cancel" }));
    expect(await screen.findByText(/Đã huỷ — máy sẽ không gửi/)).toBeTruthy();
  });

  it("không có gì chờ ⇒ trạng thái trống", async () => {
    vi.mocked(deviceWriteApi.listConfirmations).mockResolvedValue({ items: [] });
    renderSection();
    const empty = await screen.findByText("Không có biểu mẫu nào đang chờ bạn xác nhận.");
    // U-6: một dòng chữ nhạt, không còn khung EmptyState + đoạn giới thiệu + gợi ý.
    expect(empty.tagName).toBe("P");
    expect(empty.className).toContain("text-muted");
    expect(screen.queryByText(/Nhân viên số đã điền xong biểu mẫu/)).toBeNull();
    expect(screen.queryByText(/Khi một bước/)).toBeNull();
  });

  it("lỗi tải ⇒ có nút Thử lại gọi tải lại danh sách", async () => {
    vi.mocked(deviceWriteApi.listConfirmations).mockReset().mockRejectedValueOnce(new Error("boom"))
      .mockResolvedValue({ items: [] });
    renderSection();
    await userEvent.click(await screen.findByRole("button", { name: "Thử lại" }));
    await waitFor(() => expect(deviceWriteApi.listConfirmations).toHaveBeenCalledTimes(2));
  });
});
describe("Gập khu xác nhận (spec approval-ux-wave-3 B-2)", () => {
  const toggle = (name: RegExp) => screen.findByRole("button", { name });

  it("không có yêu cầu chờ ⇒ gập một dòng (nút mở, aria-expanded=false), bấm mở ra", async () => {
    vi.mocked(deviceWriteApi.listConfirmations).mockResolvedValue({ items: [] });
    renderSection();
    const btn = await toggle(/^Mở khu xác nhận gửi biểu mẫu trên máy/);
    expect(btn.getAttribute("aria-expanded")).toBe("false");
    expect(screen.getByRole("heading", { name: /Xác nhận gửi biểu mẫu trên máy/ })).toBeTruthy();
    expect(document.getElementById("dwc-body")?.hidden).toBe(true);
    await userEvent.click(btn);
    const open = await toggle(/^Gập khu xác nhận gửi biểu mẫu trên máy/);
    expect(open.getAttribute("aria-expanded")).toBe("true");
    expect(document.getElementById("dwc-body")?.hidden).toBe(false);
    expect(screen.getByText("Không có biểu mẫu nào đang chờ bạn xác nhận.")).toBeTruthy();
  });

  it("có yêu cầu chờ ⇒ mở sẵn; người dùng gập lại thì theo người dùng", async () => {
    renderSection();
    await card();
    const btn = await toggle(/^Gập khu xác nhận gửi biểu mẫu trên máy/);
    expect(btn.getAttribute("aria-expanded")).toBe("true");
    await userEvent.click(btn);
    expect((await toggle(/^Mở khu xác nhận gửi biểu mẫu trên máy/)).getAttribute("aria-expanded")).toBe("false");
    expect(document.getElementById("dwc-body")?.hidden).toBe(true);
  });
});
