/**
 * Ô chọn của phiếu duyệt: server trả 200 `{items: [], reason}` khi không nạp được nguồn
 * (vd người duyệt chưa có PAT) ⇒ hiện lý do, KHÔNG giả làm "không khớp".
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalOptionPicker } from "@/components/approvals/ApprovalOptionPicker";
import { USE_TYPED_LABEL, approvalAmendmentsApi } from "@/lib/approvalAmendments";
import { t } from "@/lib/i18n";

vi.mock("@/lib/approvalAmendments", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalAmendments")>();
  return { ...actual, approvalAmendmentsApi: { options: vi.fn() } };
});

const NO_MATCH = "Không có lựa chọn nào khớp.";

function renderPicker(onPick = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <label htmlFor="pick">Group Jira</label>
      <ApprovalOptionPicker approvalId="ap_1" inputName="jira_group" inputId="pick" value=""
        onPick={onPick} />
    </QueryClientProvider>,
  );
  fireEvent.focus(screen.getByLabelText("Group Jira"));
  return onPick;
}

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
    fireEvent.change(screen.getByLabelText("Group Jira"), { target: { value: "  bo-typed " } });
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
    fireEvent.change(screen.getByLabelText("Group Jira"), { target: { value: "bo-longchau" } });
    expect(await screen.findByRole("button", { name: "bo-longchau" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: new RegExp(t(USE_TYPED_LABEL)) })).toBeNull();
  });
});

describe("ApprovalOptionPicker — giá trị quy trình đề xuất (R-11)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("lựa chọn đề xuất đứng đầu, có nhãn; chọn giá trị ngoài ⇒ suggested=false", async () => {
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
    expect(options[0].textContent).toContain("Đề xuất");
    expect(options[1].textContent).not.toContain("Đề xuất");
    fireEvent.click(screen.getByText("grp-z"));
    expect(onPick).toHaveBeenCalledWith(expect.objectContaining({ value: "grp-z", suggested: false }));
  });
});

describe("ApprovalOptionPicker — đóng khi bấm ra ngoài (#1968)", () => {
  it("focus rời khỏi ô tìm + danh sách ⇒ danh sách đóng; focus vào danh sách thì vẫn mở", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({ items: [{ value: "PL8", label: "PL8" }], has_more: false, reason: null });
    renderPicker();
    const box = screen.getByRole("combobox");
    fireEvent.focus(box);
    expect(await screen.findByRole("listbox")).toBeTruthy();
    fireEvent.blur(box, { relatedTarget: screen.getByRole("listbox") });
    expect(screen.queryByRole("listbox")).toBeTruthy();
    fireEvent.blur(box, { relatedTarget: document.body });
    expect(screen.queryByRole("listbox")).toBeNull();
  });
});
