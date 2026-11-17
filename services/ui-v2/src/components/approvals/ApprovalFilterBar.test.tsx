/**
 * `ApprovalFilterBar` + `ApprovalFilterPopover` (spec approvals-filter R-1…R-8, R-11): chip gỡ nhanh, số bộ lọc,
 * nhóm "Người duyệt" theo tab, "Không xác định" theo cờ facets, lỗi khoảng ngày, Esc/focus-trap, aria.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApprovalFilterBar } from "@/components/approvals/ApprovalFilterBar";
import {
  EMPTY_FILTERS, UNSET_TOKEN,
  type ApprovalFacets, type ApprovalFilters, type ApprovalTabId,
} from "@/lib/approvalFilters";

const FACETS: ApprovalFacets = {
  priorities: ["High", "Low", "Medium"],
  projects: ["FADS", "TADS"],
  deciders: ["alice@example.com", "system:auto"],
  has_no_priority: false,
  has_no_project: false,
};

function setup(over: Partial<ApprovalFilters> = {}, opts: { tab?: ApprovalTabId; facets?: ApprovalFacets | null } = {}) {
  const onChange = vi.fn();
  const onClear = vi.fn();
  const facets = opts.facets === undefined ? FACETS : opts.facets;
  const utils = render(
    <ApprovalFilterBar
      tab={opts.tab ?? "pending"}
      filters={{ ...EMPTY_FILTERS, ...over }}
      facets={facets}
      onChange={onChange}
      onClear={onClear}
    />,
  );
  return { onChange, onClear, user: userEvent.setup(), ...utils };
}

const trigger = () => screen.getByRole("button", { name: /^Bộ lọc/ });
const openPopover = async (user: ReturnType<typeof userEvent.setup>) => {
  await user.click(trigger());
  return screen.getByRole("dialog", { name: "Bộ lọc phiếu duyệt" });
};

afterEach(() => {
  vi.useRealTimers();
});

describe("ApprovalFilterBar — một hàng khi chưa lọc (R-7)", () => {
  it("không bộ lọc ⇒ chỉ ô tìm + nút Bộ lọc không kèm số, không hàng chip, không popover", () => {
    setup();
    expect(screen.getByRole("searchbox", { name: "Tìm phiếu theo mã ticket" })).toBeTruthy();
    expect(trigger().textContent).toBe("Bộ lọc");
    expect(screen.queryByRole("list")).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("gõ vào ô tìm ⇒ onChange({ q })", () => {
    const { onChange } = setup();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "TADS-1" } });
    expect(onChange).toHaveBeenCalledWith({ q: "TADS-1" });
  });
});

describe("ApprovalFilterBar — số bộ lọc đang bật", () => {
  it("đếm theo nhóm (priority, project, khoảng ngày, người duyệt), không đếm q", () => {
    setup(
      { priority: ["High", "Low"], project: ["TADS"], from: "2026-11-01", to: "2026-11-07", by: ["alice@example.com"] },
      { tab: "approved" },
    );
    expect(trigger().textContent).toBe("Bộ lọc (4)");
  });

  it("chỉ có q ⇒ không hiện số và không có chip", () => {
    setup({ q: "tads" });
    expect(trigger().textContent).toBe("Bộ lọc");
    expect(screen.queryByRole("list")).toBeNull();
  });
});

describe("ApprovalFilterBar — chip gỡ nhanh", () => {
  it("mỗi giá trị một chip có aria-label 'Gỡ bộ lọc …'; bấm gỡ đúng phần đó", async () => {
    const { onChange, user } = setup(
      { priority: ["High", "Low"], project: ["TADS"], from: "2026-11-01", to: "2026-11-07", by: ["system:auto"] },
      { tab: "all" },
    );
    expect(screen.getAllByRole("listitem").length).toBe(6); // 2 priority + 1 project + 1 ngày + 1 người duyệt + Xoá tất cả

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

  it("'Xoá tất cả' ở hàng chip ⇒ onClear; sau khi gỡ chip focus về nút Bộ lọc", async () => {
    const { onClear, user } = setup({ project: ["TADS"] });
    await user.click(screen.getByRole("button", { name: "Gỡ bộ lọc Project: TADS" }));
    expect(document.activeElement).toBe(trigger());
    await user.click(screen.getByRole("button", { name: "Xoá tất cả" }));
    expect(onClear).toHaveBeenCalledTimes(1);
  });
});

describe("ApprovalFilterPopover — nhóm lọc theo tab (R-5, R-6)", () => {
  it("tab Chờ duyệt ⇒ không có nhóm Người duyệt", async () => {
    const { user } = setup({}, { tab: "pending" });
    const dialog = await openPopover(user);
    expect(within(dialog).getByRole("group", { name: "Priority" })).toBeTruthy();
    expect(within(dialog).getByRole("group", { name: "Project" })).toBeTruthy();
    expect(within(dialog).getByRole("group", { name: "Ngày tạo" })).toBeTruthy();
    expect(within(dialog).queryByRole("group", { name: "Người duyệt" })).toBeNull();
  });

  it.each(["approved", "rejected", "all"] as const)("tab %s ⇒ có nhóm Người duyệt, chọn một người ⇒ onChange({ by })", async (tab) => {
    const { onChange, user } = setup({}, { tab });
    const dialog = await openPopover(user);
    const group = within(dialog).getByRole("group", { name: "Người duyệt" });
    expect(within(group).getByRole("button", { name: "Hệ thống" })).toBeTruthy(); // system:auto → nhãn "Hệ thống"
    await user.click(within(group).getByRole("button", { name: "alice@example.com" }));
    expect(onChange).toHaveBeenCalledWith({ by: ["alice@example.com"] });
  });
});

describe("ApprovalFilterPopover — chọn nhiều + 'Không xác định' (R-1, R-2, R-8)", () => {
  it("bấm một lựa chọn ⇒ thêm vào nhóm; bấm lại ⇒ gỡ; aria-pressed phản ánh trạng thái (không phân biệt hoa/thường)", async () => {
    const { onChange, user } = setup({ priority: ["high"] });
    const dialog = await openPopover(user);
    const group = within(dialog).getByRole("group", { name: "Priority" });
    expect(within(group).getByRole("button", { name: "High" }).getAttribute("aria-pressed")).toBe("true");
    expect(within(group).getByRole("button", { name: "Low" }).getAttribute("aria-pressed")).toBe("false");

    await user.click(within(group).getByRole("button", { name: "Low" }));
    expect(onChange).toHaveBeenLastCalledWith({ priority: ["high", "Low"] });
    await user.click(within(group).getByRole("button", { name: "High" }));
    expect(onChange).toHaveBeenLastCalledWith({ priority: [] });
  });

  it("'Không xác định' chỉ hiện ở nhóm có cờ facets tương ứng", async () => {
    const { user } = setup({}, { facets: { ...FACETS, has_no_priority: true, has_no_project: false } });
    const dialog = await openPopover(user);
    expect(within(within(dialog).getByRole("group", { name: "Priority" })).getByRole("button", { name: "Không xác định" })).toBeTruthy();
    expect(within(within(dialog).getByRole("group", { name: "Project" })).queryByRole("button", { name: "Không xác định" })).toBeNull();
  });

  it("chọn 'Không xác định' ⇒ gửi token UNSET_TOKEN", async () => {
    const { onChange, user } = setup({}, { facets: { ...FACETS, has_no_project: true } });
    const dialog = await openPopover(user);
    await user.click(within(within(dialog).getByRole("group", { name: "Project" })).getByRole("button", { name: "Không xác định" }));
    expect(onChange).toHaveBeenCalledWith({ project: [UNSET_TOKEN] });
  });

  it("không có cờ ⇒ không có 'Không xác định' ở đâu cả; facets chưa tải ⇒ báo chưa có giá trị để chọn", async () => {
    const first = setup();
    await openPopover(first.user);
    expect(screen.queryByRole("button", { name: "Không xác định" })).toBeNull();
    first.unmount();

    const { user } = setup({}, { facets: null });
    await openPopover(user);
    expect(screen.getAllByText("Chưa có giá trị nào để chọn.").length).toBe(2);
  });
});

describe("ApprovalFilterPopover — ngày tạo (R-3)", () => {
  it("Từ > Đến ⇒ lỗi tại ô (role=alert, aria-invalid) và KHÔNG áp dụng; sửa lại hợp lệ ⇒ áp cả hai đầu", async () => {
    const { onChange, user } = setup({ from: "2026-11-10" });
    await openPopover(user);
    const to = screen.getByLabelText("Đến ngày");

    fireEvent.change(to, { target: { value: "2026-11-05" } });
    expect(screen.getByRole("alert").textContent).toContain("phải trước hoặc bằng");
    expect(to.getAttribute("aria-invalid")).toBe("true");
    expect((to as HTMLInputElement).value).toBe("2026-11-05");
    expect(onChange).not.toHaveBeenCalled();

    fireEvent.change(to, { target: { value: "2026-11-12" } });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(onChange).toHaveBeenCalledWith({ from: "2026-11-10", to: "2026-11-12" });
  });

  it("chỉ một đầu vẫn hợp lệ", async () => {
    const { onChange, user } = setup();
    await openPopover(user);
    fireEvent.change(screen.getByLabelText("Từ ngày"), { target: { value: "2026-11-03" } });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(onChange).toHaveBeenCalledWith({ from: "2026-11-03", to: "" });
  });

  it("preset '7 ngày' = 7 ngày địa phương tính cả hôm nay", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 10, 17, 12, 0, 0));
    const { onChange } = setup();
    fireEvent.click(trigger());
    fireEvent.click(screen.getByRole("button", { name: "7 ngày" }));
    expect(onChange).toHaveBeenLastCalledWith({ from: "2026-11-11", to: "2026-11-17" });
    fireEvent.click(screen.getByRole("button", { name: "Hôm nay" }));
    expect(onChange).toHaveBeenLastCalledWith({ from: "2026-11-17", to: "2026-11-17" });
    fireEvent.click(screen.getByRole("button", { name: "30 ngày" }));
    expect(onChange).toHaveBeenLastCalledWith({ from: "2026-10-19", to: "2026-11-17" });
  });
});

describe("ApprovalFilterPopover — bàn phím + a11y (R-11)", () => {
  it("nút mở có aria-haspopup/aria-expanded; popover là dialog có tên và focus vào trong", async () => {
    const { user } = setup();
    expect(trigger().getAttribute("aria-haspopup")).toBe("dialog");
    expect(trigger().getAttribute("aria-expanded")).toBe("false");
    const dialog = await openPopover(user);
    expect(trigger().getAttribute("aria-expanded")).toBe("true");
    expect(dialog.contains(document.activeElement)).toBe(true);
  });

  it("Esc đóng popover và trả focus về nút Bộ lọc", async () => {
    const { user } = setup();
    await openPopover(user);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(trigger());
  });

  it("'Xong' đóng popover và trả focus về nút Bộ lọc; 'Xoá tất cả' trong popover ⇒ onClear", async () => {
    const { onClear, user } = setup();
    const dialog = await openPopover(user);
    await user.click(within(dialog).getByRole("button", { name: "Xoá tất cả" }));
    expect(onClear).toHaveBeenCalledTimes(1);
    await user.click(within(dialog).getByRole("button", { name: "Xong" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(trigger());
  });

  it("focus bị giữ trong popover: Tab ở nút cuối quay về đầu, Shift+Tab ở đầu quay về cuối", async () => {
    const { user } = setup();
    const dialog = await openPopover(user);
    const items = Array.from(dialog.querySelectorAll<HTMLElement>("button, input"));
    const first = items[0];
    const last = items[items.length - 1];
    expect(last.textContent).toBe("Xong");

    last.focus();
    await user.tab();
    expect(document.activeElement).toBe(first);
    await user.tab({ shift: true });
    expect(document.activeElement).toBe(last);
  });
});
