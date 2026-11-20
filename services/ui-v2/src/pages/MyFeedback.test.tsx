/**
 * platform-feedback R-9…R-11 — "Báo cáo của tôi": loading / empty / error / list, chip trạng thái dùng token
 * ngữ nghĩa, "Xem thêm" theo cursor, chi tiết (Modal) với dòng thời gian + link tải tệp, trả lời (+ tệp) làm
 * mới chi tiết và danh sách, báo cáo đã đóng không có form trả lời.
 * 1c/1d (R-21…R-23): tab "Của mảng" chỉ khi có `feedback.view_domain`; lead xem báo cáo người khác ⇒ không có
 * form trả lời; nút "Xuất Excel" chỉ khi có `feedback.triage`, 422 quá trần hiện câu của server.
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
    feedbackApi: {
      ...actual.feedbackApi, settings: vi.fn(), listMine: vi.fn(), listDomain: vi.fn(), listTriage: vi.fn(), exportFile: vi.fn(), update: vi.fn(),
      get: vi.fn(), reply: vi.fn(),
    },
  };
});

/** `/auth/me` đã tính: capabilities + username (CÙNG query với nav). Mặc định: người báo thường, user "u". */
const me = vi.hoisted(() => ({ caps: [] as string[], username: "u" as string | null }));
vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({
    // Như hook thật: fail-OPEN khi chưa biết capabilities — trang phải tự đòi `resolved`.
    can: (perm: string) => (me.caps.length > 0 ? me.caps.includes(perm) : true),
    resolved: me.caps.length > 0,
    loading: false,
    username: me.username,
  }),
}));

// `saveExportFile` chạm DOM download — chặn để khẳng định "đã xin đúng tệp".
vi.mock("@/lib/fileDownload", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/fileDownload")>();
  return { ...actual, saveExportFile: vi.fn() };
});
const { saveExportFile } = await import("@/lib/fileDownload");

const { feedbackApi } = await import("@/lib/feedbackApi");
const { MyFeedbackPage } = await import("@/pages/MyFeedback");

const SETTINGS: FeedbackSettings = {
  enabled: true,
  // Như server (`feedback.TRANSITIONS`) — đủ cho khối "Xử lý (team AI)".
  transitions: {
    received: ["triaging", "need_info", "in_progress", "resolved", "not_a_bug", "duplicate", "closed"],
    need_info: ["triaging", "in_progress", "resolved", "not_a_bug", "duplicate", "closed"],
    closed: ["triaging"],
  },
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
  me.caps = ["feedback.submit"];
  me.username = "u";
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

describe("1c — tab \"Của mảng\" (R-21)", () => {
  beforeEach(() => {
    vi.mocked(feedbackApi.listMine).mockResolvedValue({ items: [summary()], next_cursor: null, has_more: false });
    vi.mocked(feedbackApi.listDomain).mockResolvedValue({
      items: [summary({ feedback_id: "fb_0000000000000077", code: "FB-0077", reporter_sub: "hr.operator1" })],
      next_cursor: null, has_more: false,
    });
    vi.mocked(feedbackApi.listTriage).mockResolvedValue({
      items: [summary({ feedback_id: "fb_0000000000000088", code: "FB-0088", reporter_sub: "lc.operator", tenant_id: "long_chau" })],
      next_cursor: null, has_more: false,
    });
  });

  it("không có feedback.view_domain ⇒ không có tab, không gọi /feedback/domain (kể cả ?tab=domain)", async () => {
    renderAt("/feedback?tab=domain");
    expect(await screen.findByRole("table", { name: "Danh sách báo cáo của tôi" })).toBeTruthy();
    expect(screen.queryByRole("tab", { name: "Của mảng" })).toBeNull();
    expect(screen.queryByRole("tablist")).toBeNull();
    expect(feedbackApi.listDomain).not.toHaveBeenCalled();
  });

  it("chưa biết capabilities (/auth/me lỗi) ⇒ fail-closed: không có tab", async () => {
    me.caps = [];
    renderAt("/feedback");
    expect(await screen.findByRole("table", { name: "Danh sách báo cáo của tôi" })).toBeTruthy();
    expect(screen.queryByRole("tab", { name: "Của mảng" })).toBeNull();
  });

  it("có quyền ⇒ tab gọi /feedback/domain với bộ lọc, có cột Người báo, link giữ ?tab=domain", async () => {
    me.caps = ["feedback.submit", "feedback.view_domain"];
    renderAt("/feedback");
    fireEvent.click(await screen.findByRole("tab", { name: "Của mảng" }));
    const table = await screen.findByRole("table", { name: "Danh sách báo cáo của mảng" });
    expect(vi.mocked(feedbackApi.listDomain).mock.calls[0]![0]).toEqual({ cursor: null });
    expect(within(table).getByText("hr.operator1")).toBeTruthy();
    expect(within(table).getByRole("link", { name: "FB-0077" }).getAttribute("href")).toBe("/feedback/fb_0000000000000077?tab=domain");
    expect(screen.getByRole("tab", { name: "Của mảng" }).getAttribute("aria-selected")).toBe("true");

    fireEvent.change(screen.getByLabelText("Trạng thái"), { target: { value: "need_info" } });
    await waitFor(() => expect(feedbackApi.listDomain).toHaveBeenLastCalledWith({ status: "need_info", cursor: null }));
    fireEvent.change(screen.getByLabelText("Loại"), { target: { value: "bug" } });
    await waitFor(() => expect(feedbackApi.listDomain).toHaveBeenLastCalledWith({ status: "need_info", category: "bug", cursor: null }));
  });

  it("feedback.view_all (R-24) ⇒ tab \"Tất cả\" dùng cùng /feedback/domain, không cần view_domain", async () => {
    me.caps = ["feedback.submit", "feedback.view_all"];
    renderAt("/feedback");
    fireEvent.click(await screen.findByRole("tab", { name: "Tất cả" }));
    expect(await screen.findByRole("table", { name: "Danh sách mọi báo cáo" })).toBeTruthy();
    expect(screen.getByText(/Mọi báo cáo của mọi mảng và pháp nhân/)).toBeTruthy();
    expect(screen.queryByRole("tab", { name: "Của mảng" })).toBeNull();
    expect(feedbackApi.listDomain).toHaveBeenCalled();
  });

  it("team AI (feedback.triage, R-25) ⇒ tab \"Tất cả\" đọc /feedback/triage, mở báo cáo người khác vẫn trả lời được", async () => {
    me.caps = ["feedback.submit", "feedback.triage"];
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ code: "FB-0088", status: "need_info", reporter_sub: "lc.operator" }));
    renderAt("/feedback");
    fireEvent.click(await screen.findByRole("tab", { name: "Tất cả" }));
    const table = await screen.findByRole("table", { name: "Danh sách mọi báo cáo" });
    expect(screen.getByText(/Mở một báo cáo để trả lời người báo/)).toBeTruthy();
    expect(within(table).getByText("lc.operator")).toBeTruthy();
    expect(vi.mocked(feedbackApi.listTriage).mock.calls[0]![0]).toEqual({ cursor: null });
    expect(feedbackApi.listDomain).not.toHaveBeenCalled();
    fireEvent.click(within(table).getByRole("link", { name: "FB-0088" }));
    const dialog = await screen.findByRole("dialog", { name: "Báo cáo FB-0088" });
    expect(await within(dialog).findByRole("button", { name: "Gửi trả lời" })).toBeTruthy();
  });

  it("lead mở báo cáo của người khác ⇒ trả lời được (R-27), người báo không ghi \"Bạn\"", async () => {
    me.caps = ["feedback.submit", "feedback.view_domain"];
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ status: "need_info", reporter_sub: "hr.operator1" }));
    renderAt("/feedback/fb_0000000000000001?tab=domain");
    const dialog = await screen.findByRole("dialog", { name: "Báo cáo FB-0001" });
    expect(await within(dialog).findByRole("button", { name: "Gửi trả lời" })).toBeTruthy();
    // Không phải người báo ⇒ nhãn trung tính, không nhắc "Team AI cần thêm thông tin" (review P2).
    expect(within(dialog).getByLabelText("Trả lời")).toBeTruthy();
    expect(within(dialog).queryByText(/Team AI cần thêm thông tin/)).toBeNull();
    expect(within(dialog).getByText("Người báo")).toBeTruthy();
    expect(within(dialog).queryByText("Bạn")).toBeNull();
    fireEvent.click(within(dialog).getByRole("button", { name: "Đóng" }));
    // Đóng ⇒ về đúng tab "Của mảng".
    expect(await screen.findByRole("table", { name: "Danh sách báo cáo của mảng" })).toBeTruthy();
  });

  it("lead mở báo cáo của CHÍNH mình (cả từ tab mảng) ⇒ vẫn trả lời được", async () => {
    me.caps = ["feedback.submit", "feedback.view_domain"];
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ status: "need_info", reporter_sub: "u" }));
    renderAt("/feedback/fb_0000000000000001?tab=domain");
    const dialog = await screen.findByRole("dialog", { name: "Báo cáo FB-0001" });
    expect(await within(dialog).findByLabelText("Trả lời team AI")).toBeTruthy();
  });

  it("team AI (R-28): khối Xử lý chỉ cho bước hợp lệ của server, gửi PATCH đúng khoá rồi báo đã cập nhật", async () => {
    me.caps = ["feedback.submit", "feedback.triage"];
    me.username = "admin.platform";
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ status: "need_info", reporter_sub: "hr.operator1" }));
    vi.mocked(feedbackApi.update).mockResolvedValue(detail().feedback);
    renderAt("/feedback/fb_0000000000000001");
    const dialog = await screen.findByRole("dialog", { name: "Báo cáo FB-0001" });
    const panel = await within(dialog).findByRole("region", { name: "Xử lý (team AI)" });
    const select = within(panel).getByLabelText("Chuyển trạng thái") as HTMLSelectElement;
    expect([...select.options].map((o) => o.value)).toEqual(
      ["", "triaging", "in_progress", "resolved", "not_a_bug", "duplicate", "closed"]);
    expect((within(panel).getByRole("button", { name: "Cập nhật" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(select, { target: { value: "resolved" } });
    fireEvent.change(within(panel).getByLabelText("Lời nhắn cho người báo (tuỳ chọn)"), { target: { value: "Đã sửa" } });
    fireEvent.change(within(panel).getByLabelText("Mã việc (Jira / GitLab)"), { target: { value: "#2196" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Cập nhật" }));
    await waitFor(() => expect(feedbackApi.update).toHaveBeenCalledWith(
      "fb_0000000000000001", { status: "resolved", reply: "Đã sửa", jira_key: "#2196" }));
    expect(await within(panel).findByText("Đã cập nhật báo cáo.")).toBeTruthy();
  });

  it("team AI, báo cáo đã đóng ⇒ ô lời nhắn khoá tới khi chọn mở lại (review P2)", async () => {
    me.caps = ["feedback.submit", "feedback.triage"];
    me.username = "admin.platform";
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ status: "closed", reporter_sub: "hr.operator1" }));
    renderAt("/feedback/fb_0000000000000001");
    const dialog = await screen.findByRole("dialog", { name: "Báo cáo FB-0001" });
    const panel = await within(dialog).findByRole("region", { name: "Xử lý (team AI)" });
    const box = within(panel).getByLabelText("Lời nhắn cho người báo (tuỳ chọn)") as HTMLTextAreaElement;
    expect(box.disabled).toBe(true);
    expect(within(panel).getByText(/chọn "Đang xem xét" để mở lại/)).toBeTruthy();
    fireEvent.change(within(panel).getByLabelText("Chuyển trạng thái"), { target: { value: "triaging" } });
    expect(box.disabled).toBe(false);
  });

  it("lead (không có feedback.triage) ⇒ không có khối Xử lý", async () => {
    me.caps = ["feedback.submit", "feedback.view_all"];
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ status: "need_info", reporter_sub: "hr.operator1" }));
    renderAt("/feedback/fb_0000000000000001?tab=domain");
    const dialog = await screen.findByRole("dialog", { name: "Báo cáo FB-0001" });
    expect(await within(dialog).findByRole("button", { name: "Gửi trả lời" })).toBeTruthy();
    expect(within(dialog).queryByRole("region", { name: "Xử lý (team AI)" })).toBeNull();
  });

  it("team AI (feedback.triage) mở liên kết /feedback/{id} của người khác ⇒ trả lời được, nhãn trung tính", async () => {
    me.caps = ["feedback.submit", "feedback.triage"];
    me.username = "admin.platform";
    vi.mocked(feedbackApi.get).mockResolvedValue(detail({ status: "need_info", reporter_sub: "hr.operator1" }));
    renderAt("/feedback/fb_0000000000000001");
    const dialog = await screen.findByRole("dialog", { name: "Báo cáo FB-0001" });
    expect(await within(dialog).findByLabelText("Trả lời")).toBeTruthy();
    expect(within(dialog).queryByText(/Team AI cần thêm thông tin/)).toBeNull();
    expect(within(dialog).getByText("Người báo")).toBeTruthy();
  });
});

describe("1d — nút \"Xuất Excel\" (R-22, R-23)", () => {
  beforeEach(() => {
    vi.mocked(feedbackApi.listMine).mockResolvedValue({ items: [], next_cursor: null, has_more: false });
  });

  it("không có feedback.triage ⇒ không có nút", async () => {
    me.caps = ["feedback.submit", "feedback.view_domain"];
    renderAt("/feedback");
    expect(await screen.findByText("Bạn chưa gửi báo cáo nào")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Xuất Excel/ })).toBeNull();
  });

  it("có feedback.triage ⇒ nút tải xlsx qua client typed với bộ lọc rồi lưu tệp", async () => {
    me.caps = ["feedback.triage"];
    const file = { blob: new Blob(["x"]), filename: "feedback-20261117.xlsx" };
    vi.mocked(feedbackApi.exportFile).mockResolvedValue(file);
    renderAt("/feedback");
    const box = await screen.findByRole("region", { name: "Xuất báo cáo cho team AI" });
    fireEvent.change(within(box).getByLabelText("Trạng thái"), { target: { value: "received" } });
    fireEvent.click(within(box).getByRole("button", { name: /Xuất Excel/ }));
    await waitFor(() => expect(saveExportFile).toHaveBeenCalledWith(file));
    expect(feedbackApi.exportFile).toHaveBeenCalledWith({ status: "received", format: "xlsx" });
  });

  it("422 quá trần ⇒ hiện câu của server (có số dòng khớp), không lưu tệp", async () => {
    me.caps = ["feedback.triage"];
    const msg = "Có 6200 báo cáo khớp bộ lọc, vượt giới hạn 5000 dòng mỗi lần xuất. Hãy lọc theo trạng thái, loại hoặc tenant rồi xuất lại.";
    vi.mocked(feedbackApi.exportFile).mockRejectedValue(new ApiError(422, "Unprocessable Entity", JSON.stringify({
      detail: { error: "FEEDBACK_EXPORT_TOO_LARGE", detail: msg, total: 6200, max_rows: 5000 },
    })));
    renderAt("/feedback");
    fireEvent.click(await screen.findByRole("button", { name: /Xuất Excel/ }));
    expect((await screen.findByRole("alert")).textContent).toBe(msg);
    expect(saveExportFile).not.toHaveBeenCalled();
  });
});
