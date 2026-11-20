/**
 * platform-feedback R-2, R-5, R-6, R-8, AD-13 — panel: mô tả bắt buộc (nút gửi khoá + aria-describedby),
 * focus trap + Esc trả focus về nút, chặn tệp vượt giới hạn trước khi gửi, xem trước ngữ cảnh (nhãn
 * "Trình duyệt"), gửi đúng field multipart, "Đã ghi nhận – FB-xxxx" + link chi tiết.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { ApiError } from "@/lib/http";
import type { Feedback, FeedbackSettings } from "@/lib/feedbackTypes";

vi.mock("@/lib/feedbackApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/feedbackApi")>();
  return { ...actual, feedbackApi: { ...actual.feedbackApi, settings: vi.fn(), submit: vi.fn() } };
});

const { feedbackApi } = await import("@/lib/feedbackApi");
const { FeedbackButton } = await import("@/components/feedback/FeedbackButton");
const { uninstallDiagnostics } = await import("@/components/feedback/diagnostics");

const SETTINGS: FeedbackSettings = {
  enabled: true,
  transitions: {},
  limits: {
    max_files: 5, max_total_bytes: 52428800, max_description: 4000, max_reply: 4000, max_recording_seconds: 60,
    attachment_retention_days: 90, closed_retention_days: 30,
    allowed_types: ["image/png", "image/jpeg", "image/gif", "image/webp", "video/webm", "video/mp4", "text/plain", "application/json", ".log"],
  },
};

const CREATED: Feedback = {
  feedback_id: "fb_0123456789abcdef", code: "FB-0042", tenant_id: "t", reporter_sub: "u",
  category: "bug", severity: "major", status: "received", description: "x", context: {},
  ai_category: null, ai_summary: null, jira_key: null,
  created_at: "2026-11-03T08:00:00Z", updated_at: "2026-11-03T08:00:00Z",
};

function Where() {
  return <div data-testid="where">{useLocation().pathname}</div>;
}

async function openPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/kb-chat"]}>
        <FeedbackButton />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const btn = await screen.findByRole("button", { name: /Báo lỗi & góp ý/ });
  btn.focus();
  fireEvent.click(btn);
  return { btn, dialog: await screen.findByRole("dialog") };
}

function file(name: string, type: string, size = 10): File {
  const f = new File(["x"], name, { type });
  Object.defineProperty(f, "size", { value: size });
  return f;
}

const fileInput = () => document.querySelector<HTMLInputElement>('input[type="file"][data-testid$="-panel-file-input"]')!;
const submitBtn = () => screen.getByRole("button", { name: "Gửi đến team AI" }) as HTMLButtonElement;

beforeEach(() => {
  vi.clearAllMocks();
  uninstallDiagnostics();
  vi.mocked(feedbackApi.settings).mockResolvedValue(SETTINGS);
});

describe("nhập liệu (R-2)", () => {
  it("loại + mức độ đủ giá trị tiếng Việt; thiếu mô tả ⇒ nút gửi khoá + lý do gắn aria-describedby", async () => {
    const { dialog } = await openPanel();
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    const category = screen.getByLabelText("Loại") as HTMLSelectElement;
    expect([...category.options].map((o) => o.textContent)).toEqual(["Lỗi hệ thống", "Không biết cách dùng", "Góp ý"]);
    const severity = screen.getByLabelText("Mức độ") as HTMLSelectElement;
    expect([...severity.options].map((o) => o.textContent)).toEqual(["Chặn công việc", "Nghiêm trọng", "Nhỏ"]);

    expect(submitBtn().disabled).toBe(true);
    const missing = screen.getByText("Hãy nhập mô tả để gửi.");
    const textarea = screen.getByLabelText(/^Mô tả/);
    expect(textarea.getAttribute("aria-describedby")).toContain(missing.id);
    expect(submitBtn().getAttribute("aria-describedby")).toBe(missing.id);

    fireEvent.change(textarea, { target: { value: "  " } });
    expect(submitBtn().disabled).toBe(true);
    fireEvent.change(textarea, { target: { value: "Không mở được trang" } });
    expect(submitBtn().disabled).toBe(false);
    expect(screen.queryByText("Hãy nhập mô tả để gửi.")).toBeNull();
  });

  it("Tab/Shift+Tab xoay vòng trong panel; Esc đóng và trả focus về nút", async () => {
    const { btn, dialog } = await openPanel();
    const focusables = dialog.querySelectorAll<HTMLElement>("a[href], button:not([disabled]), textarea, select");
    const first = focusables[0]!;
    const last = focusables[focusables.length - 1]!;
    last.focus();
    fireEvent.keyDown(document.activeElement!, { key: "Tab" });
    expect(document.activeElement).toBe(first);
    fireEvent.keyDown(document.activeElement!, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(last);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(btn);
  });

  it("đóng rồi mở lại ⇒ bản nháp còn nguyên", async () => {
    await openPanel();
    fireEvent.change(screen.getByLabelText(/^Mô tả/), { target: { value: "nháp" } });
    fireEvent.click(screen.getByRole("button", { name: "Huỷ" }));
    fireEvent.click(screen.getByRole("button", { name: /Báo lỗi & góp ý/ }));
    expect((screen.getByLabelText(/^Mô tả/) as HTMLTextAreaElement).value).toBe("nháp");
  });

  it("ghi rõ thời hạn lưu tệp lấy từ settings (R-16)", async () => {
    vi.mocked(feedbackApi.settings).mockResolvedValue({
      ...SETTINGS, limits: { ...SETTINGS.limits, attachment_retention_days: 60, closed_retention_days: 14 },
    });
    const { dialog } = await openPanel();
    expect(within(dialog).getByText("Tệp đính kèm được lưu 60 ngày, hoặc 14 ngày sau khi báo cáo đóng.")).toBeTruthy();
  });
});

describe("tệp đính kèm (R-5, client)", () => {
  it("tệp thứ 6 bị chặn trước khi gửi", async () => {
    await openPanel();
    fireEvent.change(fileInput(), { target: { files: Array.from({ length: 5 }, (_, i) => file(`${i}.png`, "image/png")) } });
    expect(screen.getByRole("list", { name: "Tệp sẽ gửi" }).children).toHaveLength(5);
    fireEvent.change(fileInput(), { target: { files: [file("6.png", "image/png")] } });
    expect(screen.getByRole("alert").textContent).toBe("Tối đa 5 tệp mỗi lần gửi.");
    expect(screen.getByRole("list", { name: "Tệp sẽ gửi" }).children).toHaveLength(5);
  });

  it("> 50 MB và loại lạ bị chặn; bỏ tệp xoá lỗi", async () => {
    await openPanel();
    fireEvent.change(fileInput(), { target: { files: [file("big.webm", "video/webm", 51 * 1024 * 1024)] } });
    expect(screen.getByRole("alert").textContent).toContain("50.0 MB");
    expect(screen.queryByRole("list", { name: "Tệp sẽ gửi" })).toBeNull();
    fireEvent.change(fileInput(), { target: { files: [file("x.svg", "image/svg+xml")] } });
    expect(screen.getByRole("alert").textContent).toContain("x.svg");
    fireEvent.change(fileInput(), { target: { files: [file("app.log", "")] } });
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Bỏ tệp app.log" }));
    expect(screen.queryByRole("list", { name: "Tệp sẽ gửi" })).toBeNull();
  });

  it("ô chọn tệp nhận đúng danh sách loại của settings", async () => {
    await openPanel();
    expect(fileInput().accept).toBe(SETTINGS.limits.allowed_types.join(","));
  });
});

describe("ngữ cảnh + quyền riêng tư (R-6, AD-13)", () => {
  it("xem trước có 'Trình duyệt', không có tên kỹ thuật của chuỗi trình duyệt; có cảnh báo ảnh/video", async () => {
    const { dialog } = await openPanel();
    expect(screen.getByText("Trình duyệt")).toBeTruthy();
    expect(within(dialog).getByText("/kb-chat")).toBeTruthy();
    expect(dialog.textContent?.toLowerCase()).not.toMatch(/user\s*ag\w*nt/); // tên kỹ thuật, không hiện cho user
    expect(dialog.textContent).toMatch(/Ảnh chụp và video có thể chứa dữ liệu/);
  });
});

describe("gửi (R-8)", () => {
  it("gửi đúng field multipart, hiện 'Đã ghi nhận – FB-0042' + link chi tiết", async () => {
    vi.mocked(feedbackApi.submit).mockResolvedValue(CREATED);
    await openPanel();
    fireEvent.change(screen.getByLabelText("Loại"), { target: { value: "how_to" } });
    fireEvent.change(screen.getByLabelText("Mức độ"), { target: { value: "blocker" } });
    fireEvent.change(screen.getByLabelText(/^Mô tả/), { target: { value: "  Không thấy nút lưu " } });
    fireEvent.change(fileInput(), { target: { files: [file("a.png", "image/png")] } });
    fireEvent.click(submitBtn());

    await screen.findByText(/Đã ghi nhận/);
    const form = vi.mocked(feedbackApi.submit).mock.calls[0]![0];
    expect(form.get("category")).toBe("how_to");
    expect(form.get("severity")).toBe("blocker");
    expect(form.get("description")).toBe("Không thấy nút lưu");
    const context = JSON.parse(String(form.get("context")));
    expect(Object.keys(context).sort()).toEqual(["app_build", "console", "locale", "route", "timestamp", "url", "user_agent", "viewport"]);
    expect(context.route).toBe("/kb-chat");
    expect(form.getAll("files").map((f) => (f as File).name)).toEqual(["a.png"]);

    expect(screen.getByRole("status").textContent).toContain("Đã ghi nhận – FB-0042");
    fireEvent.click(screen.getByRole("link", { name: "FB-0042" }));
    expect(screen.getByTestId("where").textContent).toBe("/feedback/fb_0123456789abcdef");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("link 'Báo cáo của tôi' mở /feedback", async () => {
    await openPanel();
    fireEvent.click(screen.getByRole("link", { name: "Báo cáo của tôi" }));
    expect(screen.getByTestId("where").textContent).toBe("/feedback");
  });

  it("lỗi server ⇒ câu tiếng Việt của backend (detail.detail), bản nháp giữ nguyên", async () => {
    vi.mocked(feedbackApi.submit).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: { error: "FEEDBACK_FILE_TYPE", detail: "Loại tệp không được phép" },
    })));
    await openPanel();
    fireEvent.change(screen.getByLabelText(/^Mô tả/), { target: { value: "abc" } });
    fireEvent.click(submitBtn());
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Loại tệp không được phép"));
    expect((screen.getByLabelText(/^Mô tả/) as HTMLTextAreaElement).value).toBe("abc");
  });
});
