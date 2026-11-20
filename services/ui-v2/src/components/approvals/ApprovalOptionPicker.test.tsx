/**
 * Ô chọn của phiếu duyệt (spec approval-picker-dropdown): khi đóng là nút hiện người đang
 * chọn (tên + mã + nhãn nguồn); mở ra là khung có ô tìm. Server trả 200 `{items: [], reason}`
 * khi không nạp được nguồn (vd người duyệt chưa có PAT) ⇒ hiện lý do, KHÔNG giả làm "không khớp".
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalOptionPicker } from "@/components/approvals/ApprovalOptionPicker";
import { USE_TYPED_LABEL, approvalAmendmentsApi } from "@/lib/approvalAmendments";
import { t } from "@/lib/i18n";

vi.mock("@/lib/approvalAmendments", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalAmendments")>();
  return { ...actual, approvalAmendmentsApi: { options: vi.fn() } };
});

const NO_MATCH = "Không có lựa chọn nào khớp.";

type Props = Partial<React.ComponentProps<typeof ApprovalOptionPicker>>;

function renderPicker(props: Props = {}, { open = true } = {}) {
  const onPick = props.onPick ?? vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <label htmlFor="pick">Group Jira</label>
      <ApprovalOptionPicker approvalId="ap_1" inputName="jira_group" inputId="pick" value=""
        {...props} onPick={onPick} />
    </QueryClientProvider>,
  );
  if (open) fireEvent.click(screen.getByLabelText("Group Jira"));
  return onPick;
}

describe("ApprovalOptionPicker — ô đóng là dropdown (R-1, R-2)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("có người đang chọn ⇒ tên đậm + mã + nhãn nguồn; chưa mở thì không gọi server", () => {
    renderPicker({ value: "a.nguyen", valueLabel: "Nguyễn Văn A", tag: "suggested" }, { open: false });
    const box = screen.getByRole("combobox", { name: "Group Jira" });
    expect(box.tagName).toBe("BUTTON");
    expect(box.getAttribute("aria-haspopup")).toBe("listbox");
    expect(box.getAttribute("aria-expanded")).toBe("false");
    expect(box.textContent).toContain("Nguyễn Văn A");
    expect(box.textContent).toContain("a.nguyen");
    expect(box.textContent).toContain("Đề xuất");
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(approvalAmendmentsApi.options).not.toHaveBeenCalled();
  });

  it("không biết tên ⇒ chỉ hiện mã (không đoán tên); ngoài đề xuất ⇒ nhãn cảnh báo", () => {
    renderPicker({ value: "a.nguyen", tag: "off" }, { open: false });
    const box = screen.getByRole("combobox");
    expect(box.textContent).toContain("a.nguyen");
    expect(box.textContent).toContain("Ngoài danh sách đề xuất");
    expect(box.textContent).not.toContain("Nguyễn");
  });

  it("chưa chọn ⇒ '— Chọn —'; chế độ thêm ⇒ '+ Thêm'", () => {
    renderPicker({}, { open: false });
    expect(screen.getByRole("combobox").textContent).toContain("— Chọn —");
  });

  it("chế độ thêm ⇒ nút '+ Thêm', không hiện giá trị / nhãn nguồn", () => {
    renderPicker({ mode: "add", value: "", tag: "suggested" }, { open: false });
    expect(screen.getByRole("combobox").textContent).toContain("+ Thêm");
    expect(screen.getByRole("combobox").textContent).not.toContain("Đề xuất");
  });
});

describe("ApprovalOptionPicker — lý do server", () => {
  beforeEach(() => vi.clearAllMocks());

  it("có `reason` ⇒ hiện lý do (role=status), không hiện 'không khớp'", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({
      items: [], has_more: false, reason: "Không tải được danh sách: chưa có kết nối Jira.",
    });
    renderPicker();
    const status = await screen.findByText("Không tải được danh sách: chưa có kết nối Jira.");
    expect(status.getAttribute("role")).toBe("status");
    expect(status.getAttribute("aria-live")).toBe("polite");
    expect(screen.queryByText(NO_MATCH)).toBeNull();
  });

  it("không có `reason` (null) ⇒ giữ chữ 'không khớp'", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({
      items: [], has_more: false, reason: null,
    });
    renderPicker();
    expect(await screen.findByText(NO_MATCH)).toBeTruthy();
    expect(screen.queryByText(/Không tải được/)).toBeNull();
  });
});

describe("ApprovalOptionPicker — danh sách chỉ là đề xuất (T-22)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("chữ gõ không trùng giá trị nào ⇒ có dòng 'Dùng giá trị đã gõ' (cả khi danh sách không nạp được)", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({
      items: [], has_more: false, reason: "Không tải được danh sách: chưa có kết nối Jira.",
    });
    const onPick = renderPicker();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "  bo-typed " } });
    await screen.findByText(/chưa có kết nối Jira/);
    const row = screen.getByRole("button", { name: new RegExp(`${t(USE_TYPED_LABEL)}: «bo-typed»`) });
    expect(row.closest("li")?.getAttribute("role")).toBe("option");
    expect(row.closest("li")?.getAttribute("aria-selected")).toBe("false");
    fireEvent.click(row);
    expect(onPick).toHaveBeenCalledWith({ value: "bo-typed", label: "bo-typed" });
  });

  it("chữ gõ trùng đúng một giá trị trong danh sách ⇒ không có dòng 'Dùng giá trị đã gõ'", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({
      items: [{ value: "bo-longchau", label: "bo-longchau" }], has_more: false, reason: null,
    });
    renderPicker();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "bo-longchau" } });
    expect(await screen.findByRole("button", { name: "bo-longchau" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: new RegExp(t(USE_TYPED_LABEL)) })).toBeNull();
  });

  it("đóng khung khi còn chữ gõ chưa chọn ⇒ chữ đó không bị xoá và vẫn được báo lên", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({ items: [], has_more: false, reason: null });
    const onTermChange = vi.fn();
    renderPicker({ onTermChange });
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "bo-typed" } });
    expect(onTermChange).toHaveBeenLastCalledWith("bo-typed");
    fireEvent.keyDown(screen.getByRole("searchbox"), { key: "Escape" });
    expect(screen.queryByRole("searchbox")).toBeNull();
    fireEvent.click(screen.getByRole("combobox"));
    expect((screen.getByRole("searchbox") as HTMLInputElement).value).toBe("bo-typed");
  });
});

describe("ApprovalOptionPicker — nhóm Đề xuất / Tất cả và ✓ (R-3)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("có đề xuất ⇒ hai nhóm, đề xuất trước; chọn giá trị ngoài ⇒ suggested=false", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({
      items: [
        { value: "grp-a", label: "grp-a", suggested: true },
        { value: "grp-z", label: "grp-z", suggested: false },
      ],
      has_more: false, reason: null,
    });
    const onPick = renderPicker();
    const options = await screen.findAllByRole("option");
    expect(options[0].textContent).toContain("grp-a");
    expect(options[1].textContent).toContain("grp-z");
    const list = screen.getByRole("listbox");
    expect(within(list).getByText("Đề xuất")).toBeTruthy();
    expect(within(list).getByText("Tất cả")).toBeTruthy();
    fireEvent.click(screen.getByText("grp-z"));
    expect(onPick).toHaveBeenCalledWith(expect.objectContaining({ value: "grp-z", suggested: false }));
  });

  it("không có đề xuất ⇒ một danh sách, không tiêu đề nhóm", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({
      items: [{ value: "x", label: "X" }, { value: "y", label: "Y" }], has_more: false, reason: null,
    });
    renderPicker();
    await screen.findAllByRole("option");
    expect(screen.queryByText("Đề xuất")).toBeNull();
    expect(screen.queryByText("Tất cả")).toBeNull();
  });

  it("✓ đúng một dòng theo `value`; dòng hiện tên đậm và mã nhỏ; 'Còn nữa' khi has_more", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({
      items: [{ value: "a.nguyen", label: "Nguyễn Văn A" }, { value: "b.tran", label: "Trần B" }],
      has_more: true, reason: null,
    });
    renderPicker({ value: "b.tran", valueLabel: "Trần B" });
    const options = await screen.findAllByRole("option");
    expect(options.map((o) => o.getAttribute("aria-selected"))).toEqual(["false", "true"]);
    expect(options[0].textContent).toContain("Nguyễn Văn A");
    expect(options[0].textContent).toContain("a.nguyen");
    expect(screen.getByText(/Còn nữa/)).toBeTruthy();
  });

  it("chọn một dòng có tên ⇒ onPick nhận đủ label; ô đóng lại", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({
      items: [{ value: "a.nguyen", label: "Nguyễn Văn A" }], has_more: false, reason: null,
    });
    const onPick = renderPicker();
    fireEvent.click(await screen.findByRole("button", { name: /Nguyễn Văn A/ }));
    expect(onPick).toHaveBeenCalledWith({ value: "a.nguyen", label: "Nguyễn Văn A" });
    expect(screen.queryByRole("listbox")).toBeNull();
  });
});

describe("ApprovalOptionPicker — bàn phím (R-9)", () => {
  beforeEach(() => vi.clearAllMocks());

  const ITEMS = [{ value: "a", label: "A" }, { value: "b", label: "B" }, { value: "c", label: "C" }];

  it("Tab vào nút KHÔNG tự mở; ↓ mở; focus sang ô tìm; ↓ chuyển dòng nổi bật; Enter chọn", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({ items: ITEMS, has_more: false, reason: null });
    const onPick = renderPicker({}, { open: false });
    const box = screen.getByRole("combobox");
    fireEvent.focus(box);
    expect(screen.queryByRole("listbox")).toBeNull();
    fireEvent.keyDown(box, { key: "ArrowDown" });
    expect(box.getAttribute("aria-expanded")).toBe("true");
    const search = await screen.findByRole("searchbox");
    expect(document.activeElement).toBe(search);
    await screen.findAllByRole("option");
    const options = screen.getAllByRole("option");
    expect(search.getAttribute("aria-activedescendant")).toBe(options[0].id);
    fireEvent.keyDown(search, { key: "ArrowDown" });
    expect(search.getAttribute("aria-activedescendant")).toBe(options[1].id);
    expect(box.getAttribute("aria-activedescendant")).toBe(options[1].id);
    fireEvent.keyDown(search, { key: "Enter" });
    expect(onPick).toHaveBeenCalledWith({ value: "b", label: "B" });
    expect(document.activeElement).toBe(box);
  });

  it("Esc đóng danh sách, trả focus về nút và KHÔNG nổi lên đóng hộp duyệt", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({ items: ITEMS, has_more: false, reason: null });
    const outer = vi.fn();
    render(
      <div onKeyDown={outer}>
        <QueryClientProvider client={new QueryClient()}>
          <label htmlFor="pick">Group Jira</label>
          <ApprovalOptionPicker approvalId="ap_1" inputName="jira_group" inputId="pick" value="" onPick={vi.fn()} />
        </QueryClientProvider>
      </div>,
    );
    const box = screen.getByLabelText("Group Jira");
    fireEvent.click(box);
    fireEvent.keyDown(await screen.findByRole("searchbox"), { key: "Escape" });
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(document.activeElement).toBe(box);
    expect(outer).not.toHaveBeenCalled();
  });

  it("Tab trong ô tìm đóng danh sách", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({ items: ITEMS, has_more: false, reason: null });
    renderPicker();
    fireEvent.keyDown(await screen.findByRole("searchbox"), { key: "Tab" });
    expect(screen.queryByRole("listbox")).toBeNull();
  });
});

describe("ApprovalOptionPicker — đóng khi bấm ra ngoài (#1968)", () => {
  it("focus rời khỏi nút + khung ⇒ danh sách đóng; focus vào danh sách thì vẫn mở", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({ items: [{ value: "PL8", label: "PL8" }], has_more: false, reason: null });
    renderPicker();
    const search = await screen.findByRole("searchbox");
    fireEvent.blur(search, { relatedTarget: await screen.findByRole("listbox") });
    expect(screen.queryByRole("listbox")).toBeTruthy();
    fireEvent.blur(search, { relatedTarget: document.body });
    expect(screen.queryByRole("listbox")).toBeNull();
  });
});
