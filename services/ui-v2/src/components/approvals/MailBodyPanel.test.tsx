/**
 * Khối «Nội dung mail» (spec approval-mail-row-reject-note R-9, R-10): chỉ gọi API khi phiếu thư còn chờ và người xem
 * quyết định được; trạng thái tải / lỗi + Thử lại / rỗng; HTML từ server được làm sạch trước khi gắn DOM.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MailBodyPanel } from "@/components/approvals/MailBodyPanel";
import { approvalMailBodyApi } from "@/lib/approvalMailBodyApi";
import { ApiError } from "@/lib/http";
import type { Approval } from "@/lib/approvalsApi";

vi.mock("@/lib/approvalMailBodyApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalMailBodyApi")>();
  return { ...actual, approvalMailBodyApi: { get: vi.fn() } };
});

const MAIL: Approval = {
  approval_id: "ap_m", run_id: "run_m", step_id: "approve_send", status: "pending",
  payload: { title: "Duyệt gửi thư", mail_view: { to: ["a@x.vn"], subject: "Chào", ticket_key: "TADS-1" } },
};

function renderPanel(approval: Approval) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MailBodyPanel approval={approval} />
    </QueryClientProvider>,
  );
}

const get = () => vi.mocked(approvalMailBodyApi.get);
const UNAVAILABLE = "Nội dung mail chỉ xem được khi phiếu còn chờ và bạn là người duyệt";

beforeEach(() => {
  vi.clearAllMocks();
  get().mockResolvedValue({ html: "<p>Kính gửi anh chị,</p>" });
});

describe("MailBodyPanel — khi nào gọi API", () => {
  it("phiếu thư đang chờ, can_decide vắng ⇒ gọi đúng phiếu và hiện nội dung", async () => {
    renderPanel(MAIL);
    expect(await screen.findByText("Kính gửi anh chị,")).toBeTruthy();
    expect(get()).toHaveBeenCalledTimes(1);
    expect(get().mock.calls[0][0]).toBe("ap_m");
    expect(within(screen.getByTestId("mail-body")).getByText("Nội dung mail")).toBeTruthy();
  });

  it.each([
    ["đã duyệt", { ...MAIL, status: "approved" }],
    ["đã từ chối", { ...MAIL, status: "rejected" }],
    ["đã huỷ", { ...MAIL, status: "cancelled" }],
    ["chỉ xem (can_decide=false)", { ...MAIL, can_decide: false }],
  ])("phiếu %s ⇒ KHÔNG gọi API, hiện câu giải thích", (_name, approval) => {
    renderPanel(approval as Approval);
    expect(screen.getByText(UNAVAILABLE)).toBeTruthy();
    expect(get()).not.toHaveBeenCalled();
  });

  it("phiếu không có mail_view ⇒ không render gì, không gọi API", () => {
    const { container } = renderPanel({ ...MAIL, payload: { title: "Phiếu khác", summary: "x" } });
    expect(container.innerHTML).toBe("");
    expect(get()).not.toHaveBeenCalled();
  });

  it("can_decide=true tường minh ⇒ vẫn gọi", async () => {
    renderPanel({ ...MAIL, can_decide: true });
    expect(await screen.findByText("Kính gửi anh chị,")).toBeTruthy();
  });
});

describe("MailBodyPanel — tải, lỗi, rỗng", () => {
  it("đang tải ⇒ có trạng thái tải, chưa có nội dung", async () => {
    let resolve: (value: { html: string }) => void = () => undefined;
    get().mockReturnValue(new Promise((done) => { resolve = done; }));
    renderPanel(MAIL);
    expect(screen.getByText("Đang tải nội dung mail…")).toBeTruthy();
    resolve({ html: "<p>Xong</p>" });
    expect(await screen.findByText("Xong")).toBeTruthy();
    expect(screen.queryByText("Đang tải nội dung mail…")).toBeNull();
  });

  it.each([
    [403, /không có quyền đọc nội dung mail/],
    [404, /Không đọc được nội dung mail/],
    [409, /không còn chờ duyệt/],
    [500, /Không tải được nội dung mail/],
  ])("lỗi %s ⇒ câu lỗi đọc được + nút Thử lại; Thử lại gọi lại và hiện nội dung", async (status, message) => {
    get().mockRejectedValueOnce(new ApiError(status, "x", "{}"));
    renderPanel(MAIL);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(message);
    expect(alert.textContent).not.toMatch(/minio|s3:|\/tenants\//);
    fireEvent.click(within(alert).getByRole("button", { name: "Thử lại" }));
    expect(await screen.findByText("Kính gửi anh chị,")).toBeTruthy();
    expect(get()).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("thân trả về sai hình dạng / lỗi mạng ⇒ vẫn báo lỗi chung, không để trống", async () => {
    get().mockRejectedValueOnce(new Error("network down"));
    renderPanel(MAIL);
    expect((await screen.findByRole("alert")).textContent).toMatch(/Không tải được nội dung mail/);
  });

  it.each([["rỗng", ""], ["chỉ thẻ trống", "<p> </p><br>"]])("nội dung %s ⇒ nói rõ, không để trống im lặng", async (_name, html) => {
    get().mockResolvedValue({ html });
    renderPanel(MAIL);
    expect(await screen.findByText("Thư không có nội dung để hiển thị.")).toBeTruthy();
    expect(screen.queryByTestId("mail-body-content")).toBeNull();
  });
});

describe("MailBodyPanel — làm sạch HTML (R-10)", () => {
  it("giữ xuống dòng, chữ đậm, bảng; link mở tab mới an toàn", async () => {
    get().mockResolvedValue({
      html: '<p>Dòng 1<br>Dòng 2</p><p><b>Mục đích:</b> đối chiếu</p><table><tr><td>Ô A</td></tr></table>'
        + '<a href="https://reqs.frt.vn/browse/TADS-1">Link ticket</a>',
    });
    renderPanel(MAIL);
    const body = await screen.findByTestId("mail-body-content");
    await waitFor(() => expect(body.querySelector("a")).toBeTruthy());
    expect(body.querySelector("br")).toBeTruthy();
    expect(body.querySelector("b")?.textContent).toBe("Mục đích:");
    expect(body.querySelector("td")?.textContent).toBe("Ô A");
    const link = within(body).getByRole("link", { name: "Link ticket" });
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");
  });

  it("loại script, style, on* và ảnh từ ngoài; chữ an toàn còn lại vẫn hiện", async () => {
    get().mockResolvedValue({
      html: '<p onclick="alert(1)">Chữ an toàn</p><script>window.__pwned = 1</script>'
        + '<style>p{display:none}</style><img src="https://evil.example/pixel.png" onerror="alert(2)">'
        + '<a href="javascript:alert(3)">Link xấu</a><iframe src="https://evil.example"></iframe>',
    });
    renderPanel(MAIL);
    const body = await screen.findByTestId("mail-body-content");
    await waitFor(() => expect(within(body).getByText("Chữ an toàn")).toBeTruthy());
    expect(body.querySelector("script, style, iframe, img")).toBeNull();
    expect(body.innerHTML).not.toMatch(/onclick|onerror|javascript:|evil\.example/i);
    expect((window as unknown as { __pwned?: number }).__pwned).toBeUndefined();
  });
});
