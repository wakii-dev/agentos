import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuditTimeline } from "@/components/audit/AuditTimeline";
import { AuditPage } from "@/pages/Audit";
import { auditApi, type AuditEvent } from "@/lib/auditApi";

// Giữ nhãn thật; chỉ chặn phần mạng.
vi.mock("@/lib/auditApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/auditApi")>();
  return { ...actual, auditApi: { list: vi.fn() } };
});

const EVENTS: AuditEvent[] = [
  {
    id: 3,
    event_type: "approval.requested",
    created_at: "2026-10-16T09:00:00Z",
    actor: "tax.staff",
    run_id: "run_7",
    payload: { approval_id: "ap_1", request_id: "r-1" },
  },
  {
    id: 2,
    event_type: "run.failed",
    created_at: "2026-10-16T08:30:00Z",
    actor: "finance.lead",
    run_id: "run_7",
    payload: { error: "timeout" },
  },
  {
    id: 1,
    event_type: "login",
    created_at: "2026-10-16T08:00:00Z",
    actor: null,
    run_id: null,
    payload: {},
  },
];

function renderNode(node: React.ReactElement, path = "/audit") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

/**
 * Chờ DỮ LIỆU về rồi trả đúng danh sách dòng thời gian.
 *
 * Vì sao không `findByText("Xin duyệt")`: nhãn sự kiện cũng nằm trong `<option>`
 * của bộ lọc "Loại sự kiện" — nó render NGAY cả khi đang tải, nên chờ nhãn sẽ
 * chờ nhầm cái dropdown và test đọc DOM lúc còn spinner. `ap_1` (id phiếu, nằm trong
 * "Chi tiết kỹ thuật") chỉ có trong dòng thời gian. Mọi assert nhãn cũng scope vào `<ol>` để không đụng option.
 */
async function timelineList(): Promise<HTMLElement> {
  await screen.findByText("ap_1");
  return screen.getByRole("list");
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(auditApi.list).mockResolvedValue({ items: EVENTS, page: 1, page_size: 50, total: 3 });
});

describe("AuditTimeline", () => {
  it("hiện nhãn tiếng Việt, người làm (rỗng ⇒ 'Hệ thống') và bỏ khoá truy vết", async () => {
    renderNode(<AuditTimeline />);
    const list = await timelineList();
    expect(within(list).getByText("Xin duyệt")).toBeTruthy();
    expect(within(list).getByText("Ca làm lỗi")).toBeTruthy();
    expect(within(list).getByText("Đăng nhập")).toBeTruthy();
    // actor null ⇒ "Hệ thống" (không để trống chủ thể).
    expect(within(list).getByText(/Hệ thống/)).toBeTruthy();
    expect(within(list).getByText("ap_1")).toBeTruthy();
    // Khoá truy vết không hiện cho người đọc.
    expect(within(list).queryByText(/request_id/)).toBeNull();
  });

  it("sự kiện có `error` là chữ ⇒ hiện câu nguyên văn (bỏ `[?:fetch]`), không phải dòng `error=…` (R-13)", async () => {
    const sentence = "Anh/chị finance.lead chưa đăng ký PAT Jira. Vào Kết nối của tôi → Jira để đăng ký.";
    vi.mocked(auditApi.list).mockResolvedValue({
      items: [EVENTS[0]!, {
        id: 9, event_type: "step.failed", created_at: "2026-10-16T09:10:00Z", actor: null, run_id: "run_7",
        payload: { error: `[?:fetch] ${sentence}`, step_id: "s01_jira_get_issue" },
      }],
      page: 1, page_size: 50, total: 2,
    });
    renderNode(<AuditTimeline runId="run_7" />);
    const list = await timelineList();
    expect(within(list).getByText("Bước chưa làm được")).toBeTruthy();
    expect(within(list).getByText(sentence)).toBeTruthy();
    expect(within(list).queryByText(/\[\?:fetch\]|error=/)).toBeNull();
  });

  it("dòng chi tiết là câu đọc được; id/vân tay/lỗi Python thô nằm sau 'Chi tiết kỹ thuật' (#1690)", async () => {
    const raw = "PermissionError: skill 'template_report_fill.fptshop' is owned by someone else";
    vi.mocked(auditApi.list).mockResolvedValue({
      items: [EVENTS[0]!, {
        id: 11, event_type: "step.failed", created_at: "2026-10-16T09:12:00Z", actor: null, run_id: "run_7",
        payload: { detail: raw, status: "failed", pack_id: "library-report", fingerprint: "cad45cbf3ce3", role: "hr.approver", amount: null, escalated: false },
      }],
      page: 1, page_size: 50, total: 2,
    });
    renderNode(<AuditTimeline />);
    const list = await timelineList();
    // Dòng đọc: câu trung tính + cặp "nhãn: giá trị"; không còn key=value, null, tên lớp lỗi Python.
    const sentence = within(list).getByText(/Không đủ quyền để thực hiện/);
    expect(sentence.getAttribute("title")).toBe(raw);
    const facts = within(list).getByText("Trạng thái: Lỗi").parentElement!;
    expect(facts.textContent).toBe("Trạng thái: Lỗi · Vai trò: Người duyệt Nhân sự · Đã chuyển cấp: Không");
    expect(within(list).queryByText(/\w=\w|null/)).toBeNull();
    // Dữ liệu thô vẫn tra được, nhưng ở trong mục mở rộng (đóng sẵn).
    const details = within(list).getAllByText("Chi tiết kỹ thuật");
    expect(details.length).toBe(2);
    const open = within(list).getByText("fingerprint").closest("details")!;
    expect(open.hasAttribute("open")).toBe(false);
    expect(within(open).getByText("cad45cbf3ce3")).toBeTruthy();
    expect(within(open).getByText(raw)).toBeTruthy();
    expect(within(open).getByText("PermissionError")).toBeTruthy();
    // Phần hiển thị cho người đọc (ngoài <details>) không chứa lỗi thô.
    const visible = Array.from(list.querySelectorAll("li p")).map((p) => p.textContent).join(" ");
    expect(visible).not.toMatch(/PermissionError|fingerprint|library-report/);
  });

  it("KHÔNG truyền runId ⇒ gọi /audit không có run_id", async () => {
    renderNode(<AuditTimeline />);
    await timelineList();
    expect(auditApi.list).toHaveBeenCalledWith({ run_id: undefined, page: 1, page_size: 50 });
  });

  it("truyền runId (tab nhật ký trong chi tiết ca làm) ⇒ lọc ở SERVER", async () => {
    renderNode(<AuditTimeline runId="run_7" />);
    await timelineList();
    expect(auditApi.list).toHaveBeenCalledWith({ run_id: "run_7", page: 1, page_size: 50 });
  });

  it("lọc theo loại sự kiện thu hẹp trong trang, không gọi lại API", async () => {
    renderNode(<AuditTimeline />);
    const list = await timelineList();
    const callsBefore = vi.mocked(auditApi.list).mock.calls.length;

    fireEvent.change(screen.getByLabelText("Loại sự kiện"), { target: { value: "Ca làm lỗi" } });
    await waitFor(() => expect(within(list).queryByText("Xin duyệt")).toBeNull());
    expect(within(list).getByText("Ca làm lỗi")).toBeTruthy();
    // Bộ lọc này là client-side trên trang đang xem ⇒ không thêm lượt gọi API.
    expect(vi.mocked(auditApi.list).mock.calls.length).toBe(callsBefore);
  });

  it("loại sự kiện chưa có nhãn hiện câu trung tính (khoá máy chỉ ở tooltip), loại đối soát có nhãn riêng", async () => {
    vi.mocked(auditApi.list).mockResolvedValue({
      items: [
        { id: 7, event_type: "reconciliation_projection.ready", created_at: "2026-10-16T09:20:00Z", actor: null, run_id: "run_7", payload: { ready_count: 1 } },
        { id: 8, event_type: "brand.new_event", created_at: "2026-10-16T09:21:00Z", actor: null, run_id: "run_7", payload: { n: 1 } },
      ],
      page: 1, page_size: 50, total: 2,
    });
    renderNode(<AuditTimeline runId="run_7" />);
    await screen.findByText("Số sẵn sàng: 1");
    const list = screen.getByRole("list");
    expect(within(list).getByText("Đã lưu kết quả đối soát")).toBeTruthy();
    const other = within(list).getByText("Sự kiện khác");
    expect(other.getAttribute("title")).toBe("brand.new_event");
    expect(within(list).queryByText(/reconciliation_projection\.ready|brand\.new_event/)).toBeNull();
  });

  it("bộ lọc loại sự kiện: mỗi nhãn đúng một lần, chọn nhãn gộp lấy đủ các loại cùng nghĩa", async () => {
    vi.mocked(auditApi.list).mockResolvedValue({
      items: [
        { id: 4, event_type: "run.completed", created_at: "2026-10-16T09:30:00Z", actor: null, run_id: "r1", payload: { a: 1 } },
        { id: 5, event_type: "run.succeeded", created_at: "2026-10-16T09:31:00Z", actor: null, run_id: "r2", payload: { b: 2 } },
        { id: 6, event_type: "run.failed", created_at: "2026-10-16T09:32:00Z", actor: null, run_id: "r3", payload: { c: 3 } },
      ],
      page: 1, page_size: 50, total: 3,
    });
    renderNode(<AuditTimeline />);
    await screen.findByText("A: 1");
    const select = screen.getByLabelText("Loại sự kiện") as HTMLSelectElement;
    const labels = Array.from(select.options).map((o) => o.textContent);
    expect(new Set(labels).size).toBe(labels.length);

    fireEvent.change(select, { target: { value: "Ca làm hoàn thành" } });
    const list = screen.getByRole("list");
    await waitFor(() => expect(within(list).queryByText("Ca làm lỗi")).toBeNull());
    expect(within(list).getAllByText("Ca làm hoàn thành")).toHaveLength(2);
  });

  it("tìm chữ lọc cả người làm và nội dung payload", async () => {
    renderNode(<AuditTimeline />);
    const list = await timelineList();
    fireEvent.change(screen.getByLabelText("Tìm trong trang"), { target: { value: "timeout" } });
    await waitFor(() => expect(within(list).queryByText("Xin duyệt")).toBeNull());
    expect(within(list).getByText("Ca làm lỗi")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Tìm trong trang"), { target: { value: "tax.staff" } });
    await waitFor(() => expect(within(list).queryByText("Ca làm lỗi")).toBeNull());
    expect(within(list).getByText("Xin duyệt")).toBeTruthy();
  });

  it("lọc theo người làm dựng chọn từ chính trang đang xem", async () => {
    renderNode(<AuditTimeline />);
    const list = await timelineList();
    const actorSelect = screen.getByLabelText("Người làm") as HTMLSelectElement;
    const values = Array.from(actorSelect.options).map((o) => o.value);
    expect(values).toContain("tax.staff");
    expect(values).toContain("finance.lead");

    fireEvent.change(actorSelect, { target: { value: "tax.staff" } });
    await waitFor(() => expect(within(list).queryByText("Ca làm lỗi")).toBeNull());
  });

  it("lọc không khớp gì ⇒ nói rõ bộ lọc chỉ áp cho trang đang xem", async () => {
    renderNode(<AuditTimeline />);
    await timelineList();
    fireEvent.change(screen.getByLabelText("Tìm trong trang"), { target: { value: "khong-co-gi-khop" } });
    expect(await screen.findByText("Không có sự kiện nào khớp")).toBeTruthy();
    expect(screen.getByText(/chỉ áp cho trang đang xem/)).toBeTruthy();
  });

  it("tổng ≤ 1 trang ⇒ không hiện pager", async () => {
    renderNode(<AuditTimeline />);
    await timelineList();
    expect(screen.queryByRole("button", { name: /Trang sau/ })).toBeNull();
  });

  it("nhiều trang ⇒ sang trang gọi lại API với page=2 và chặn ở trang cuối", async () => {
    vi.mocked(auditApi.list).mockResolvedValue({ items: EVENTS, page: 1, page_size: 50, total: 60 });
    renderNode(<AuditTimeline />);
    await timelineList();
    expect(screen.getByText(/Trang 1\/2/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Trang sau/ }));
    await waitFor(() =>
      expect(auditApi.list).toHaveBeenCalledWith({ run_id: undefined, page: 2, page_size: 50 }),
    );
    // Trang cuối ⇒ nút "Trang sau" tắt.
    await waitFor(() =>
      expect((screen.getByRole("button", { name: /Trang sau/ }) as HTMLButtonElement).disabled).toBe(true),
    );
  });

  it("lỗi 403 hiện lời nhắc thiếu quyền audit.read", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(auditApi.list).mockRejectedValue(new ApiError(403, "Forbidden", "{}"));
    renderNode(<AuditTimeline />);
    expect(await screen.findByText(/audit.read/)).toBeTruthy();
  });
});

describe("AuditPage", () => {
  it("không có run_id ⇒ nhật ký toàn hệ thống", async () => {
    renderNode(<AuditPage />);
    expect(await screen.findByRole("heading", { name: "Nhật ký", level: 1 })).toBeTruthy();
    // Mô tả trang nằm trong nút ⓘ cạnh tiêu đề (spec approval-ux-wave-3 B-2): mở rồi mới khẳng định.
    expect(screen.queryByText(/Mọi thao tác quan trọng trong hệ thống/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Giới thiệu trang: Nhật ký" }));
    expect(screen.getByText(/Mọi thao tác quan trọng trong hệ thống/)).toBeTruthy();
    expect(screen.queryByText(/Về chi tiết ca làm/)).toBeNull();
  });

  it("?run_id= ⇒ lọc theo ca làm và có đường về chi tiết ca làm", async () => {
    renderNode(<AuditPage />, "/audit?run_id=run_7");
    await timelineList();
    expect(auditApi.list).toHaveBeenCalledWith({ run_id: "run_7", page: 1, page_size: 50 });
    const back = screen.getByRole("link", { name: /Về chi tiết ca làm/ });
    expect(back.getAttribute("href")).toBe("/runs/run_7");
  });
});
