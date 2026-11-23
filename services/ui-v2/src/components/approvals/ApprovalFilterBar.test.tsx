/**
 * `ApprovalFilterBar` + hàng chip (spec approvals-filter-v2 R-1, R-7): một hàng nút nhóm, chỉ một menu mở,
 * một nút Xoá lọc, chip gỡ nhanh + trả focus về nút nhóm. Nội dung từng menu ở `ApprovalFilterMenus.test.tsx`.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApprovalFilterBar } from "@/components/approvals/ApprovalFilterBar";
import {
  EMPTY_FILTERS, UNSET_TOKEN,
  type ApprovalFacets, type ApprovalFilters, type ApprovalSort, type ApprovalTabId,
} from "@/lib/approvalFilters";

const FACETS: ApprovalFacets = {
  priorities: ["High", "Low", "Medium"],
  projects: ["FADS", "TADS"],
  deciders: ["alice@example.com", "system:auto"],
  has_no_priority: false,
  has_no_project: false,
};

function setup(
  over: Partial<ApprovalFilters> = {},
  opts: { tab?: ApprovalTabId; sort?: ApprovalSort } = {},
) {
  const onChange = vi.fn();
  const onClear = vi.fn();
  const onSort = vi.fn();
  const utils = render(
    <ApprovalFilterBar
      tab={opts.tab ?? "pending"}
      filters={{ ...EMPTY_FILTERS, ...over }}
      facets={FACETS}
      sort={opts.sort ?? "newest"}
      onChange={onChange}
      onClear={onClear}
      onSort={onSort}
    />,
  );
  return { onChange, onClear, onSort, user: userEvent.setup(), ...utils };
}

const groupBtn = (name: RegExp | string) => screen.getByRole("button", { name });

describe("ApprovalFilterBar — một hàng nút nhóm (R-1)", () => {
  it("tab Chờ duyệt ⇒ ô tìm + 3 nút nhóm (không Người duyệt) + Sắp xếp; chưa lọc ⇒ không Xoá lọc, không chip", () => {
    setup();
    expect(screen.getByRole("searchbox", { name: "Tìm phiếu theo mã ticket" })).toBeTruthy();
    for (const name of ["Priority", "Project", "Ngày tạo", "Sắp xếp: Mới nhất"]) expect(groupBtn(name)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Người duyệt" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Xoá lọc" })).toBeNull();
    expect(screen.queryByRole("list", { name: "Bộ lọc đang áp dụng" })).toBeNull();
  });

  it.each(["approved", "rejected", "all"] as const)("tab %s ⇒ có thêm nút Người duyệt", (tab) => {
    setup({}, { tab });
    expect(groupBtn("Người duyệt")).toBeTruthy();
  });

  it("nhóm đang lọc hiện số lượng + đổi kiểu; ô tìm q không tính", () => {
    setup(
      { priority: ["High", "Low"], project: ["TADS"], from: "2026-11-01", to: "2026-11-07", by: ["alice@example.com"] },
      { tab: "approved" },
    );
    expect(groupBtn("Priority · 2").className).toContain("font-semibold");
    expect(groupBtn("Project · 1")).toBeTruthy();
    expect(groupBtn("Ngày tạo · 1").getAttribute("title")).toBe("Ngày tạo: 01/11/2026 – 07/11/2026");
    expect(groupBtn("Người duyệt · 1")).toBeTruthy();
    expect(groupBtn("Sắp xếp: Mới nhất").className).not.toContain("font-semibold");
  });

  it("gõ vào ô tìm ⇒ onChange({ q })", () => {
    const { onChange } = setup();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "TADS-1" } });
    expect(onChange).toHaveBeenCalledWith({ q: "TADS-1" });
  });

  it("sort oldest ⇒ nút ghi 'Cũ nhất'", () => {
    setup({}, { sort: "oldest" });
    expect(groupBtn("Sắp xếp: Cũ nhất")).toBeTruthy();
  });

  it("đúng MỘT nút Xoá lọc, hiện khi chỉ có q; bấm ⇒ onClear và focus về nút nhóm đầu", async () => {
    const { onClear, user } = setup({ q: "tads" });
    expect(screen.getAllByRole("button", { name: "Xoá lọc" }).length).toBe(1);
    await user.click(groupBtn("Xoá lọc"));
    expect(onClear).toHaveBeenCalledTimes(1);
    expect(document.activeElement).toBe(groupBtn("Priority"));
  });

  it("không có chữ 'Xong' / 'Xoá tất cả' / 'Áp dụng' ở bất kỳ đâu (kể cả khi menu mở và có chip)", async () => {
    const { user, container } = setup({ project: ["TADS"] });
    await user.click(groupBtn(/^Project/));
    expect(container.textContent).not.toMatch(/Xong|Xoá tất cả|Áp dụng/);
  });
});

describe("ApprovalFilterBar — một menu mở, đóng bằng Esc / click ngoài / Tab ra (R-1c)", () => {
  it("mở menu này đóng menu kia; nút có aria-haspopup/aria-expanded/aria-controls; menu là dialog có tên", async () => {
    const { user } = setup();
    const priority = groupBtn("Priority");
    expect(priority.getAttribute("aria-haspopup")).toBe("dialog");
    expect(priority.getAttribute("aria-expanded")).toBe("false");

    await user.click(priority);
    expect(priority.getAttribute("aria-expanded")).toBe("true");
    const dialog = screen.getByRole("dialog", { name: "Priority" });
    expect(priority.getAttribute("aria-controls")).toBe(dialog.id);

    await user.click(groupBtn("Project"));
    expect(priority.getAttribute("aria-expanded")).toBe("false");
    expect(screen.getAllByRole("dialog").length).toBe(1);
    expect(screen.getByRole("dialog", { name: "Project" })).toBeTruthy();
  });

  it("Esc đóng menu và trả focus về nút", async () => {
    const { user } = setup();
    await user.click(groupBtn("Priority"));
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(groupBtn("Priority"));
  });

  it("mousedown ngoài menu đóng menu", async () => {
    const { user } = setup();
    await user.click(groupBtn("Priority"));
    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole("dialog")).toBeNull();
    await user.click(groupBtn("Priority"));
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("Tab ra khỏi menu (focus sang phần tử ngoài) đóng menu; Tab trong menu không đóng", async () => {
    const { user } = setup();
    await user.click(groupBtn("Priority"));
    const boxes = screen.getAllByRole("checkbox");
    boxes[0].focus();
    await user.tab();
    expect(screen.getByRole("dialog")).toBeTruthy();
    boxes[boxes.length - 1].focus();
    await user.tab(); // sang nút Project, nằm ngoài menu
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("Hàng chip (R-1g, AD-3, AD-9)", () => {
  it("mỗi giá trị một chip 'Gỡ bộ lọc …'; bấm gỡ đúng phần đó; không có 'Xoá tất cả'", async () => {
    const { onChange, user } = setup(
      { priority: ["High", "Low"], project: ["TADS"], from: "2026-11-01", to: "2026-11-07", by: ["system:auto"] },
      { tab: "all" },
    );
    const list = screen.getByRole("list", { name: "Bộ lọc đang áp dụng" });
    expect(list.querySelectorAll("li").length).toBe(5);
    expect(screen.queryByRole("button", { name: "Xoá tất cả" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Gỡ bộ lọc Priority: High" }));
    expect(onChange).toHaveBeenLastCalledWith({ priority: ["Low"] });
    await user.click(screen.getByRole("button", { name: "Gỡ bộ lọc Project: TADS" }));
    expect(onChange).toHaveBeenLastCalledWith({ project: [] });
    await user.click(screen.getByRole("button", { name: "Gỡ bộ lọc Ngày tạo: 01/11/2026 – 07/11/2026" }));
    expect(onChange).toHaveBeenLastCalledWith({ from: "", to: "" });
    await user.click(screen.getByRole("button", { name: "Gỡ bộ lọc Người duyệt: Hệ thống" }));
    expect(onChange).toHaveBeenLastCalledWith({ by: [] });
  });

  it("chip 'Không xác định' và khoảng ngày một đầu có nhãn riêng", () => {
    setup({ priority: [UNSET_TOKEN], from: "2026-11-01" });
    expect(screen.getByRole("button", { name: "Gỡ bộ lọc Priority: Không xác định" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Gỡ bộ lọc Ngày tạo: từ 01/11/2026" })).toBeTruthy();
  });

  it("chỉ có q ⇒ không có hàng chip trong DOM", () => {
    setup({ q: "tads" });
    expect(screen.queryByRole("list", { name: "Bộ lọc đang áp dụng" })).toBeNull();
  });

  it("tab Chờ duyệt ⇒ không có chip Người duyệt dù by có giá trị", () => {
    setup({ by: ["alice@example.com"], project: ["TADS"] }, { tab: "pending" });
    expect(screen.queryByRole("button", { name: /Gỡ bộ lọc Người duyệt/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Gỡ bộ lọc Project: TADS" })).toBeTruthy();
  });

  it("gỡ chip ⇒ focus về nút nhóm tương ứng", async () => {
    const { user } = setup({ project: ["TADS"], from: "2026-11-01" });
    await user.click(screen.getByRole("button", { name: "Gỡ bộ lọc Project: TADS" }));
    expect(document.activeElement).toBe(groupBtn(/^Project/));
    await user.click(screen.getByRole("button", { name: "Gỡ bộ lọc Ngày tạo: từ 01/11/2026" }));
    expect(document.activeElement).toBe(groupBtn(/^Ngày tạo/));
  });

  it("hàng chip đứng sau thanh lọc; ul có aria-label và nút ✕ có aria-label", () => {
    const { container } = setup({ priority: ["High"] });
    const search = container.querySelector('[role="search"]') as HTMLElement;
    const chips = screen.getByRole("list", { name: "Bộ lọc đang áp dụng" });
    expect(search.compareDocumentPosition(chips) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByRole("button", { name: "Gỡ bộ lọc Priority: High" }).getAttribute("title")).toBe("Gỡ bộ lọc Priority: High");
  });
});
