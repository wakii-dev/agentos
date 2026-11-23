/**
 * Nội dung các menu của thanh lọc phiếu duyệt (spec approvals-filter-v2 R-3, R-4, R-5 FE): checkbox chọn nhiều,
 * ô tìm Người duyệt, ngày dd/mm/yyyy + preset + lỗi khoảng, radio sắp xếp.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApprovalChoiceMenu } from "@/components/approvals/ApprovalChoiceMenu";
import { ApprovalDateMenu } from "@/components/approvals/ApprovalDateMenu";
import { ApprovalFilterBar } from "@/components/approvals/ApprovalFilterBar";
import { ApprovalSortMenu } from "@/components/approvals/ApprovalSortMenu";
import { deciderLabel } from "@/lib/approvalDecider";
import { EMPTY_FILTERS, UNSET_TOKEN, type ApprovalFacets, type ApprovalFilters } from "@/lib/approvalFilters";

const FACETS: ApprovalFacets = {
  priorities: ["High", "Low", "Medium"],
  projects: ["FADS", "TADS"],
  deciders: ["alice@example.com", "bob@example.com", "system:auto"],
  has_no_priority: false,
  has_no_project: false,
};

function bar(over: Partial<ApprovalFilters> = {}, facets: ApprovalFacets | null = FACETS, tab: "approved" | "pending" = "approved") {
  const onChange = vi.fn();
  render(
    <ApprovalFilterBar
      tab={tab}
      filters={{ ...EMPTY_FILTERS, ...over }}
      facets={facets}
      sort="newest"
      onChange={onChange}
      onClear={vi.fn()}
      onSort={vi.fn()}
    />,
  );
  return { onChange, user: userEvent.setup() };
}

afterEach(() => {
  vi.useRealTimers();
});

describe("Menu chọn nhiều — Priority / Project (R-1, R-2, R-8)", () => {
  it("checkbox phản ánh lựa chọn (không phân biệt hoa/thường); bấm thêm/gỡ", async () => {
    const { onChange, user } = bar({ priority: ["high"] });
    await user.click(screen.getByRole("button", { name: "Priority · 1" }));
    const menu = within(screen.getByRole("dialog", { name: "Priority" }));
    expect((menu.getByRole("checkbox", { name: "High" }) as HTMLInputElement).checked).toBe(true);
    expect((menu.getByRole("checkbox", { name: "Low" }) as HTMLInputElement).checked).toBe(false);
    await user.click(menu.getByRole("checkbox", { name: "Low" }));
    expect(onChange).toHaveBeenLastCalledWith({ priority: ["high", "Low"] });
    await user.click(menu.getByRole("checkbox", { name: "High" }));
    expect(onChange).toHaveBeenLastCalledWith({ priority: [] });
  });

  it("'Không xác định' chỉ hiện ở nhóm có cờ facets; chọn ⇒ gửi UNSET_TOKEN", async () => {
    const { onChange, user } = bar({}, { ...FACETS, has_no_priority: false, has_no_project: true });
    await user.click(screen.getByRole("button", { name: "Priority" }));
    expect(screen.queryByRole("checkbox", { name: "Không xác định" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Project" }));
    await user.click(screen.getByRole("checkbox", { name: "Không xác định" }));
    expect(onChange).toHaveBeenCalledWith({ project: [UNSET_TOKEN] });
  });

  it("facets chưa tải ⇒ báo chưa có giá trị để chọn", async () => {
    const { user } = bar({}, null);
    await user.click(screen.getByRole("button", { name: "Priority" }));
    expect(screen.getByText("Chưa có giá trị nào để chọn.")).toBeTruthy();
  });

  it("giá trị đang chọn mà facets không còn (từ URL) vẫn hiện để bỏ chọn", () => {
    const onChange = vi.fn();
    render(<ApprovalChoiceMenu values={["High"]} selected={["Urgent"]} caseInsensitive hasUnset={false} onChange={onChange} />);
    expect((screen.getByRole("checkbox", { name: "Urgent" }) as HTMLInputElement).checked).toBe(true);
  });
});

describe("Menu Người duyệt — ô tìm (R-4)", () => {
  it("menu có ô tìm có nhãn; focus vào ô tìm khi mở; nhãn dùng deciderLabel", async () => {
    const { user } = bar();
    await user.click(screen.getByRole("button", { name: "Người duyệt" }));
    const menu = within(screen.getByRole("dialog", { name: "Người duyệt" }));
    expect(document.activeElement).toBe(menu.getByRole("searchbox", { name: "Tìm người duyệt" }));
    expect(menu.getByRole("checkbox", { name: deciderLabel("system:auto") ?? "" })).toBeTruthy();
  });

  it("gõ lọc không phân biệt hoa/thường, khớp cả nhãn lẫn giá trị thô; không khớp ⇒ câu thông báo", async () => {
    const { user } = bar();
    await user.click(screen.getByRole("button", { name: "Người duyệt" }));
    const menu = within(screen.getByRole("dialog", { name: "Người duyệt" }));
    const box = menu.getByRole("searchbox");
    await user.type(box, "ALI");
    expect(menu.getAllByRole("checkbox").map((c) => c.closest("label")?.textContent)).toEqual(["alice@example.com"]);
    await user.clear(box);
    await user.type(box, "he thong zzz");
    expect(menu.queryAllByRole("checkbox").length).toBe(0);
    expect(menu.getByText("Không tìm thấy người duyệt nào khớp.")).toBeTruthy();
  });

  it("chọn ⇒ onChange({ by }) với giá trị thô; giá trị đã chọn bị ô tìm che vẫn nằm trong bộ lọc (không gọi onChange)", async () => {
    const { onChange, user } = bar({ by: ["bob@example.com"] });
    await user.click(screen.getByRole("button", { name: "Người duyệt · 1" }));
    const menu = within(screen.getByRole("dialog", { name: "Người duyệt" }));
    await user.type(menu.getByRole("searchbox"), "alice");
    expect(menu.queryByRole("checkbox", { name: "bob@example.com" })).toBeNull();
    expect(onChange).not.toHaveBeenCalled();
    await user.click(menu.getByRole("checkbox", { name: "alice@example.com" }));
    expect(onChange).toHaveBeenLastCalledWith({ by: ["bob@example.com", "alice@example.com"] });
  });

  it("Esc trong ô tìm còn chữ chỉ xoá chữ; Esc lần sau mới đóng menu", async () => {
    const { user } = bar();
    await user.click(screen.getByRole("button", { name: "Người duyệt" }));
    const box = screen.getByRole("searchbox", { name: "Tìm người duyệt" }) as HTMLInputElement;
    await user.type(box, "al");
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog", { name: "Người duyệt" })).toBeTruthy();
    expect(box.value).toBe("");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("tab Chờ duyệt ⇒ không có menu Người duyệt", () => {
    bar({}, FACETS, "pending");
    expect(screen.queryByRole("button", { name: "Người duyệt" })).toBeNull();
  });
});

describe("Menu Ngày tạo (R-3)", () => {
  const dateMenu = (filters: Partial<ApprovalFilters> = {}) => {
    const onChange = vi.fn();
    const utils = render(<ApprovalDateMenu filters={{ ...EMPTY_FILTERS, ...filters }} onChange={onChange} />);
    return { onChange, ...utils };
  };

  it("hiển thị dd/mm/yyyy bất kể locale (không dùng input type=date)", () => {
    const { container } = dateMenu({ from: "2026-11-17", to: "2026-11-20" });
    expect(container.querySelector('input[type="date"]')).toBeNull();
    expect((screen.getByLabelText("Từ ngày") as HTMLInputElement).value).toBe("17/11/2026");
    expect((screen.getByLabelText("Đến ngày") as HTMLInputElement).value).toBe("20/11/2026");
  });

  it("Từ > Đến ⇒ role=alert + aria-invalid, KHÔNG gọi onChange; sửa lại hợp lệ ⇒ áp cả hai đầu", () => {
    const { onChange } = dateMenu({ from: "2026-11-10" });
    const to = screen.getByLabelText("Đến ngày") as HTMLInputElement;
    fireEvent.change(to, { target: { value: "05/11/2026" } });
    expect(screen.getByRole("alert").textContent).toContain("phải trước hoặc bằng");
    expect(to.getAttribute("aria-invalid")).toBe("true");
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.change(to, { target: { value: "12/11/2026" } });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(onChange).toHaveBeenCalledWith({ from: "2026-11-10", to: "2026-11-12" });
  });

  it("ngày không có thật (31/02/2026) ⇒ không phát giá trị", () => {
    const { onChange } = dateMenu();
    fireEvent.change(screen.getByLabelText("Từ ngày"), { target: { value: "31/02/2026" } });
    expect(onChange).not.toHaveBeenCalled();
  });

  it("chỉ một đầu vẫn hợp lệ", () => {
    const { onChange } = dateMenu();
    fireEvent.change(screen.getByLabelText("Từ ngày"), { target: { value: "03/11/2026" } });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(onChange).toHaveBeenCalledWith({ from: "2026-11-03", to: "" });
  });

  it("preset '7 ngày' = 7 ngày địa phương tính cả hôm nay", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 10, 17, 12, 0, 0));
    const { onChange } = dateMenu();
    fireEvent.click(screen.getByRole("button", { name: "7 ngày" }));
    expect(onChange).toHaveBeenLastCalledWith({ from: "2026-11-11", to: "2026-11-17" });
    fireEvent.click(screen.getByRole("button", { name: "Hôm nay" }));
    expect(onChange).toHaveBeenLastCalledWith({ from: "2026-11-17", to: "2026-11-17" });
    fireEvent.click(screen.getByRole("button", { name: "30 ngày" }));
    expect(onChange).toHaveBeenLastCalledWith({ from: "2026-10-19", to: "2026-11-17" });
  });

  it("bộ lọc đổi từ ngoài (Xoá lọc) ⇒ nháp đồng bộ lại", () => {
    const onChange = vi.fn();
    const { rerender } = render(<ApprovalDateMenu filters={{ ...EMPTY_FILTERS, from: "2026-11-10" }} onChange={onChange} />);
    expect((screen.getByLabelText("Từ ngày") as HTMLInputElement).value).toBe("10/11/2026");
    rerender(<ApprovalDateMenu filters={EMPTY_FILTERS} onChange={onChange} />);
    expect((screen.getByLabelText("Từ ngày") as HTMLInputElement).value).toBe("");
  });
});

describe("Menu Sắp xếp (R-5)", () => {
  it("hai radio, đúng lựa chọn đang chọn; đổi ⇒ onChange; chú thích khoá theo tab", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    const { rerender } = render(<ApprovalSortMenu tab="approved" sort="newest" onChange={onChange} />);
    expect((screen.getByRole("radio", { name: "Mới nhất" }) as HTMLInputElement).checked).toBe(true);
    expect((screen.getByRole("radio", { name: "Cũ nhất" }) as HTMLInputElement).checked).toBe(false);
    expect(screen.getByText("Theo ngày duyệt.")).toBeTruthy();
    await user.click(screen.getByRole("radio", { name: "Cũ nhất" }));
    expect(onChange).toHaveBeenCalledWith("oldest");
    rerender(<ApprovalSortMenu tab="pending" sort="oldest" onChange={onChange} />);
    expect(screen.getByText("Theo ngày phiếu được đưa ra.")).toBeTruthy();
    rerender(<ApprovalSortMenu tab="all" sort="oldest" onChange={onChange} />);
    expect(screen.getByText(/Phiếu đã quyết định theo ngày duyệt/)).toBeTruthy();
  });
});
