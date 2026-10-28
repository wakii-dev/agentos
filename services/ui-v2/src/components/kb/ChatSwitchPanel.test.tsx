/**
 * Sub-tab Kill switch (spec kb-doc-faq-lifecycle v2 R-41, R-40; nghiệm thu §6 #5, #6, #7).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ChatSwitchPanel } from "@/components/kb/ChatSwitchPanel";
import { ChatSwitchBanner } from "@/components/kb/ChatSwitchBanner";
import { kbChatSwitchApi } from "@/lib/kbChatSwitchApi";
import { ApiError } from "@/lib/http";
import type { KbChatSwitchState } from "@/lib/kbChatSwitchTypes";

vi.mock("@/lib/kbChatSwitchApi", async (orig) => {
  const actual = await orig<typeof import("@/lib/kbChatSwitchApi")>();
  return {
    ...actual,
    kbChatSwitchApi: {
      getSwitch: vi.fn(), getNotice: vi.fn(), turnOff: vi.fn(), turnOn: vi.fn(),
      putMessage: vi.fn(), listLog: vi.fn(),
    },
  };
});
const caps = vi.hoisted(() => ({ granted: new Set<string>(["kb.admin", "kb.config"]) }));
vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: (k: string) => caps.granted.has(k), resolved: true, loading: false, username: "admin.a" }),
  useCapability: (k: string) => ({ allowed: caps.granted.has(k), resolved: true, loading: false }),
}));

const api = vi.mocked(kbChatSwitchApi);
const MSG = "Trợ lý hỏi đáp đang tạm dừng.";

const state = (over: Partial<KbChatSwitchState> = {}): KbChatSwitchState => ({
  state: "on", message: MSG, contact: "Phòng Nhân sự · ext 1010", reason: null,
  changed_by: null, changed_at: null, row_version: 3, seeded: true, ...over,
});
const OFF = state({
  state: "off", reason: "Kiểm thử quy trình", changed_by: "admin.a", changed_at: "2026-10-20T07:02:00Z", row_version: 4,
});
const apiErr = (status: number, detail: Record<string, unknown>) =>
  new ApiError(status, "err", JSON.stringify({ detail }));

function renderNode(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  caps.granted = new Set(["kb.admin", "kb.config"]);
  api.getSwitch.mockResolvedValue(state());
  api.listLog.mockResolvedValue({ entries: [], next_cursor: null, has_more: false });
});
afterEach(() => vi.restoreAllMocks());

describe("Trạng thái + hộp thoại Tắt (R-40 lý do + xác nhận)", () => {
  it("đang hoạt động ⇒ nhãn + nút Tắt; tắt bị chặn khi thiếu lý do / chưa tick", async () => {
    const user = userEvent.setup();
    renderNode(<ChatSwitchPanel />);
    expect(await screen.findByText("● Đang hoạt động")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "⏻ Tắt chatbot ngay" }));
    const dialog = screen.getByRole("dialog", { name: "Tắt chatbot" });
    expect(within(dialog).getByText(`“${MSG}”`)).toBeTruthy();

    await user.click(within(dialog).getByRole("button", { name: "⏻ Tắt chatbot" }));
    expect(within(dialog).getByRole("alert").textContent).toContain("Nhập lý do tắt.");
    await user.type(within(dialog).getByLabelText(/Lý do tắt/), "Sự cố trả lời sai");
    await user.click(within(dialog).getByRole("button", { name: "⏻ Tắt chatbot" }));
    expect(within(dialog).getByRole("alert").textContent).toContain("Tick xác nhận");
    expect(api.turnOff).not.toHaveBeenCalled();
  });

  it("đủ lý do + tick ⇒ gửi confirm:true + row_version; trạng thái đổi ngay", async () => {
    const user = userEvent.setup();
    api.turnOff.mockResolvedValue(OFF);
    renderNode(<ChatSwitchPanel />);
    await user.click(await screen.findByRole("button", { name: "⏻ Tắt chatbot ngay" }));
    const dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText(/Lý do tắt/), "  Sự cố trả lời sai ");
    await user.click(within(dialog).getByRole("checkbox"));
    await user.click(within(dialog).getByRole("button", { name: "⏻ Tắt chatbot" }));
    await waitFor(() => expect(api.turnOff).toHaveBeenCalledWith({ reason: "Sự cố trả lời sai", confirm: true, row_version: 3 }));
    expect(await screen.findByText("⏻ Đang tắt")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("status").textContent).toContain("Đã tắt chatbot");
    expect(screen.getByRole("button", { name: "▶ Bật lại chatbot" })).toBeTruthy();
  });

  it("đang tắt ⇒ người tắt, lý do; Bật lại gửi ghi chú tuỳ chọn", async () => {
    const user = userEvent.setup();
    api.getSwitch.mockResolvedValue(OFF);
    api.turnOn.mockResolvedValue(state({ row_version: 5 }));
    renderNode(<ChatSwitchPanel />);
    expect(await screen.findByText(/Lý do: Kiểm thử quy trình/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "▶ Bật lại chatbot" }));
    const dialog = screen.getByRole("dialog", { name: "Bật lại chatbot" });
    await user.click(within(dialog).getByRole("button", { name: "▶ Bật lại" }));
    await waitFor(() => expect(api.turnOn).toHaveBeenCalledWith({ note: null, row_version: 4 }));
    expect(await screen.findByText("● Đang hoạt động")).toBeTruthy();
  });

  it("409 STALE_VERSION ⇒ đóng hộp, báo câu của server, nạp lại trạng thái", async () => {
    const user = userEvent.setup();
    api.turnOff.mockRejectedValue(apiErr(409, {
      error: "STALE_VERSION", code: "STALE_VERSION", edited_by: "admin.b", updated_at: "", current_row_version: 4,
      message_vi: "Công tắc vừa được admin.b đổi.",
    }));
    renderNode(<ChatSwitchPanel />);
    await user.click(await screen.findByRole("button", { name: "⏻ Tắt chatbot ngay" }));
    const dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText(/Lý do tắt/), "x");
    await user.click(within(dialog).getByRole("checkbox"));
    api.getSwitch.mockResolvedValue(OFF);
    await user.click(within(dialog).getByRole("button", { name: "⏻ Tắt chatbot" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Công tắc vừa được admin.b đổi.");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(await screen.findByText("⏻ Đang tắt")).toBeTruthy();
    expect(api.getSwitch).toHaveBeenCalledTimes(2);
  });
});

describe("Quyền (§6 #5)", () => {
  it("không có kb.config ⇒ chỉ xem: không nút Tắt/Lưu, ô khoá", async () => {
    caps.granted = new Set(["kb.admin"]);
    renderNode(<ChatSwitchPanel />);
    expect(await screen.findByText(/Chỉ xem/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Tắt chatbot/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Lưu thông báo" })).toBeNull();
    expect((screen.getByLabelText(/Nội dung thông báo/) as HTMLTextAreaElement).disabled).toBe(true);
  });

  it("403 khi đọc ⇒ câu không có quyền xem", async () => {
    api.getSwitch.mockRejectedValue(new ApiError(403, "Forbidden", JSON.stringify({ code: "PERMISSION_DENIED", permission: "kb.admin" })));
    renderNode(<ChatSwitchPanel />);
    expect((await screen.findByRole("alert")).textContent).toContain("không có quyền xem công tắc chatbot");
  });
});

describe("Thông báo + xem trước", () => {
  it("xem trước đổi theo từng phím; rỗng ⇒ chặn; Lưu gửi row_version", async () => {
    const user = userEvent.setup();
    api.putMessage.mockResolvedValue(state({ message: "Tạm dừng bảo trì", contact: "", row_version: 4 }));
    renderNode(<ChatSwitchPanel />);
    const box = await screen.findByLabelText(/Nội dung thông báo/);
    const preview = screen.getByRole("note", { name: "Xem trước thông báo" });
    await user.clear(box);
    await user.click(screen.getByRole("button", { name: "Lưu thông báo" }));
    expect(screen.getByRole("alert").textContent).toContain("không được để trống");
    await user.type(box, "Tạm dừng bảo trì");
    await user.clear(screen.getByLabelText("Đầu mối liên hệ"));
    expect(preview.textContent).toContain("Tạm dừng bảo trì");
    expect(preview.textContent).toContain("Liên hệ: —");
    await user.click(screen.getByRole("button", { name: "Lưu thông báo" }));
    await waitFor(() => expect(api.putMessage).toHaveBeenCalledWith({ message: "Tạm dừng bảo trì", contact: "", row_version: 3 }));
    expect(await screen.findByText("Đã lưu thông báo.")).toBeTruthy();
  });

  it("409 STALE_VERSION ⇒ giữ bản nháp, báo lỗi, lần Lưu sau mang row_version mới", async () => {
    const user = userEvent.setup();
    api.putMessage.mockRejectedValueOnce(apiErr(409, {
      error: "STALE_VERSION", code: "STALE_VERSION", edited_by: "admin.b", updated_at: "", current_row_version: 7, message_vi: "Đã có người sửa.",
    }));
    renderNode(<ChatSwitchPanel />);
    const box = await screen.findByLabelText(/Nội dung thông báo/);
    await user.type(box, " Mới");
    api.getSwitch.mockResolvedValue(state({ row_version: 7 }));
    await user.click(screen.getByRole("button", { name: "Lưu thông báo" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Đã có người sửa.");
    expect((box as HTMLTextAreaElement).value).toBe(`${MSG} Mới`);
    api.putMessage.mockResolvedValue(state({ message: `${MSG} Mới`, row_version: 8 }));
    await waitFor(() => expect(api.getSwitch).toHaveBeenCalledTimes(2));
    await user.click(screen.getByRole("button", { name: "Lưu thông báo" }));
    await waitFor(() => expect(api.putMessage).toHaveBeenLastCalledWith(expect.objectContaining({ row_version: 7 })));
  });
});

describe("Nhật ký (R-40 #7, cursor)", () => {
  it("hiện ai / lúc nào / lý do; Xem thêm xin trang sau bằng next_cursor", async () => {
    const user = userEvent.setup();
    api.listLog
      .mockResolvedValueOnce({
        entries: [{ id: 2, action: "on", actor: "admin.a", created_at: "2026-10-20T07:10:00Z", reason: null, note: "Hoàn tất kiểm thử" }],
        next_cursor: "c1", has_more: true,
      })
      .mockResolvedValueOnce({
        entries: [{ id: 1, action: "off", actor: "admin.a", created_at: "2026-10-20T07:02:00Z", reason: "Kiểm thử", note: null }],
        next_cursor: null, has_more: false,
      });
    renderNode(<ChatSwitchPanel />);
    expect(await screen.findByText("Hoàn tất kiểm thử")).toBeTruthy();
    expect(screen.getByText("Bật lại")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Xem thêm" }));
    expect(await screen.findByText("Kiểm thử")).toBeTruthy();
    expect(api.listLog).toHaveBeenLastCalledWith({ cursor: "c1" });
    expect(screen.queryByRole("button", { name: "Xem thêm" })).toBeNull();
  });
});

describe("Dải đỏ (R-41)", () => {
  it("đang hoạt động ⇒ không vẽ gì", async () => {
    const { container } = renderNode(<ChatSwitchBanner onOpen={() => {}} />);
    await waitFor(() => expect(api.getSwitch).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });

  it("đang tắt ⇒ người tắt + lý do; Quản trị: “Mở Kill switch để bật lại”", async () => {
    const user = userEvent.setup();
    const onOpen = vi.fn();
    api.getSwitch.mockResolvedValue(OFF);
    renderNode(<ChatSwitchBanner onOpen={onOpen} />);
    const bar = await screen.findByRole("alert");
    expect(bar.textContent).toContain("Chatbot đang TẮT");
    expect(bar.textContent).toContain("Tắt bởi admin.a");
    expect(bar.textContent).toContain("Lý do: Kiểm thử quy trình");
    await user.click(within(bar).getByRole("button", { name: "Mở Kill switch để bật lại" }));
    expect(onOpen).toHaveBeenCalledTimes(1);
  });

  it("vai khác ⇒ “Xem chi tiết”", async () => {
    caps.granted = new Set(["kb.admin"]);
    api.getSwitch.mockResolvedValue(OFF);
    renderNode(<ChatSwitchBanner onOpen={() => {}} />);
    expect(await screen.findByRole("button", { name: "Xem chi tiết" })).toBeTruthy();
  });
});
