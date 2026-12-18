import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setLocale } from "@/lib/i18n";
import { TicketViewPanel } from "@/components/approvals/TicketViewPanel";
import { approvalTitle, type Approval } from "@/lib/approvalsApi";
import { ticketLineOf, ticketSetLine, ticketViewOf } from "@/lib/approvalTicketView";

function approvalWith(payload: Record<string, unknown>): Approval {
  return { approval_id: "ap_x", run_id: "run_x", step_id: "s05_approval", status: "pending", payload };
}

const VIEW = {
  issue_key: "TADS-1001",
  title: "Lỗi thanh toán ví",
  priority: "High",
  reporter: "Nguyễn Văn A",
  status: "Open",
};

describe("TicketViewPanel — khối chỉ-đọc Thông tin ticket (ams-w1-02-approval-ticket-view R-3)", () => {
  it("đủ trường ⇒ hiện đủ nhãn + giá trị, không có ô nhập/nút", () => {
    render(<TicketViewPanel approval={approvalWith({ ticket_view: VIEW })} />);
    const box = screen.getByTestId("ticket-view");
    for (const s of ["Thông tin ticket", "Tiêu đề", "Lỗi thanh toán ví", "Mức ưu tiên", "High",
      "Người tạo", "Nguyễn Văn A", "Trạng thái", "Open", "Mã ticket", "TADS-1001"]) {
      expect(box.textContent).toContain(s);
    }
    expect(box.querySelector("input, textarea, select, button")).toBeNull();
  });

  it("có monitor ⇒ hiện dòng «Monitor hiện tại trên ticket» (#3287 R-7); vắng/rỗng ⇒ không hiện dòng", () => {
    const { unmount } = render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, monitor: "svc.monitor" } })} />);
    expect(screen.getByTestId("ticket-view").textContent).toContain("Monitor hiện tại trên ticketsvc.monitor");
    unmount();
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, monitor: "  " } })} />);
    expect(screen.getByTestId("ticket-view").textContent).not.toContain("Monitor");
    expect(ticketViewOf(approvalWith({ ticket_view: { ...VIEW, monitor: 7 } }))?.monitor).toBeNull();
  });

  it("en: nhãn Monitor là «Current ticket Monitor» (#3287 R-7)", async () => {
    await setLocale("en");
    try {
      render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, monitor: "svc.monitor" } })} />);
      expect(screen.getByTestId("ticket-view").textContent).toContain("Current ticket Monitorsvc.monitor");
    } finally {
      await setLocale("vi");
    }
  });

  it("GĐ-1 không có dòng Epic (OQ-5), kể cả khi payload có epic", () => {
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, epic: "EP-1" } })} />);
    expect(screen.getByTestId("ticket-view").textContent).not.toMatch(/epic|EP-1/i);
  });

  it.each([null, "", "   ", 42])("trường vắng/sai kiểu (%j) ⇒ dòng đó hiện 'chưa có'", (bad) => {
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, reporter: bad } })} />);
    const box = screen.getByTestId("ticket-view");
    expect(box.textContent).toContain("chưa có");
    expect(box.textContent).toContain("Lỗi thanh toán ví");
  });

  it("không có ticket_view ⇒ không render khối (phiếu khác không đổi)", () => {
    const { container } = render(<TicketViewPanel approval={approvalWith({ title: "Phiếu khác" })} />);
    expect(container.innerHTML).toBe("");
  });

  it("mọi trường hiển thị đều rỗng ⇒ ẩn cả khối", () => {
    expect(ticketViewOf(approvalWith({ ticket_view: { title: " ", status: null, epic: "EP-1" } }))).toBeNull();
    expect(ticketViewOf(approvalWith({ ticket_view: "TADS-1" }))).toBeNull();
  });

  it("R-2: ticket_view không đổi tiêu đề hộp phiếu", () => {
    const base = { title: "W1-02 · TADS-1001", summary: "AMS xác nhận" };
    expect(approvalTitle(approvalWith({ ...base, ticket_view: VIEW }), "Quy trình")).toBe(
      approvalTitle(approvalWith(base), "Quy trình"),
    );
    expect(approvalTitle(approvalWith({ ticket_view: VIEW }), null)).toBe(approvalTitle(approvalWith({}), null));
  });
});

describe("TicketViewPanel — tập ticket (R-3)", () => {
  afterEach(async () => { await setLocale("vi"); });
  const set = (keys: unknown) => approvalWith({ ticket_view: { issue_keys: keys } });
  it("≤3 mã ⇒ 'N ticket: A, B, C'; 5 mã ⇒ '… và 2 ticket khác'", () => {
    expect(ticketSetLine(["A-1", "B-2", "C-3"])).toBe("3 ticket: A-1, B-2, C-3");
    expect(ticketSetLine(["A-1", "B-2", "C-3", "D-4", "E-5"])).toBe("5 ticket: A-1, B-2, C-3 và 2 ticket khác");
    render(<TicketViewPanel approval={set(["A-1", "B-2", "C-3", "D-4", "E-5"])} />);
    const box = screen.getByTestId("ticket-view");
    expect(box.textContent).toContain("Các ticket5 ticket: A-1, B-2, C-3 và 2 ticket khác");
    expect(box.textContent).not.toContain("chưa có");
  });
  it("en dùng plural đúng", async () => {
    await setLocale("en");
    expect(ticketSetLine(["A-1"])).toBe("1 ticket: A-1");
    expect(ticketSetLine(["A-1", "B-2"])).toBe("2 tickets: A-1, B-2");
    expect(ticketSetLine(["A-1", "B-2", "C-3", "D-4", "E-5"])).toBe("5 tickets: A-1, B-2, C-3 and 2 more");
  });
  it("mảng rỗng / sai kiểu ⇒ như không có khối; trùng mã và rỗng bị bỏ", () => {
    for (const bad of [[], "A-1", 7, { a: 1 }, [1, null, " "]]) expect(ticketViewOf(set(bad))).toBeNull();
    expect(ticketViewOf(set([" A-1 ", "A-1", "", "B-2", 5]))?.issue_keys).toEqual(["A-1", "B-2"]);
    expect(ticketViewOf(set(Array.from({ length: 300 }, (_, i) => `K-${i}`)))?.issue_keys).toHaveLength(200);
  });
  it("một ticket (issue_key) không đổi: issue_keys rỗng, vẫn đủ dòng", () => {
    expect(ticketViewOf(approvalWith({ ticket_view: VIEW }))?.issue_keys).toEqual([]);
    expect(ticketLineOf(ticketViewOf(approvalWith({ ticket_view: VIEW })))).toBe("High · TADS-1001 · Lỗi thanh toán ví");
  });
});

describe("ticketLineOf — dòng danh sách khi thiếu tiêu đề (OQ-2)", () => {
  const line = (v: Record<string, unknown> | null) =>
    ticketLineOf(ticketViewOf(approvalWith(v ? { ticket_view: v } : {})));
  it("bốn ca", () => {
    expect(line({ issue_key: "T-1", title: "Lỗi", priority: "High" })).toBe("High · T-1 · Lỗi");
    expect(line({ issue_key: "T-1", priority: "High" })).toBe("High · T-1");
    expect(line({ issue_key: "T-1" })).toBe("T-1");
    expect(line(null)).toBeNull();
  });
});

describe("TicketViewPanel — mô tả và dòng ghi nhận (R-9)", () => {
  const withDesc = (description: string, extra: Record<string, unknown> = {}) =>
    approvalWith({ ticket_view: { ...VIEW, description, ...extra } });
  it("có mô tả ⇒ dòng Mô tả pre-wrap, giữ xuống dòng, không nút khi ngắn", () => {
    render(<TicketViewPanel approval={withDesc("dòng 1\n  dòng 2")} />);
    const d = screen.getByTestId("ticket-description");
    expect(d.className).toContain("whitespace-pre-wrap");
    expect(d.className).not.toContain("line-clamp-5");
    expect(d.textContent).toBe("dòng 1\n  dòng 2");
    expect(screen.getByTestId("ticket-view").textContent).toContain("Mô tả");
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("HTML và markup ngoài phạm vi R-10 hiện nguyên chữ; *đậm* bỏ dấu (R-10.3 thay R-9.4)", () => {
    render(<TicketViewPanel approval={withDesc("<b>x</b>\nh1. Tiêu đề\n*đậm*")} />);
    const d = screen.getByTestId("ticket-description");
    expect(d.querySelector("b")).toBeNull();
    expect(d.textContent).toBe("<b>x</b>\nh1. Tiêu đề\nđậm");
  });
  it.each([
    ["hơn 5 dòng", "a\nb\nc\nd\ne\nf"],
    ["hơn 350 ký tự", "x".repeat(351)],
  ])("mô tả dài (%s) ⇒ nút Xem thêm/Thu gọn, aria-expanded, chuột + bàn phím", async (_n, text) => {
    const user = userEvent.setup();
    render(<TicketViewPanel approval={withDesc(text)} />);
    const d = screen.getByTestId("ticket-description");
    const btn = screen.getByRole("button", { name: "Xem thêm" });
    expect(btn.getAttribute("type")).toBe("button");
    expect(btn.getAttribute("aria-expanded")).toBe("false");
    expect(btn.getAttribute("aria-controls")).toBe(d.id);
    expect(d.className).toContain("line-clamp-5");
    await user.click(btn);
    expect(btn.getAttribute("aria-expanded")).toBe("true");
    expect(btn.textContent).toBe("Thu gọn");
    expect(d.className).not.toContain("line-clamp-5");
    btn.focus();
    await user.keyboard("{Enter}");
    expect(btn.getAttribute("aria-expanded")).toBe("false");
    await user.keyboard(" ");
    expect(btn.getAttribute("aria-expanded")).toBe("true");
    expect(document.activeElement).toBe(btn);
  });
  it("đúng ngưỡng (5 dòng, 350 ký tự) ⇒ không có nút", () => {
    render(<TicketViewPanel approval={withDesc("a\nb\nc\nd\ne")} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("captured_at hợp lệ ⇒ dòng ghi nhận dd/mm/yyyy · hh:mm giờ local + chú thích", () => {
    const iso = new Date(2026, 10, 19, 14, 5).toISOString();
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, captured_at: iso } })} />);
    const cap = screen.getByTestId("ticket-captured");
    expect(cap.textContent).toContain("Dữ liệu ticket ghi nhận lúc 19/11/2026 · 14:05");
    expect(cap.textContent).toContain("Bản chụp lúc tạo phiếu, có thể đã đổi trên Jira");
  });
  it.each(["không phải ngày", "", 5, null])("captured_at sai/vắng (%j) ⇒ không dòng", (bad) => {
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, captured_at: bad } })} />);
    expect(screen.queryByTestId("ticket-captured")).toBeNull();
  });
  it("phiếu cũ (không hai khoá) ⇒ khối như hôm nay; khối chỉ có captured_at ⇒ ẩn", () => {
    render(<TicketViewPanel approval={approvalWith({ ticket_view: VIEW })} />);
    expect(screen.queryByTestId("ticket-captured")).toBeNull();
    expect(screen.queryByTestId("ticket-description")).toBeNull();
    expect(ticketViewOf(approvalWith({ ticket_view: { captured_at: "2026-11-19T07:05:12+00:00" } }))).toBeNull();
  });
});

describe("TicketViewPanel — mô tả dạng bảng Jira (R-10)", () => {
  const FORM = "|_+Nền tảng/thiết bị có lỗi:+_ |RSA Ecom|\n|_+Các bước (Steps)+_|MĐH: 1\nĐơn chưa đẩy|\n|_+Kết quả+_|<b>x</b>|";
  it("bảng ⇒ table đúng số hàng, cột nhãn là th, không còn ký hiệu wiki, ô không thành thẻ", () => {
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, description: FORM } })} />);
    const d = screen.getByTestId("ticket-description");
    const table = d.querySelector("table");
    expect(table).not.toBeNull();
    expect(table!.querySelectorAll("tr")).toHaveLength(3);
    expect(table!.querySelectorAll("th")).toHaveLength(3);
    expect(table!.querySelector("th")!.textContent).toBe("Nền tảng/thiết bị có lỗi:");
    expect(d.textContent).not.toMatch(/\|_\+|\+_\|/);
    expect(d.querySelector("b")).toBeNull();
    expect(d.textContent).toContain("<b>x</b>");
  });
  it("bảng dài ⇒ thu gọn theo chiều cao (không line-clamp), Xem thêm mở ra", async () => {
    const user = userEvent.setup();
    const long = Array.from({ length: 8 }, (_, i) => `|n${i}|v${i}|`).join("\n");
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, description: long } })} />);
    const d = screen.getByTestId("ticket-description");
    expect(d.className).toContain("max-h-40");
    expect(d.className).not.toContain("line-clamp-5");
    await user.click(screen.getByRole("button", { name: "Xem thêm" }));
    expect(d.className).not.toContain("max-h-40");
  });
  it("hàng tiêu đề || ⇒ th scope=col; cột nhãn ⇒ th scope=row", () => {
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, description: "||A||B||\n|1|2|" } })} />);
    const ths = screen.getByTestId("ticket-description").querySelectorAll("th");
    expect([...ths].map((th) => th.getAttribute("scope"))).toEqual(["col", "col"]);
    const { container } = render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, description: FORM } })} />);
    expect(container.querySelector("th")!.getAttribute("scope")).toBe("row");
  });
  it("ảnh nhúng ⇒ nhãn chữ i18n", () => {
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, description: "xem !loi.png|thumbnail!" } })} />);
    expect(screen.getByTestId("ticket-description").textContent).toBe("xem [Ảnh đính kèm: loi.png]");
  });
});

describe("TicketViewPanel — link Mở trên Jira (R-11)", () => {
  type W = { __APP_CONFIG__?: Record<string, string> };
  const setBase = (jiraBrowseBase?: string) => {
    (window as unknown as W).__APP_CONFIG__ = jiraBrowseBase === undefined ? {} : { jiraBrowseBase };
  };
  afterEach(() => { delete (window as unknown as W).__APP_CONFIG__; });
  const link = () => screen.getByTestId("ticket-view").querySelector("a");

  it("có gốc https + mã đúng dạng ⇒ link tab mới, rel an toàn, nhãn a11y", () => {
    setBase("https://reqs.frt.vn/");
    render(<TicketViewPanel approval={approvalWith({ ticket_view: VIEW })} />);
    const a = link()!;
    expect(a.getAttribute("href")).toBe("https://reqs.frt.vn/browse/TADS-1001");
    expect(a.getAttribute("target")).toBe("_blank");
    expect(a.getAttribute("rel")).toBe("noopener noreferrer");
    expect(a.getAttribute("aria-label")).toBe("Mở ticket TADS-1001 trên Jira (tab mới)");
    expect(a.textContent).toBe("TADS-1001");
  });
  it.each([undefined, "", "http://reqs.frt.vn", "javascript:alert(1)", "không phải url"])(
    "gốc %j ⇒ không có link, mã vẫn hiện chữ", (base) => {
      setBase(base);
      render(<TicketViewPanel approval={approvalWith({ ticket_view: VIEW })} />);
      expect(link()).toBeNull();
      expect(screen.getByTestId("ticket-view").textContent).toContain("TADS-1001");
    });
  it.each(["tads-1", "TADS-1 x", "TADS-"])("mã sai dạng %j ⇒ không có link", (key) => {
    setBase("https://reqs.frt.vn");
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { ...VIEW, issue_key: key } })} />);
    expect(link()).toBeNull();
  });
  it("không có __APP_CONFIG__ ⇒ dùng VITE_JIRA_BROWSE_BASE lúc build", () => {
    vi.stubEnv("VITE_JIRA_BROWSE_BASE", "https://jira.example.test");
    try {
      render(<TicketViewPanel approval={approvalWith({ ticket_view: VIEW })} />);
      expect(link()!.getAttribute("href")).toBe("https://jira.example.test/browse/TADS-1001");
    } finally {
      vi.unstubAllEnvs();
    }
  });
  it("phiếu gom nhiều ticket ⇒ không có link", () => {
    setBase("https://reqs.frt.vn");
    render(<TicketViewPanel approval={approvalWith({ ticket_view: { issue_keys: ["A-1", "B-2"] } })} />);
    expect(link()).toBeNull();
  });
});
