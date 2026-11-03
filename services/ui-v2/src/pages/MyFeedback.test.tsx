/**
 * platform-feedback R-9…R-11 — "Báo cáo của tôi": loading / empty / error / list, chip trạng thái dùng token
 * ngữ nghĩa, "Xem thêm" theo cursor, chi tiết (Modal) với dòng thời gian + link tải tệp, trả lời (+ tệp) làm
 * mới chi tiết và danh sách, báo cáo đã đóng không có form trả lời.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { ApiError } from "@/lib/http";
import { FEEDBACK_KEYS } from "@/components/feedback/useFeedbackSettings";
import type { Feedback, FeedbackDetail, FeedbackSettings, FeedbackSummary } from "@/lib/feedbackTypes";

vi.mock("@/lib/feedbackApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/feedbackApi")>();
  return {
    ...actual,
    feedbackApi: { ...actual.feedbackApi, settings: vi.fn(), listMine: vi.fn(), get: vi.fn(), reply: vi.fn() },
  };
});

const { feedbackApi } = await import("@/lib/feedbackApi");
const { MyFeedbackPage } = await import("@/pages/MyFeedback");

const SETTINGS: FeedbackSettings = {
  enabled: true,
  limits: { max_files: 5, max_total_bytes: 52428800, max_description: 4000, max_reply: 1500, max_recording_seconds: 60, attachment_retention_days: 90, closed_retention_days: 30, allowed_types: ["image/png", ".log"] },
};

function fb(over: Partial<Feedback> = {}): Feedback {
  return {
    feedback_id: "fb_0000000000000001", code: "FB-0001", tenant_id: "t", reporter_sub: "u",
    category: "bug", severity: "major", status: "received", description: "Bảng không tải", context: {},
    ai_category: null, ai_summary: null, jira_key: null,
    created_at: "2026-11-03T08:00:00Z", updated_at: "2026-11-03T09:00:00Z", ...over,
  };
}

/** Mục danh sách: `FeedbackSummary` = `Feedback` bỏ `context` (review finding 9 — list projection). */
function summary(over: Partial<FeedbackSummary> = {}): FeedbackSummary {
  const full: Partial<Feedback> = fb(over);
  delete full.context;
  return full as FeedbackSummary;
}

function detail(over: Partial<Feedback> = {}): FeedbackDetail {
  const feedback = fb(over);
  return {
    feedback,
    events: [
      { event_id: "fbe_1", feedback_id: feedback.feedback_id, actor_kind: "reporter", kind: "created", from_status: null, to_status: "received", body: null, created_at: "2026-11-03T08:00:00Z" },
      { event_id: "fbe_2", feedback_id: feedback.feedback_id, actor_kind: "team", kind: "status_changed", from_status: "received", to_status: "need_info", body: null, created_at: "2026-11-03T08:30:00Z" },
      { event_id: "fbe_3", feedback_id: feedback.feedback_id, actor_kind: "team", kind: "reply", from_status: null, to_status: null, body: "Gửi thêm ảnh giúp em", created_at: "2026-11-03T08:31:00Z" },
    ],
    attachments: [
      { attachment_id: "fba_1", feedback_id: feedback.feedback_id, event_id: "fbe_1", kind: "screenshot", file_name: "screenshot.png", content_type: "image/png", size_bytes: 2048, created_at: "2026-11-03T08:00:00Z" },
    ],
    expired_attachments: 0,
  };
}

function renderAt(path: string): QueryClient {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/feedback" element={<MyFeedbackPage />} />
          <Route path="/feedback/:feedbackId" element={<MyFeedbackPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return client;
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(feedbackApi.settings).mockResolvedValue(SETTINGS);
});

describe("danh sách", () => {
  it("đang tải ⇒ spinner", () => {
    vi.mocked(feedbackApi.listMine).mockReturnValue(new Promise(() => {}));
    renderAt("/feedback");
    expect(screen.getByRole("heading", { name: "Báo cáo của tôi" })).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("Đang tải báo cáo");
  });

  it("trống ⇒ EmptyState", async () => {
    vi.mocked(feedbackApi.listMine).mockResolvedValue({ items: [], next_cursor: null, has_more: false });
    renderAt("/feedback");
    expect(await screen.findByText("Bạn chưa gửi báo cáo nào")).toBeTruthy();
  });

  it("lỗi ⇒ ErrorNote với câu chung", async () => {
    vi.mocked(feedbackApi.listMine).mockRejectedValue(new TypeError("network"));
    renderAt("/feedback");
    expect((await screen.findByRole("alert")).textContent).toBe("Không tải được danh sách báo cáo.");
  });

  it("có dữ liệu ⇒ mã (link), loại, chip trạng thái token ngữ nghĩa, cập nhật; 'Xem thêm' gửi cursor", async () => {
    vi.mocked(feedbackApi.listMine)
      .mockResolvedValueOnce({ items: [summary(), summary({ feedback_id: "fb_0000000000000002", code: "FB-0002", status: "need_info", category: "suggestion" })], next_cursor: "c2", has_more: true })
      .mockResolvedValueOnce({ items: [summary({ feedback_id: "fb_0000000000000003", code: "FB-0003", status: "resolved" })], next_cursor: null, has_more: false });
    renderAt("/feedback");
    const table = await screen.findByRole("table", { name: "Danh sách báo cáo của tôi" });
    expect(within(table).getByRole("link", { name: "FB-0001" }).getAttribute("href")).toBe("/feedback/fb_0000000000000001");
    expect(within(table).getByText("Góp ý")).toBeTruthy();
    const needInfo = within(table).getByText("Cần thêm thông tin");
    expect(needInfo.className).toContain("bg-status-warn-bg");
    expect(needInfo.className).toContain("text-status-warn");
    expect(needInfo.className).not.toMatch(/\b(bg|text)-(red|green|yellow|blue|gray|amber)-\d/);

    fireEvent.click(screen.getByRole("button", { name: "Xem thêm" }));
    expect(await within(table).findByText("FB-0003")).toBeTruthy();
    expect(vi.mocked(feedbackApi.listMine).mock.calls[1]![0]).toEqual({ cursor: "c2" });
    expect(within(table).getByText("Đã xử lý").className).toContain("bg-status-ok-bg");
    await waitFor(() => expect(screen.queryByRole("button", { name: "Xem thêm" })).toBeNull());
  });
});

describe("chi tiết /feedback/:feedbackId", () => {
  beforeEach(() => {
    vi.mocked(feedbackApi.listMine).mockResolvedValue({ items: [summary()], next_cursor: null, has_more: false });
  });

  it("Modal có dòng thời gian (đổi trạng thái, trả lời team) + link tải tệp qua BFF", async () => {
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ status: "need_info" }));
    renderAt("/feedback/fb_0000000000000001");
    const dialog = await screen.findByRole("dialog", { name: "Báo cáo FB-0001" });
    expect(feedbackApi.get).toHaveBeenCalledWith("fb_0000000000000001");
    expect(within(dialog).getByText("Đã gửi báo cáo")).toBeTruthy();
    expect(within(dialog).getByText("Đổi trạng thái: Đã nhận → Cần thêm thông tin")).toBeTruthy();
    expect(within(dialog).getByText("Gửi thêm ảnh giúp em")).toBeTruthy();
    expect(within(dialog).getAllByText("Team AI").length).toBeGreaterThan(0);
    const link = within(dialog).getByRole("link", { name: /Tải screenshot\.png/ });
    expect(link.getAttribute("href")).toBe("/bff/api/feedback/fb_0000000000000001/attachments/fba_1");
    expect(within(dialog).getByText(/Team AI cần thêm thông tin/)).toBeTruthy();
    expect(within(dialog).queryByText(/hết hạn lưu/)).toBeNull(); // expired_attachments = 0 ⇒ không hiện
  });

  it("có tệp đã hết hạn lưu ⇒ một dòng báo số tệp đã xoá (R-16)", async () => {
    vi.mocked(feedbackApi.get).mockResolvedValue({ ...detail(), expired_attachments: 2 });
    renderAt("/feedback/fb_0000000000000001");
    const dialog = await screen.findByRole("dialog", { name: "Báo cáo FB-0001" });
    expect(within(dialog).getByText("2 tệp đã hết hạn lưu và đã được xoá.")).toBeTruthy();
  });

  it("trả lời (+ tệp) gửi body/files rồi tải lại chi tiết và danh sách", async () => {
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ status: "need_info" }));
    vi.mocked(feedbackApi.reply).mockResolvedValue(detail().events[2]!);
    renderAt("/feedback/fb_0000000000000001");
    const dialog = await screen.findByRole("dialog");
    const send = (await within(dialog).findByRole("button", { name: "Gửi trả lời" })) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    fireEvent.change(within(dialog).getByLabelText("Trả lời team AI"), { target: { value: "Đây ạ" } });
    const input = dialog.querySelector<HTMLInputElement>('input[data-testid$="-reply-file-input"]')!;
    fireEvent.change(input, { target: { files: [new File(["x"], "b.png", { type: "image/png" })] } });
    fireEvent.click(send);
    await waitFor(() => expect(feedbackApi.reply).toHaveBeenCalled());
    const [id, form] = vi.mocked(feedbackApi.reply).mock.calls[0]!;
    expect(id).toBe("fb_0000000000000001");
    expect(form.get("body")).toBe("Đây ạ");
    expect(form.getAll("files").map((f) => (f as File).name)).toEqual(["b.png"]);
    await waitFor(() => expect(feedbackApi.get).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(feedbackApi.listMine).toHaveBeenCalledTimes(2));
    expect(await within(dialog).findByText("Đã gửi trả lời.")).toBeTruthy();
  });

  it("độ dài trả lời lấy từ settings.limits.max_reply, không hardcode (review finding 10)", async () => {
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ status: "need_info" }));
    renderAt("/feedback/fb_0000000000000001");
    const dialog = await screen.findByRole("dialog");
    const box = (await within(dialog).findByLabelText("Trả lời team AI")) as HTMLTextAreaElement;
    expect(box.maxLength).toBe(SETTINGS.limits.max_reply);
    expect(within(dialog).getByText(/Tối đa 1[.,]?500 ký tự/)).toBeTruthy();
  });

  it("trả lời bị 409 ⇒ câu của backend", async () => {
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ status: "resolved" }));
    vi.mocked(feedbackApi.reply).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      detail: { error: "FEEDBACK_ILLEGAL_TRANSITION", detail: "Báo cáo đã đóng" },
    })));
    renderAt("/feedback/fb_0000000000000001");
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(await within(dialog).findByLabelText("Trả lời team AI"), { target: { value: "x" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Gửi trả lời" }));
    expect((await within(dialog).findByRole("alert")).textContent).toBe("Báo cáo đã đóng");
  });

  it("báo cáo đã đóng ⇒ không có form trả lời", async () => {
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ status: "closed" }));
    renderAt("/feedback/fb_0000000000000001");
    const dialog = await screen.findByRole("dialog", { name: "Báo cáo FB-0001" });
    expect(within(dialog).getByText(/Báo cáo đã đóng — không trả lời thêm được/)).toBeTruthy();
    expect(within(dialog).queryByLabelText("Trả lời team AI")).toBeNull();
  });

  /**
   * Kill switch trên form trả lời (review pass 3, issue 4): React Query giữ `settings.data` cũ khi refetch
   * lỗi, nên cổng phải là `isFeedbackEnabled` — 404/403 dứt khoát ẩn form, 5xx nhất thời giữ nguyên form.
   */
  async function refetchSettingsWith(client: QueryClient, error: Error) {
    vi.mocked(feedbackApi.settings).mockRejectedValue(error);
    await act(async () => {
      await client.refetchQueries({ queryKey: FEEDBACK_KEYS.settings });
    });
    expect(client.getQueryState(FEEDBACK_KEYS.settings)?.error).toBe(error);
    expect(client.getQueryData(FEEDBACK_KEYS.settings)).toEqual(SETTINGS);
  }

  it("settings 200 rồi refetch 404 FEEDBACK_DISABLED ⇒ form trả lời ẩn", async () => {
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ status: "need_info" }));
    const client = renderAt("/feedback/fb_0000000000000001");
    const dialog = await screen.findByRole("dialog", { name: "Báo cáo FB-0001" });
    expect(await within(dialog).findByLabelText("Trả lời team AI")).toBeTruthy();
    await refetchSettingsWith(client, new ApiError(404, "Not Found", JSON.stringify({
      detail: { error: "FEEDBACK_DISABLED", detail: "Tính năng báo lỗi đang tắt" },
    })));
    await waitFor(() => expect(within(dialog).queryByLabelText("Trả lời team AI")).toBeNull());
    expect(within(dialog).queryByRole("button", { name: "Gửi trả lời" })).toBeNull();
    // Phần còn lại của chi tiết vẫn hiện.
    expect(within(dialog).getByText("Gửi thêm ảnh giúp em")).toBeTruthy();
  });

  it("settings 200 rồi refetch 500 ⇒ form trả lời vẫn hiện", async () => {
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ status: "need_info" }));
    const client = renderAt("/feedback/fb_0000000000000001");
    const dialog = await screen.findByRole("dialog", { name: "Báo cáo FB-0001" });
    expect(await within(dialog).findByLabelText("Trả lời team AI")).toBeTruthy();
    await refetchSettingsWith(client, new ApiError(500, "Internal Server Error", ""));
    expect(within(dialog).getByLabelText("Trả lời team AI")).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: "Gửi trả lời" })).toBeTruthy();
  });

  it("404 (không phải của mình) ⇒ lỗi trong Modal; đóng ⇒ về /feedback", async () => {
    vi.mocked(feedbackApi.get).mockRejectedValue(new ApiError(404, "Not Found", JSON.stringify({
      detail: { error: "FEEDBACK_NOT_FOUND", detail: "Không tìm thấy báo cáo" },
    })));
    renderAt("/feedback/fb_0000000000000009");
    const dialog = await screen.findByRole("dialog", { name: "Chi tiết báo cáo" });
    expect((await within(dialog).findByRole("alert")).textContent).toBe("Không tìm thấy báo cáo");
    fireEvent.click(within(dialog).getByRole("button", { name: "Đóng" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getByRole("heading", { name: "Báo cáo của tôi" })).toBeTruthy();
  });
});
